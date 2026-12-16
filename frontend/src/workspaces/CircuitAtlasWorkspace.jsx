import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
  ChevronLeft,
  ChevronRight,
  Compass,
  GitBranch,
  Layers,
  Navigation,
  PanelRightClose,
  PanelRightOpen,
  Play,
  Pause,
  AlertTriangle,
} from 'lucide-react';
import ApexThreeViewport from '../engine/ApexThreeViewport.jsx';
import { fetchCircuitDetail, fetchCircuits, fetchCornerDetail } from '../api.js';
import { demoCircuitDetail } from '../fixtures.js';
import {
  SCIENTIFIC_LAYERS,
  classifyCornerSupport,
  evaluateLayerState,
  wilson95,
} from '../contracts/researchOverlays.js';

export default function CircuitAtlasWorkspace({ demo = false, onToggleDemo = null }) {
  const [circuitRows, setCircuitRows] = useState([]);
  const [selectedCircuitId, setSelectedCircuitId] = useState('silverstone');
  const [compareCircuitId, setCompareCircuitId] = useState('');
  const [detail, setDetail] = useState(null);
  const [compareDetail, setCompareDetail] = useState(null);
  const [cornerDetail, setCornerDetail] = useState(null);
  const [activeLayer, setActiveLayer] = useState('overtake_origins');
  const [selectedCorner, setSelectedCorner] = useState(null);
  const [cameraMode, setCameraMode] = useState('orbit');
  const [explorePlaying, setExplorePlaying] = useState(false);
  const [exploreProgress, setExploreProgress] = useState(0);
  const [quality, setQuality] = useState('high');
  const [layersOpen, setLayersOpen] = useState(true);
  const [inspectorOpen, setInspectorOpen] = useState(true);
  const [metrics, setMetrics] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');

  // Load verified circuits catalog (fail-closed, zero silent fixture fallback)
  useEffect(() => {
    if (demo) {
      setCircuitRows([]);
      setDetail(demoCircuitDetail);
      setCompareDetail(null);
      setSelectedCorner(2);
      setError('');
      return undefined;
    }
    const controller = new AbortController();
    setLoading(true);
    setError('');
    fetchCircuits({ signal: controller.signal })
      .then((rows) => {
        setCircuitRows(rows);
        if (rows.length) {
          setSelectedCircuitId((prev) => (rows.some((r) => r.circuit_id === prev) ? prev : rows[0].circuit_id));
        }
      })
      .catch((e) => {
        if (e.name !== 'AbortError') setError(e.message || 'Could not load circuits index');
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [demo]);

  // Unique circuit summaries preferring layouts with verified/non-empty geometry
  const uniqueCircuits = useMemo(() => {
    const byId = new Map();
    for (const r of circuitRows) {
      const cur = byId.get(r.circuit_id);
      if (!cur || (!cur.has_geometry && r.has_geometry)) byId.set(r.circuit_id, r);
    }
    return [...byId.values()].sort((a, b) => String(a.circuit_name).localeCompare(String(b.circuit_name)));
  }, [circuitRows]);

  // Fetch selected circuit full geometry, corner stats, opportunity network & fingerprint
  useEffect(() => {
    if (demo || !selectedCircuitId) return undefined;
    const controller = new AbortController();
    setLoading(true);
    setError('');
    setCornerDetail(null);
    fetchCircuitDetail(selectedCircuitId, { signal: controller.signal })
      .then((d) => {
        setDetail(d);
        const firstCorner = d?.circuit?.corners?.[0]?.number ?? null;
        setSelectedCorner(firstCorner);
      })
      .catch((e) => {
        if (e.name !== 'AbortError') {
          setDetail(null);
          setError(e.message || 'Could not load circuit geometry');
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [demo, selectedCircuitId]);

  // Optional comparison layout fetch
  useEffect(() => {
    if (demo || !compareCircuitId) {
      setCompareDetail(null);
      return undefined;
    }
    const controller = new AbortController();
    fetchCircuitDetail(compareCircuitId, { signal: controller.signal })
      .then((d) => setCompareDetail(d))
      .catch(() => setCompareDetail(null));
    return () => controller.abort();
  }, [demo, compareCircuitId]);

  // Fetch detailed seasonal breakdown whenever selectedCorner changes
  useEffect(() => {
    if (demo || !selectedCircuitId || selectedCorner == null) {
      setCornerDetail(null);
      return undefined;
    }
    const controller = new AbortController();
    fetchCornerDetail(selectedCircuitId, selectedCorner, { signal: controller.signal })
      .then((d) => setCornerDetail(d))
      .catch(() => setCornerDetail(null));
    return () => controller.abort();
  }, [demo, selectedCircuitId, selectedCorner]);

  // Track-level exploration animation sweep
  useEffect(() => {
    if (cameraMode !== 'track_explore' || !explorePlaying) return undefined;
    let last = performance.now();
    let raf;
    const tick = () => {
      const now = performance.now();
      const dt = (now - last) / 1000;
      last = now;
      setExploreProgress((p) => (p + dt * 0.035) % 1);
      raf = requestAnimationFrame(tick);
    };
    raf = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(raf);
  }, [cameraMode, explorePlaying]);

  const circuit = detail?.circuit || {};
  const corners = circuit.corners || [];
  const cornerStats = detail?.corner_stats || [];
  const overtakeEdges = detail?.overtake_edges || [];
  const encounterEdges = detail?.encounter_edges || [];

  const handleSelectCorner = useCallback((cornerNum) => {
    setSelectedCorner(Number(cornerNum));
    setInspectorOpen(true);
    setCameraMode((prev) => (prev === 'overhead' ? 'corner' : prev));
  }, []);

  const stepCorner = useCallback(
    (delta) => {
      if (!corners.length) return;
      const idx = corners.findIndex((c) => Number(c.number) === Number(selectedCorner));
      const nextIdx = idx < 0 ? 0 : (idx + delta + corners.length) % corners.length;
      setSelectedCorner(Number(corners[nextIdx].number));
      setCameraMode('corner');
      setInspectorOpen(true);
    },
    [corners, selectedCorner],
  );

  // Keyboard shortcuts: [ prev corner, ] next corner, O orbit, H overhead
  useEffect(() => {
    const onKey = (e) => {
      if (['INPUT', 'SELECT', 'TEXTAREA'].includes(document.activeElement?.tagName)) return;
      if (e.key === '[') stepCorner(-1);
      else if (e.key === ']') stepCorner(1);
      else if (e.key.toLowerCase() === 'o') setCameraMode('orbit');
      else if (e.key.toLowerCase() === 'h') setCameraMode('overhead');
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [stepCorner]);

  const activeCornerMeta = useMemo(
    () => corners.find((c) => Number(c.number) === Number(selectedCorner)) || null,
    [corners, selectedCorner],
  );
  const activeCornerStat = useMemo(
    () => cornerStats.find((s) => Number(s.corner_number) === Number(selectedCorner)) || null,
    [cornerStats, selectedCorner],
  );

  const supportInfo = useMemo(
    () => classifyCornerSupport(activeCornerStat?.passages, activeCornerStat?.encounters),
    [activeCornerStat],
  );
  const convCI = useMemo(() => {
    if (!activeCornerStat || Number(activeCornerStat.encounters) <= 0) return null;
    const g = Number(activeCornerStat.genuine_overtakes || 0);
    const e = Number(activeCornerStat.encounters);
    if (g > e) return { exceeded: true, passes: g, encounters: e };
    return wilson95(g, e);
  }, [activeCornerStat]);

  // Cross-corner sequential relationships for selected corner
  const upstreamOrigins = useMemo(
    () =>
      overtakeEdges
        .filter((e) => Number(e.completion_corner) === Number(selectedCorner) && Number(e.origin_corner) !== Number(selectedCorner))
        .sort((a, b) => Number(b.pass_count || 0) - Number(a.pass_count || 0))
        .slice(0, 5),
    [overtakeEdges, selectedCorner],
  );
  const downstreamCompletions = useMemo(
    () =>
      overtakeEdges
        .filter((e) => Number(e.origin_corner) === Number(selectedCorner) && Number(e.completion_corner) !== Number(selectedCorner))
        .sort((a, b) => Number(b.pass_count || 0) - Number(a.pass_count || 0))
        .slice(0, 5),
    [overtakeEdges, selectedCorner],
  );

  const activeLayerMeta = useMemo(() => evaluateLayerState(activeLayer, detail, { demo }), [activeLayer, detail, demo]);

  return (
    <div className="rc-workspace" data-testid="circuit-atlas-workspace">
      {/* Top Spatial Command Bar */}
      <div className="rc-topbar">
        <div className="rc-group">
          <strong className="rc-workspace-title">Circuit Atlas</strong>
          <span className={`rc-badge ${demo ? 'amber' : 'green'}`}>
            {demo ? 'SYNTHETIC DEMO FIXTURE' : 'HISTORICAL CIRCUIT ATLAS'}
          </span>

          {!demo && (
            <>
              <select
                aria-label="Circuit selection"
                className="rc-select"
                value={selectedCircuitId}
                onChange={(e) => setSelectedCircuitId(e.target.value)}
              >
                {uniqueCircuits.length ? (
                  uniqueCircuits.map((c) => (
                    <option key={c.circuit_id} value={c.circuit_id}>
                      {c.circuit_name} ({c.country}) · {c.layout_version}
                    </option>
                  ))
                ) : (
                  <option value={selectedCircuitId}>{selectedCircuitId}</option>
                )}
              </select>

              <select
                aria-label="Compare circuit layout"
                className="rc-select"
                value={compareCircuitId}
                onChange={(e) => setCompareCircuitId(e.target.value)}
              >
                <option value="">No comparison layout</option>
                {uniqueCircuits
                  .filter((c) => c.circuit_id !== selectedCircuitId)
                  .map((c) => (
                    <option key={c.circuit_id} value={c.circuit_id}>
                      Compare vs {c.circuit_name}
                    </option>
                  ))}
              </select>
            </>
          )}

          {circuit.length_m && (
            <span className="rc-badge">
              {Number(circuit.length_m).toFixed(0)} m · {corners.length} Corners · {circuit.overtaking_assistance_type || 'DRS'}
            </span>
          )}
        </div>

        <div className="rc-group">
          {[
            ['orbit', 'Orbit'],
            ['overhead', 'Overhead'],
            ['track_explore', 'Track Explore'],
            ['corner', 'Corner Focus'],
          ].map(([id, label]) => (
            <button
              key={id}
              type="button"
              className="rc-btn"
              aria-pressed={cameraMode === id}
              onClick={() => {
                setCameraMode(id);
                if (id === 'track_explore') setExplorePlaying(true);
              }}
            >
              <Compass size={13} />
              {label}
            </button>
          ))}

          <select aria-label="Render quality" className="rc-select" value={quality} onChange={(e) => setQuality(e.target.value)}>
            <option value="high">Quality: High</option>
            <option value="balanced">Quality: Balanced</option>
            <option value="low-power">Quality: Low-Power</option>
          </select>

          {onToggleDemo && (
            <button type="button" className="rc-btn" aria-pressed={demo} onClick={() => onToggleDemo(!demo)}>
              {demo ? 'Exit Demo' : 'Demo Fixtures'}
            </button>
          )}

          <button type="button" className="rc-btn" onClick={() => setInspectorOpen((v) => !v)} aria-label="Toggle corner inspector">
            {inspectorOpen ? <PanelRightClose size={14} /> : <PanelRightOpen size={14} />}
          </button>
        </div>
      </div>

      {/* Main 3D Atlas Canvas + Side Drawers */}
      <div className="rc-stage-grid">
        <div className="rc-viewport-wrap">
          <ApexThreeViewport
            points={circuit.geometry || []}
            comparisonPoints={compareDetail?.circuit?.geometry || []}
            corners={corners}
            cornerStats={cornerStats}
            overtakeEdges={overtakeEdges}
            activeLayer={activeLayer}
            selectedCorner={selectedCorner}
            onSelectCorner={handleSelectCorner}
            cameraMode={cameraMode}
            trackExploreProgress={exploreProgress}
            quality={quality}
            onMetrics={setMetrics}
            ariaLabel={`3D Circuit Atlas for ${circuit.circuit_name || selectedCircuitId}`}
          />

          {/* Floating Left Scientific Layer Stack */}
          <div className="rc-float-top-left">
            <button type="button" className="rc-btn" onClick={() => setLayersOpen((v) => !v)}>
              <Layers size={13} /> Scientific Layers ({SCIENTIFIC_LAYERS.length})
            </button>
            {layersOpen && (
              <div className="rc-layer-panel" role="group" aria-label="Scientific visualization layers">
                {SCIENTIFIC_LAYERS.map((l) => {
                  const st = evaluateLayerState(l.id, detail, { demo });
                  return (
                    <button
                      key={l.id}
                      type="button"
                      className="rc-layer-btn"
                      aria-pressed={activeLayer === l.id}
                      onClick={() => setActiveLayer(l.id)}
                    >
                      <span>{l.label}</span>
                      <span
                        className="rc-muted"
                        style={{
                          fontSize: 12,
                          color: st.available ? '#6EE7B7' : '#FCD34D',
                        }}
                      >
                        {st.status === 'HISTORICAL'
                          ? 'LIVE'
                          : st.status === 'DEMO_FIXTURE'
                            ? 'DEMO'
                            : st.status === 'HISTORICAL_FINGERPRINT'
                              ? 'FP'
                              : 'N/A'}
                      </span>
                    </button>
                  );
                })}
              </div>
            )}
          </div>

          {/* Track Explore Playback Pill */}
          {cameraMode === 'track_explore' && (
            <div className="rc-float-bottom-left" style={{ bottom: 48 }}>
              <div className="rc-badge" style={{ background: 'rgba(21,30,40,0.94)', padding: '6px 10px' }}>
                <button type="button" className="rc-btn" onClick={() => setExplorePlaying((p) => !p)}>
                  {explorePlaying ? <Pause size={12} /> : <Play size={12} />}
                </button>
                <input
                  aria-label="Track exploration progress"
                  type="range"
                  min={0}
                  max={1}
                  step={0.005}
                  value={exploreProgress}
                  onChange={(e) => {
                    setExplorePlaying(false);
                    setExploreProgress(Number(e.target.value));
                  }}
                />
                <span>Lap Sweep {Math.round(exploreProgress * 100)}%</span>
              </div>
            </div>
          )}

          {/* Bottom Provenance & Measured Performance Bar */}
          <div className="rc-float-bottom-left">
            <span className="rc-badge">
              {circuit.source === 'fastf1_sampled_racing_line'
                ? 'Geometry: Sampled Racing Line (Flat 2D · No Elevation Z)'
                : `Geometry: ${circuit.source || 'Unverified'} · Flat 2D · Illustrative Kerbs/Stands`}
            </span>
            {metrics && (
              <span className="rc-badge green" data-testid="atlas-perf-badge">
                {metrics.fps} FPS · {metrics.frameMs} ms · {metrics.drawCalls} draws
              </span>
            )}
          </div>

          {/* Fail-closed missing-data / error card */}
          {!loading && error && !demo && (
            <div className="rc-overlay-banner">
              <div className="rc-overlay-card" role="alert">
                <AlertTriangle size={22} color="#F59E0B" />
                <h3 style={{ margin: '8px 0 4px' }}>Historical Circuit Unavailable</h3>
                <p className="rc-muted">{error}. APEX never silently substitutes synthetic tracks.</p>
                {onToggleDemo && (
                  <button type="button" className="rc-btn primary" style={{ marginTop: 10 }} onClick={() => onToggleDemo(true)}>
                    Launch Explicit Demo Fixture
                  </button>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Collapsible Right Corner & Network Intelligence Drawer (uses div, not <aside>, to avoid fixed global sidebar CSS) */}
        {inspectorOpen && (
          <div role="complementary" className="rc-inspector-rail" aria-label="Corner intelligence drawer">
            <div className="rc-rail-header">
              <div className="rc-group">
                <Navigation size={14} color="#F22D40" />
                <span>{activeCornerMeta ? `Corner T${activeCornerMeta.number}${activeCornerMeta.letter || ''}` : 'Circuit Overview'}</span>
              </div>
              <div className="rc-group">
                <button type="button" className="rc-btn" aria-label="Previous corner" onClick={() => stepCorner(-1)}>
                  <ChevronLeft size={13} />
                </button>
                <button type="button" className="rc-btn" aria-label="Next corner" onClick={() => stepCorner(1)}>
                  <ChevronRight size={13} />
                </button>
              </div>
            </div>

            <div className="rc-inspector-body">
              {/* Active Layer Availability Status */}
              <div className={`rc-empty ${!activeLayerMeta.available ? 'rc-warn' : ''}`} style={{ padding: 9 }}>
                <div className="rc-section-title" style={{ marginBottom: 2 }}>
                  Layer: {SCIENTIFIC_LAYERS.find((l) => l.id === activeLayer)?.label}
                </div>
                <div className="rc-muted" style={{ fontSize: 12 }}>{activeLayerMeta.note}</div>
              </div>

              {/* Compare Layout Summary if active */}
              {compareDetail?.circuit && (
                <div className="rc-stat-cell" style={{ borderColor: 'rgba(56,189,248,0.5)' }}>
                  <small style={{ color: '#38BDF8' }}>LAYOUT COMPARISON (CYAN OVERLAY)</small>
                  <div style={{ fontSize: 12, marginTop: 3 }}>
                    {compareDetail.circuit.circuit_name} ({compareDetail.circuit.layout_version}) —{' '}
                    {Number(compareDetail.circuit.length_m || 0).toFixed(0)} m (
                    {(Number(compareDetail.circuit.length_m || 0) - Number(circuit.length_m || 0)).toFixed(0)} m vs primary)
                  </div>
                </div>
              )}

              {/* Corner Identity, Geometry Validation & Uncertainty */}
              {activeCornerMeta ? (
                <>
                  <div className="rc-group" style={{ justifyContent: 'space-between' }}>
                    <span className={`rc-badge ${supportInfo.status === 'SUPPORTED' ? 'green' : 'amber'}`}>
                      {supportInfo.status}
                    </span>
                    <span className="rc-muted">
                      Dist: {Number(activeCornerMeta.distance_m ?? 0).toFixed(0)} m · Angle: {Number(activeCornerMeta.angle_deg ?? 0).toFixed(0)}°
                    </span>
                  </div>
                  {supportInfo.reason && <div className="rc-muted" style={{ color: '#FCD34D' }}>{supportInfo.reason}</div>}

                  <div className="rc-stat-grid">
                    <div className="rc-stat-cell">
                      <small>Passages</small>
                      <strong>{activeCornerStat ? Number(activeCornerStat.passages).toLocaleString() : '0'}</strong>
                    </div>
                    <div className="rc-stat-cell">
                      <small>Encounters</small>
                      <strong>{activeCornerStat ? Number(activeCornerStat.encounters).toLocaleString() : '0'}</strong>
                    </div>
                    <div className="rc-stat-cell">
                      <small>Origin Creations</small>
                      <strong>{activeCornerStat?.creations ?? 0}</strong>
                    </div>
                    <div className="rc-stat-cell">
                      <small>Genuine Passes</small>
                      <strong>{activeCornerStat?.genuine_overtakes ?? 0}</strong>
                    </div>
                    <div className="rc-stat-cell">
                      <small>Conv. Rate (Wilson 95%)</small>
                      <strong style={{ fontSize: 13 }}>
                        {convCI?.exceeded
                          ? `Ratio ${convCI.passes}/${convCI.encounters} (upstream arrivals)`
                          : convCI
                            ? `${(convCI.rate * 100).toFixed(1)}% [${(convCI.low * 100).toFixed(0)}–${(convCI.high * 100).toFixed(0)}%]`
                            : 'Abstained'}
                      </strong>
                    </div>
                    <div className="rc-stat-cell">
                      <small>Historical Incidents</small>
                      <strong>{activeCornerStat?.incidents ?? 0}</strong>
                    </div>
                  </div>

                  {/* Entry / Apex / Exit Kinematics */}
                  <div>
                    <div className="rc-section-title">Entry / Apex / Exit Performance (p50)</div>
                    <div className="rc-stat-grid">
                      <div className="rc-stat-cell">
                        <small>Entry / Min / Exit (km/h)</small>
                        <strong style={{ fontSize: 13 }}>
                          {activeCornerStat
                            ? `${Math.round(activeCornerStat.entry_speed_p50 || 0)} / ${Math.round(activeCornerStat.min_speed_p50 || 0)} / ${Math.round(activeCornerStat.exit_speed_p50 || 0)}`
                            : '—'}
                        </strong>
                      </div>
                      <div className="rc-stat-cell">
                        <small>Peak Braking</small>
                        <strong style={{ fontSize: 13 }}>
                          {activeCornerStat?.braking_peak_g != null ? `${Number(activeCornerStat.braking_peak_g).toFixed(2)} G` : '—'}
                        </strong>
                      </div>
                    </div>
                  </div>

                  {/* Cross-Corner Influence Network */}
                  <div>
                    <div className="rc-section-title">
                      <GitBranch size={11} style={{ verticalAlign: 'middle', marginRight: 4 }} />
                      Sequential Influence Network (Click corner to focus)
                    </div>
                    {downstreamCompletions.length > 0 && (
                      <div style={{ marginBottom: 6 }}>
                        <div className="rc-muted" style={{ marginBottom: 3 }}>T{selectedCorner} creates passes downstream at:</div>
                        {downstreamCompletions.map((e) => (
                          <button
                            key={`dn-${e.completion_corner}`}
                            type="button"
                            className="rc-link-row"
                            onClick={() => handleSelectCorner(e.completion_corner)}
                          >
                            <span>T{e.origin_corner} → T{e.completion_corner}</span>
                            <span style={{ color: '#F59E0B' }}>{e.pass_count} passes</span>
                          </button>
                        ))}
                      </div>
                    )}
                    {upstreamOrigins.length > 0 && (
                      <div>
                        <div className="rc-muted" style={{ marginBottom: 3 }}>Passes completed at T{selectedCorner} originate at:</div>
                        {upstreamOrigins.map((e) => (
                          <button
                            key={`up-${e.origin_corner}`}
                            type="button"
                            className="rc-link-row"
                            onClick={() => handleSelectCorner(e.origin_corner)}
                          >
                            <span>T{e.origin_corner} → T{e.completion_corner}</span>
                            <span style={{ color: '#27F4D2' }}>{e.pass_count} passes</span>
                          </button>
                        ))}
                      </div>
                    )}
                    {downstreamCompletions.length === 0 && upstreamOrigins.length === 0 && (
                      <div className="rc-muted">No cross-corner sequential overtake arcs logged for this corner.</div>
                    )}
                  </div>

                  {/* Seasonal Corner Breakdown */}
                  {cornerDetail?.seasonal_metrics?.length > 0 && (
                    <div>
                      <div className="rc-section-title">Seasonal Provenance ({cornerDetail.seasonal_metrics.length} races)</div>
                      {cornerDetail.seasonal_metrics.slice(0, 4).map((m, i) => (
                        <div key={i} className="rc-muted" style={{ display: 'flex', justifyContent: 'space-between', padding: '2px 0' }}>
                          <span>{m.season} R{m.round_number}</span>
                          <span>{m.genuine_overtakes_count} ovt / {m.passages_count} pass</span>
                        </div>
                      ))}
                    </div>
                  )}
                </>
              ) : (
                <div className="rc-empty">Click any corner pylon in the 3D scene to inspect corner performance and upstream/downstream passing arcs.</div>
              )}

              <div className="rc-muted" style={{ borderTop: '1px solid var(--rc-border)', paddingTop: 8 }}>
                <strong>Data Limitations:</strong> Geometry source `{circuit.source || 'unknown'}`; `geometry_validation_status = {circuit.geometry_validation_status || 'UNVERIFIED'}`. Terrain, grandstands & kerbs are illustrative only. Missing `z` elevation, pit-lane coordinates, and DRS zone bounds are never invented.
              </div>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
