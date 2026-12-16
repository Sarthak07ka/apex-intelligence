import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Activity,
  AlertTriangle,
  Camera,
  ChevronLeft,
  ChevronRight,
  Flag,
  GitCompare,
  Pause,
  Play,
  RotateCcw,
  SkipBack,
  SkipForward,
  Users,
} from 'lucide-react';
import ApexThreeViewport from '../engine/ApexThreeViewport.jsx';
import SynchronizedTelemetryStrip from '../components/SynchronizedTelemetryStrip.jsx';
import {
  fetchOvertakeAutopsy,
  fetchRaceDetail,
  fetchRaceLaps,
  fetchRaces,
  fetchReplayChunk,
  fetchTelemetryCompare,
} from '../api.js';
import {
  SecondsReplayCache,
  extractRaceTimelineMarkers,
  interpolateReplayFrame,
  replayChunkBounds,
} from '../replayController.js';
import { compoundBadge, teamColor } from '../contracts/researchOverlays.js';
import { buildDemoCompareTelemetry, demoRaceDetail, demoReplayFrames } from '../fixtures.js';

export default function RaceReplayWorkspace({ demo = false, onToggleDemo = null }) {
  const [season, setSeason] = useState(2024);
  const [races, setRaces] = useState([]);
  const [roundNumber, setRoundNumber] = useState(1);
  const [raceDetail, setRaceDetail] = useState(null);
  const [laps, setLaps] = useState([]);

  const [tS, setTS] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speedMult, setSpeedMult] = useState(2);
  const [cameraMode, setCameraMode] = useState('overhead');
  const [selectedCorner, setSelectedCorner] = useState(1);
  const [selectedDriver, setSelectedDriver] = useState('');
  const [comparisonDriver, setComparisonDriver] = useState('');

  const [framesMap, setFramesMap] = useState(() => new Map());
  const [compareData, setCompareData] = useState(null);
  const [compareLoading, setCompareLoading] = useState(false);
  const [compareError, setCompareError] = useState('');

  const [drawerTab, setDrawerTab] = useState('telemetry'); // 'telemetry' | 'autopsy' | 'none'
  const [rightDrawerOpen, setRightDrawerOpen] = useState(false);
  const [timingOpen, setTimingOpen] = useState(true);
  const [selectedOvertakeId, setSelectedOvertakeId] = useState(null);
  const [autopsy, setAutopsy] = useState(null);

  const [quality, setQuality] = useState('high');
  const [metrics, setMetrics] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // Reusable abort-aware chunk cache (max 10 windows of 120s each)
  const chunkCacheRef = useRef(null);
  if (!chunkCacheRef.current) {
    chunkCacheRef.current = new SecondsReplayCache(
      ({ raceKey, startS, endS, stepS, signal }) => {
        const [s, r] = raceKey.split('-').map(Number);
        return fetchReplayChunk(s, r, { startS, endS, stepS, signal });
      },
      { maxWindows: 10 },
    );
  }

  // Load season races list (preferring telemetry-ready Grand Prix first)
  useEffect(() => {
    if (demo) {
      setRaces([demoRaceDetail.race]);
      setRaceDetail(demoRaceDetail);
      setLaps([]);
      setTS(demoRaceDetail.min_time_s);
      setPlaying(false);
      setSelectedDriver('CRA');
      setComparisonDriver('CRB');
      const m = new Map();
      m.set('demo', demoReplayFrames);
      setFramesMap(m);
      setError('');
      return undefined;
    }
    const controller = new AbortController();
    setRaces([]);
    setRaceDetail(null);
    setFramesMap(new Map());
    setLoading(true);
    setError('');
    fetchRaces({ season, signal: controller.signal })
      .then((list) => {
        setRaces(list);
        if (list.length) {
          const withTel = list.find((r) => r.has_telemetry) || list[0];
          setRoundNumber((prev) =>
            list.some((r) => Number(r.round_number) === Number(prev)) ? prev : Number(withTel.round_number),
          );
        }
      })
      .catch((e) => {
        if (e.name !== 'AbortError') setError(e.message || 'Could not load season calendar');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [demo, season]);

  // Load active race detail + laps cleanly, aborting stale race state
  useEffect(() => {
    if (demo || !season || !roundNumber) return undefined;
    const controller = new AbortController();
    chunkCacheRef.current.setRace(`${season}-${roundNumber}`);
    setFramesMap(new Map());
    setPlaying(false);
    setAutopsy(null);
    setSelectedOvertakeId(null);
    setCompareData(null);
    setError('');
    setLoading(true);

    Promise.all([
      fetchRaceDetail(season, roundNumber, { signal: controller.signal }),
      fetchRaceLaps(season, roundNumber, { signal: controller.signal }),
    ])
      .then(([rd, lp]) => {
        setRaceDetail(rd);
        setLaps(lp);
        const startTime = Number(rd.min_time_s ?? 0);
        // Jump slightly past formation/grid into green racing (~start + 120s if long session)
        const initialT = rd.max_time_s - startTime > 300 ? Math.min(rd.max_time_s - 60, startTime + 150) : startTime;
        setTS(initialT);
        const top2 = (rd.race_results || []).slice(0, 2).map((r) => r.driver_code);
        setSelectedDriver(top2[0] || '');
        setComparisonDriver(top2[1] || '');
        const c1 = rd.circuit?.corners?.[0]?.number ?? 1;
        setSelectedCorner(c1);
      })
      .catch((e) => {
        if (e.name !== 'AbortError') {
          setRaceDetail(null);
          setError(e.message || 'Could not load race reconstruction metadata');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [demo, season, roundNumber]);

  const timeline = useMemo(() => extractRaceTimelineMarkers(raceDetail, laps), [raceDetail, laps]);

  // Fetch chunked replay frames around current playback timestamp tS
  useEffect(() => {
    if (demo || !raceDetail || !raceDetail.has_telemetry) return undefined;
    let active = true;
    const bounds = replayChunkBounds(tS, timeline.minT, timeline.maxT, 120);
    const key = `${season}-${roundNumber}:${bounds.startS}:${bounds.endS}`;
    if (framesMap.has(key)) {
      // Trigger background prefetch for next chunk without blocking render
      chunkCacheRef.current.fetchAround(tS, timeline.minT, timeline.maxT, 120, 1.0).catch(() => {});
      return undefined;
    }

    chunkCacheRef.current
      .fetchAround(tS, timeline.minT, timeline.maxT, 120, 1.0)
      .then((res) => {
        if (!active) return;
        setFramesMap((prev) => {
          const next = new Map(prev);
          next.set(key, res.frames || []);
          if (next.size > 10) next.delete(next.keys().next().value);
          return next;
        });
      })
      .catch((e) => {
        if (active && e.name !== 'AbortError') setError(e.message || 'Replay chunk load failed');
      });

    return () => {
      active = false;
    };
  }, [demo, raceDetail, season, roundNumber, tS, timeline.minT, timeline.maxT, framesMap]);

  // Flatten currently loaded frames sorted by timestamp for smooth interpolation
  const activeFrames = useMemo(() => {
    if (demo) return demoReplayFrames;
    const bounds = replayChunkBounds(tS, timeline.minT, timeline.maxT, 120);
    const key = `${season}-${roundNumber}:${bounds.startS}:${bounds.endS}`;
    return framesMap.get(key) || [];
  }, [demo, framesMap, season, roundNumber, tS, timeline.minT, timeline.maxT]);

  const currentSnapshot = useMemo(() => interpolateReplayFrame(activeFrames, tS, 3.0), [activeFrames, tS]);

  // Playback RAF loop
  useEffect(() => {
    if (!playing) return undefined;
    let last = performance.now();
    let raf;
    const step = () => {
      const now = performance.now();
      const dt = (now - last) / 1000;
      last = now;
      setTS((prev) => {
        const next = prev + dt * speedMult;
        if (next >= timeline.maxT) {
          setPlaying(false);
          return timeline.maxT;
        }
        return next;
      });
      raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [playing, speedMult, timeline.maxT]);

  // Active car states & track flag status
  const leaderCar = currentSnapshot.cars[0] || null;
  const activeDriverCar =
    currentSnapshot.cars.find((c) => c.d === selectedDriver) || leaderCar || null;
  const currentLap = activeDriverCar?.l ?? leaderCar?.l ?? 1;

  const activeFlag = useMemo(() => {
    for (const n of timeline.neutralisations) {
      if (tS >= n.start_s && tS <= n.end_s) return n.type;
    }
    return 'GREEN';
  }, [timeline.neutralisations, tS]);

  // Approximate synchronized lap progress fraction [0..1] from P1/driver lap start times
  const lapProgress = useMemo(() => {
    const t0 = timeline.lapStartByNum.get(currentLap);
    const t1 = timeline.lapStartByNum.get(currentLap + 1);
    if (t0 != null && t1 != null && t1 > t0) {
      return Math.min(1, Math.max(0, (tS - t0) / (t1 - t0)));
    }
    return demo ? ((tS % 45) / 45) : 0.5;
  }, [timeline.lapStartByNum, currentLap, tS, demo]);

  // Fetch distance-aligned dual-driver telemetry whenever selectedDriver / comparisonDriver / currentLap updates
  useEffect(() => {
    if (demo) {
      setCompareData(buildDemoCompareTelemetry(selectedDriver || 'CRA', comparisonDriver || 'CRB', currentLap));
      setCompareError('');
      return undefined;
    }
    if (!raceDetail?.has_telemetry || !selectedDriver || !currentLap) {
      setCompareData(null);
      return undefined;
    }
    const driversReq = [selectedDriver];
    if (comparisonDriver && comparisonDriver !== selectedDriver) driversReq.push(comparisonDriver);

    const controller = new AbortController();
    setCompareLoading(true);
    setCompareError('');
    fetchTelemetryCompare(season, roundNumber, {
      drivers: driversReq,
      lapNumber: currentLap,
      signal: controller.signal,
    })
      .then((res) => {
        if (!res.supported) {
          setCompareData(null);
          setCompareError(res.reason || 'Lap telemetry comparison unavailable');
        } else {
          setCompareData(res);
        }
      })
      .catch((e) => {
        if (e.name !== 'AbortError') setCompareError(e.message || 'Telemetry request failed');
      })
      .finally(() => {
        if (!controller.signal.aborted) setCompareLoading(false);
      });
    return () => controller.abort();
  }, [demo, raceDetail?.has_telemetry, season, roundNumber, selectedDriver, comparisonDriver, currentLap]);

  // Investigate Overtake Autopsy
  const handleSelectOvertake = useCallback(
    (ovt) => {
      setSelectedOvertakeId(ovt.id || ovt.overtake_id);
      if (Number.isFinite(ovt.t_s ?? ovt.event_time_s)) {
        setPlaying(false);
        setTS(Math.max(timeline.minT, Number(ovt.t_s ?? ovt.event_time_s) - 3));
      }
      if (ovt.attacker) setSelectedDriver(ovt.attacker);
      if (ovt.defender) setComparisonDriver(ovt.defender);
      setRightDrawerOpen(true);

      if (demo) {
        setAutopsy({ found: true, overtake: demoRaceDetail.overtakes[0] });
        return;
      }
      const oid = ovt.id || ovt.overtake_id;
      fetchOvertakeAutopsy(oid)
        .then((res) => setAutopsy(res))
        .catch(() => setAutopsy({ found: false }));
    },
    [demo, timeline.minT],
  );

  // Jump by lap or sector (offset +1.2s inside lap N >= 2 so leader/field lap counters update cleanly)
  const jumpLap = useCallback(
    (targetLap) => {
      const clamped = Math.min(raceDetail?.max_lap || 70, Math.max(1, targetLap));
      const t = timeline.lapStartByNum.get(clamped);
      if (t !== undefined) {
        setPlaying(false);
        setTS(Math.min(timeline.maxT, clamped >= 2 ? t + 1.2 : t));
      } else if (demo) {
        setPlaying(false);
        setTS((clamped - 1) * 45);
      }
    },
    [raceDetail?.max_lap, timeline.lapStartByNum, timeline.maxT, demo],
  );

  const jumpSector = useCallback(
    (sectorIdx) => {
      const t0 = timeline.lapStartByNum.get(currentLap) ?? (demo ? (currentLap - 1) * 45 : null);
      const t1 = timeline.lapStartByNum.get(currentLap + 1) ?? (demo ? currentLap * 45 : null);
      if (t0 == null || t1 == null || t1 <= t0) return;
      const fracs = timeline.sectorFracsByLap?.get(currentLap) || [0.02, 0.36, 0.7];
      const frac = fracs[Math.min(2, Math.max(0, sectorIdx - 1))];
      setPlaying(false);
      setTS(t0 + (t1 - t0) * frac);
    },
    [timeline.lapStartByNum, timeline.sectorFracsByLap, currentLap, demo],
  );

  // Keyboard shortcuts: Space play/pause, Arrows +-5s, [ ] +-1 lap
  useEffect(() => {
    const onKey = (e) => {
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
      if (e.code === 'Space') {
        e.preventDefault();
        setPlaying((p) => !p);
      } else if (e.key === 'ArrowRight') {
        setPlaying(false);
        setTS((v) => Math.min(timeline.maxT, v + 5));
      } else if (e.key === 'ArrowLeft') {
        setPlaying(false);
        setTS((v) => Math.max(timeline.minT, v - 5));
      } else if (e.key === '[') jumpLap(currentLap - 1);
      else if (e.key === ']') jumpLap(currentLap + 1);
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [timeline.minT, timeline.maxT, currentLap, jumpLap]);

  const spanT = Math.max(1, timeline.maxT - timeline.minT);
  const gapDrivers = currentSnapshot.cars.filter((c) => c.unavailable);
  const activeOvertakeObj = useMemo(
    () => timeline.overtakes.find((o) => o.id === selectedOvertakeId) || null,
    [timeline.overtakes, selectedOvertakeId],
  );

  const circuitPoints = raceDetail?.circuit?.geometry || [];
  const circuitCorners = raceDetail?.circuit?.corners || [];

  return (
    <div className="rc-workspace" data-testid="race-replay-workspace">
      {/* Top Operational Race Control Header */}
      <div className="rc-topbar">
        <div className="rc-group">
          <strong className="rc-workspace-title">Race Replay</strong>
          <span className={`rc-badge ${demo ? 'amber' : 'green'}`}>
            {demo ? 'SYNTHETIC DEMO REPLAY' : 'HISTORICAL RACE REPLAY'}
          </span>

          {!demo && (
            <>
              <select aria-label="Replay season" className="rc-select" value={season} onChange={(e) => setSeason(Number(e.target.value))}>
                {[2022, 2023, 2024, 2025, 2026].map((y) => (
                  <option key={y} value={y}>{y}</option>
                ))}
              </select>
              <select aria-label="Replay Grand Prix" className="rc-select" value={roundNumber} onChange={(e) => setRoundNumber(Number(e.target.value))}>
                {races.length ? (
                  races.map((r) => (
                    <option key={r.round_number} value={r.round_number}>
                      R{String(r.round_number).padStart(2, '0')} · {r.race_name} {r.has_telemetry ? '[TEL]' : '[LAPS]'}
                    </option>
                  ))
                ) : (
                  <option value={roundNumber}>Round {roundNumber}</option>
                )}
              </select>
            </>
          )}

          <span className={`rc-badge ${activeFlag === 'RED' ? 'red' : activeFlag === 'GREEN' ? 'green' : 'amber'}`}>
            <Flag size={11} /> {activeFlag}
          </span>
          <span className="rc-badge">
            LAP {currentLap} / {raceDetail?.max_lap || '—'}
          </span>
        </div>

        <div className="rc-group">
          {[
            ['overhead', 'Overhead'],
            ['orbit', 'Orbit'],
            ['chase', 'Chase'],
            ['follow', 'Follow'],
            ['trackside', 'Trackside'],
            ['corner', 'Corner'],
          ].map(([id, label]) => (
            <button key={id} type="button" className="rc-btn" aria-pressed={cameraMode === id} onClick={() => setCameraMode(id)}>
              <Camera size={12} /> {label}
            </button>
          ))}

          {cameraMode === 'corner' && circuitCorners.length > 0 && (
            <select aria-label="Replay corner camera" className="rc-select" value={selectedCorner} onChange={(e) => setSelectedCorner(Number(e.target.value))}>
              {circuitCorners.map((c) => (
                <option key={c.number} value={c.number}>T{c.number}</option>
              ))}
            </select>
          )}

          <select aria-label="Replay render quality" className="rc-select" value={quality} onChange={(e) => setQuality(e.target.value)}>
            <option value="high">High</option>
            <option value="balanced">Balanced</option>
            <option value="low-power">Low-Power</option>
          </select>

          {onToggleDemo && (
            <button type="button" className="rc-btn" aria-pressed={demo} onClick={() => onToggleDemo(!demo)}>
              {demo ? 'Exit Demo' : 'Demo Fixtures'}
            </button>
          )}
        </div>
      </div>

      {/* Main Workspace Stage: Left Timing Tower | 3D Track | Right Autopsy Drawer */}
      <div className="rc-stage-grid">
        {/* Left Timing Tower (uses div to avoid fixed sidebar CSS rule collision) */}
        <div role="region" className={`rc-timing-rail ${timingOpen ? '' : 'collapsed'}`} aria-label="Live timing tower">
          <div className="rc-rail-header">
            {timingOpen && (
              <span>
                <Users size={13} style={{ verticalAlign: 'middle', marginRight: 5 }} />
                Timing ({currentSnapshot.cars.length})
              </span>
            )}
            <button type="button" className="rc-btn" style={{ padding: '2px 5px' }} onClick={() => setTimingOpen((v) => !v)} aria-label="Toggle timing tower">
              {timingOpen ? <ChevronLeft size={13} /> : <ChevronRight size={13} />}
            </button>
          </div>

          {timingOpen && (
            <>
              <div style={{ padding: '6px 8px', borderBottom: '1px solid var(--rc-border)', display: 'flex', alignItems: 'center', gap: 6 }}>
                <GitCompare size={12} color="#27F4D2" />
                <select
                  aria-label="Compare telemetry driver"
                  className="rc-select"
                  style={{ flex: 1, fontSize: 12 }}
                  value={comparisonDriver}
                  onChange={(e) => setComparisonDriver(e.target.value)}
                >
                  <option value="">No Compare Driver</option>
                  {currentSnapshot.cars
                    .filter((c) => c.d !== selectedDriver)
                    .map((c) => (
                      <option key={c.d} value={c.d}>vs {c.d} (P{c.p ?? '—'})</option>
                    ))}
                </select>
              </div>
              <div className="rc-timing-list">
                {currentSnapshot.cars.map((c) => {
                  const ty = compoundBadge(c.comp);
                  const isSel = c.d === selectedDriver;
                  const isComp = c.d === comparisonDriver;
                  return (
                    <div
                      key={c.d}
                      role="button"
                      tabIndex={0}
                      className={`rc-timing-row ${isSel ? 'selected' : ''} ${isComp ? 'compared' : ''}`}
                      onClick={() => setSelectedDriver(c.d)}
                      onKeyDown={(e) => {
                        if (e.key === 'Enter' || e.key === ' ') setSelectedDriver(c.d);
                      }}
                    >
                      <span style={{ color: '#8292A5', fontWeight: 600 }}>{c.p ?? '—'}</span>
                      <span style={{ width: 3, height: 14, borderRadius: 2, background: teamColor(c.c) }} />
                      <strong style={{ color: isSel ? '#FFFFFF' : '#F1F4F7' }}>{c.d}</strong>
                      <span className="rc-muted" style={{ textAlign: 'right', fontSize: 12 }}>
                        {c.p === 1 ? 'LEADER' : c.int != null ? `+${Number(c.int).toFixed(1)}s` : '—'}
                      </span>
                      <span className="rc-tyre-pill" style={{ color: ty.color }}>
                        {ty.short}{c.age != null ? c.age : ''}
                      </span>
                      <span style={{ fontSize: 12, textAlign: 'right', color: c.unavailable ? '#F59E0B' : '#6EE7B7' }}>
                        {c.unavailable ? 'GAP' : c.spd != null ? `${Math.round(c.spd)}` : '—'}
                      </span>
                    </div>
                  );
                })}
              </div>
            </>
          )}
        </div>

        {/* Center 3D Track & Multi-Car Playback Canvas */}
        <div className="rc-viewport-wrap">
          <ApexThreeViewport
            points={circuitPoints}
            corners={circuitCorners}
            cars={currentSnapshot.cars}
            selectedDriver={selectedDriver}
            comparisonDriver={comparisonDriver}
            onSelectDriver={(drv) => setSelectedDriver(drv)}
            cameraMode={cameraMode}
            selectedCorner={selectedCorner}
            onSelectCorner={(cn) => {
              setSelectedCorner(cn);
              setCameraMode('corner');
            }}
            flagStatus={activeFlag}
            activeOvertakeFocus={activeOvertakeObj}
            quality={quality}
            onMetrics={setMetrics}
            ariaLabel={`3D Race Replay for ${raceDetail?.race?.race_name || 'Grand Prix'}`}
          />

          <div className="rc-float-bottom-left">
            {activeDriverCar && (
              <span className="rc-badge" style={{ background: 'rgba(21,30,40,0.95)', borderColor: '#5ED9D0' }}>
                {activeDriverCar.d} · P{activeDriverCar.p ?? '—'} ·{' '}
                {activeDriverCar.unavailable ? 'TELEMETRY GAP (NO FABRICATION)' : `${activeDriverCar.spd ?? '—'} km/h (${activeDriverCar.prov})`}
              </span>
            )}
            {gapDrivers.length > 0 && (
              <span className="rc-badge amber">
                {gapDrivers.length} car{gapDrivers.length > 1 ? 's' : ''} in missing-observation gap
              </span>
            )}
            {metrics && (
              <span className="rc-badge green" data-testid="replay-perf-badge">
                {metrics.fps} FPS · {metrics.frameMs} ms · {metrics.drawCalls} draws
              </span>
            )}
          </div>

          {/* Fail-closed error/missing-telemetry banner */}
          {!loading && !demo && (error || (raceDetail && !raceDetail.has_telemetry)) && (
            <div className="rc-overlay-banner">
              <div className="rc-overlay-card" role="alert">
                <AlertTriangle size={22} color="#F59E0B" />
                <h3 style={{ margin: '8px 0 4px' }}>
                  {error ? 'Replay Data Unavailable' : 'Session Telemetry Not Acquired'}
                </h3>
                <p className="rc-muted">
                  {error ||
                    `${raceDetail?.race?.race_name} has lap timing only (${laps.length} laps); car X/Y spatial replay requires telemetry parquet coverage.`}
                </p>
                {onToggleDemo && (
                  <button type="button" className="rc-btn primary" style={{ marginTop: 10 }} onClick={() => onToggleDemo(true)}>
                    Switch to Explicit Demo Mode
                  </button>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Right Overtake Investigation & Race Control Drawer */}
        {rightDrawerOpen && (
          <div role="complementary" className="rc-inspector-rail" aria-label="Overtake autopsy inspector">
            <div className="rc-rail-header">
              <span>Overtake Investigation ({timeline.overtakes.length})</span>
              <button type="button" className="rc-btn" onClick={() => setRightDrawerOpen(false)}>Close</button>
            </div>
            <div className="rc-inspector-body">
              {autopsy?.overtake && (
                <div className="rc-stat-cell" style={{ borderColor: 'rgba(242,45,64,0.5)' }}>
                  <small style={{ color: '#FF8A95' }}>AUTOPSY EVIDENCE ({autopsy.overtake.autopsy?.evidence_tier || 'PROVISIONAL'})</small>
                  <strong style={{ fontSize: 14, marginTop: 4 }}>
                    {autopsy.overtake.attacker} passes {autopsy.overtake.defender} (L{autopsy.overtake.lap_number})
                  </strong>
                  <div className="rc-muted" style={{ marginTop: 4 }}>
                    Origin T{autopsy.overtake.origin_corner ?? '?'} → Completion T{autopsy.overtake.completion_corner ?? '?'} · ΔSpeed{' '}
                    {autopsy.overtake.speed_delta_kmh != null ? `${Number(autopsy.overtake.speed_delta_kmh).toFixed(1)} km/h` : '—'} · Tyre Δ{' '}
                    {autopsy.overtake.tyre_age_delta ?? '—'} laps · DRS: {autopsy.overtake.drs_or_assist ? 'Active' : 'Off'}
                  </div>
                  {autopsy.overtake.autopsy?.stages?.length > 0 && (
                    <ul style={{ margin: '8px 0 0 0', padding: 0, listStyle: 'none', display: 'flex', flexDirection: 'column', gap: 5 }}>
                      {autopsy.overtake.autopsy.stages.map((st, idx) => {
                        const isObj = st && typeof st === 'object';
                        const label = isObj ? st.stage : `Stage ${idx + 1}`;
                        const detail = isObj ? st.detail : String(st);
                        const stTime = isObj && Number.isFinite(Number(st.time_s)) ? Number(st.time_s) : null;
                        const stCorner = isObj && st.corner != null ? Number(st.corner) : null;
                        return (
                          <li key={idx} style={{ background: '#0F161F', border: '1px solid #253344', borderRadius: 4, padding: '5px 7px', fontSize: 12 }}>
                            <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', marginBottom: 2 }}>
                              <strong style={{ color: '#F1F4F7', fontSize: 12 }}>{label}{stCorner != null ? ` · T${stCorner}` : ''}</strong>
                              {stTime !== null && (
                                <button
                                  type="button"
                                  className="rc-btn"
                                  style={{ padding: '1px 5px', minHeight: 20, fontSize: 12 }}
                                  onClick={() => {
                                    setPlaying(false);
                                    setTS(stTime);
                                  }}
                                >
                                  @{stTime.toFixed(1)}s
                                </button>
                              )}
                            </div>
                            <div style={{ color: '#CBD5E1', lineHeight: 1.4 }}>{detail}</div>
                          </li>
                        );
                      })}
                    </ul>
                  )}
                  {autopsy.overtake.autopsy?.alternative_explanations?.length > 0 && (
                    <div style={{ marginTop: 6, fontSize: 12, color: '#94A3B8' }}>
                      {autopsy.overtake.autopsy.alternative_explanations.map((alt, i) => (
                        <div key={i}>• {typeof alt === 'string' ? alt : JSON.stringify(alt)}</div>
                      ))}
                    </div>
                  )}
                  <div className="rc-muted" style={{ marginTop: 6, fontSize: 12 }}>
                    Method: {autopsy.overtake.autopsy?.origin_detection_method || 'telemetry_heuristic'} ·{' '}
                    {autopsy.overtake.autopsy?.confidence_is_calibrated ? 'Calibrated' : 'Un-calibrated heuristic evidence'}. Observational reconstruction, not causal proof.
                  </div>
                </div>
              )}

              <div>
                <div className="rc-section-title">Genuine On-Track Passes (Click to Seek & Autopsy)</div>
                {timeline.overtakes.length ? (
                  timeline.overtakes.slice(0, 35).map((o) => (
                    <button
                      key={o.id}
                      type="button"
                      className="rc-link-row"
                      style={{ borderColor: selectedOvertakeId === o.id ? '#F22D40' : undefined }}
                      onClick={() => handleSelectOvertake(o)}
                    >
                      <span>L{o.lap} · {o.attacker} → {o.defender}</span>
                      <span className="rc-muted">T{o.origin_corner ?? '?'}→T{o.completion_corner ?? '?'}</span>
                    </button>
                  ))
                ) : (
                  <div className="rc-muted">No timestamped genuine overtakes indexed for this race.</div>
                )}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Bottom Operational Transport + Collapsible Synchronized Telemetry Drawer */}
      <div className="rc-bottom-dock">
        <div className="rc-transport-bar">
          <div className="rc-group">
            <button type="button" className="rc-btn primary" onClick={() => setPlaying((p) => !p)} aria-label={playing ? 'Pause replay' : 'Play replay'}>
              {playing ? <Pause size={13} /> : <Play size={13} />}
              {playing ? 'Pause' : 'Play'}
            </button>
            <button
              type="button"
              className="rc-btn"
              onClick={() => {
                setPlaying(false);
                setTS(timeline.minT);
              }}
              aria-label="Reset replay"
            >
              <RotateCcw size={13} />
            </button>
            <select aria-label="Playback speed" className="rc-select" value={speedMult} onChange={(e) => setSpeedMult(Number(e.target.value))}>
              {[0.5, 1, 2, 5, 10].map((m) => (
                <option key={m} value={m}>{m}×</option>
              ))}
            </select>
            <button type="button" className="rc-btn" onClick={() => jumpLap(currentLap - 1)} aria-label="Previous lap">
              <SkipBack size={12} /> L-1
            </button>
            <button type="button" className="rc-btn" onClick={() => jumpLap(currentLap + 1)} aria-label="Next lap">
              L+1 <SkipForward size={12} />
            </button>
            {[1, 2, 3].map((sec) => (
              <button key={sec} type="button" className="rc-btn" onClick={() => jumpSector(sec)}>
                S{sec}
              </button>
            ))}
          </div>

          {/* Interactive Timeline Scrubber with SC/VSC Bands, Overtake Pips & Gap Markers */}
          <div className="rc-scrubber-track">
            <div className="rc-scrubber-bg">
              {timeline.neutralisations.map((n, i) => {
                const leftPct = ((n.start_s - timeline.minT) / spanT) * 100;
                const widthPct = Math.max(0.5, ((n.end_s - n.start_s) / spanT) * 100);
                return (
                  <div
                    key={i}
                    className="rc-neutral-band"
                    title={`${n.type}: ${n.message}`}
                    style={{
                      left: `${leftPct}%`,
                      width: `${widthPct}%`,
                      background: n.type === 'RED' ? '#F22D40' : '#F59E0B',
                    }}
                  />
                );
              })}
            </div>
            {timeline.overtakes.slice(0, 60).map((o) => {
              const leftPct = ((o.t_s - timeline.minT) / spanT) * 100;
              return (
                <button
                  key={o.id}
                  type="button"
                  title={`L${o.lap}: ${o.attacker} passes ${o.defender}`}
                  className="rc-ovt-pip"
                  style={{ left: `${leftPct}%`, border: 0, padding: 0 }}
                  onClick={() => handleSelectOvertake(o)}
                />
              );
            })}
            {gapDrivers.length > 0 && (
              <div
                className="rc-gap-pip"
                title="Missing telemetry gap at current timestamp"
                style={{ left: `${((tS - timeline.minT) / spanT) * 100}%` }}
              />
            )}
            <input
              aria-label="Replay timestamp scrubber"
              className="rc-scrubber-input"
              type="range"
              min={timeline.minT}
              max={timeline.maxT}
              step={0.5}
              value={tS}
              onChange={(e) => {
                setPlaying(false);
                setTS(Number(e.target.value));
              }}
            />
          </div>

          <div className="rc-group">
            <output style={{ fontSize: 12, fontFamily: 'ui-monospace, monospace' }}>
              t={tS.toFixed(1)}s
            </output>
            <button
              type="button"
              className="rc-btn"
              aria-pressed={drawerTab === 'telemetry'}
              onClick={() => setDrawerTab((t) => (t === 'telemetry' ? 'none' : 'telemetry'))}
            >
              <Activity size={12} /> Telemetry
            </button>
            <button
              type="button"
              className="rc-btn"
              aria-pressed={rightDrawerOpen}
              onClick={() => setRightDrawerOpen((v) => !v)}
            >
              Overtakes ({timeline.overtakes.length})
            </button>
          </div>
        </div>

        {drawerTab === 'telemetry' && (
          <div className="rc-telem-drawer">
            <SynchronizedTelemetryStrip
              compareData={compareData}
              driver1={selectedDriver || leaderCar?.d}
              driver2={comparisonDriver}
              lapProgress={lapProgress}
              loading={compareLoading}
              error={compareError}
              demo={demo}
            />
          </div>
        )}
      </div>
    </div>
  );
}
