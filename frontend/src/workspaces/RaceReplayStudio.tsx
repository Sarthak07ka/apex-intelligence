import React, { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, ChevronDown, Flag, Pause, Play, SkipBack, SkipForward, Timer, TrendingUp } from "lucide-react";
import { apiGet } from "../api/client";
import { CircuitMapCanvas, type CircuitMapCanvasHandle } from "../components/CircuitMapCanvas";
import { InfoTooltip, MetricLabel } from "../components/InfoTooltip";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import { getTeamColor } from "../utils/teamColors";
import {
  clampInitialReplayStart,
  filterMoments,
  formatDelta,
  formatEventTime,
  formatPitCompounds,
  formatPitDuration,
  formatReplayTime,
  isFilteredEmpty,
  momentKindLabel,
  motiveLabel,
  type MomentFilter,
  type ReplayMoment,
} from "./replayMoments";

interface KeyMomentsResponse {
  race?: any;
  min_time_s?: number | null;
  max_time_s?: number | null;
  has_telemetry?: boolean;
  replay_available?: boolean;
  context_window_s?: number;
  counts?: Record<string, number>;
  moments?: ReplayMoment[];
}

const MOMENT_FILTERS: Array<{ id: MomentFilter; label: string }> = [
  { id: "all", label: "All" },
  { id: "overtake", label: "Overtakes" },
  { id: "pit", label: "Pit stops" },
  { id: "flag", label: "Flags & SC" },
];

const KIND_TONE: Record<string, string> = {
  overtake: "text-[#00D67D] border-[#00D67D]/40 bg-[#00D67D]/10",
  pit: "text-[#F5C518] border-[#F5C518]/40 bg-[#F5C518]/10",
  flag: "text-[#FF3333] border-[#FF3333]/40 bg-[#FF3333]/10",
  safety_car: "text-[#F5C518] border-[#F5C518]/50 bg-[#F5C518]/15",
};

const MomentIcon: React.FC<{ kind: string }> = ({ kind }) => {
  if (kind === "overtake") return <TrendingUp className="w-3.5 h-3.5" aria-hidden="true" />;
  if (kind === "pit") return <Timer className="w-3.5 h-3.5" aria-hidden="true" />;
  if (kind === "safety_car") return <AlertTriangle className="w-3.5 h-3.5" aria-hidden="true" />;
  return <Flag className="w-3.5 h-3.5" aria-hidden="true" />;
};

const MomentFacts: React.FC<{ moment: ReplayMoment }> = ({ moment }) => {
  const facts = moment.facts || {};
  const compound = (value: any) => (value ? String(value).toUpperCase() : "UNKNOWN");
  const compoundAfter = (value: any) => (value ? String(value).toUpperCase() : "UNKNOWN");

  if (moment.kind === "pit") {
    return (
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono-num text-[#A1A1AA]">
          <TyrePill compound={compound(facts.compound)} age={facts.tyre_age_laps ?? null} />
          <span aria-hidden="true">→</span>
          <TyrePill compound={compoundAfter(facts.compound_after)} />
        </div>
        <div className="text-[10px] font-mono-num text-[#D4D4D8]">
          Pit duration: {formatPitDuration(facts)} · L{facts.lap_number ?? moment.lap_number ?? "--"}
        </div>
      </div>
    );
  }
  if (moment.kind === "overtake") {
    return (
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono-num text-[#A1A1AA]">
          <span>{facts.attacker || "ATT"}</span>
          <TyrePill compound={compound(facts.attacker_compound)} />
          <span aria-hidden="true">vs</span>
          <span>{facts.defender || "DEF"}</span>
          <TyrePill compound={compoundAfter(facts.defender_compound)} />
        </div>
        <div className="text-[10px] font-mono-num text-[#D4D4D8]">
          {facts.drs_or_assist ? "DRS/assist flagged" : "No DRS/assist flagged"}
          {facts.completion_corner !== null && facts.completion_corner !== undefined
            ? ` · completed at T${facts.completion_corner}`
            : ""}
        </div>
      </div>
    );
  }
  return (
    <div className="text-[10px] leading-snug text-[#D4D4D8]">
      {facts.message || facts.flag || facts.category || "Race control message recorded"}
    </div>
  );
};

export const RaceReplayStudio: React.FC = () => {
  const { season, roundNumber, selectedDriver, setSelectedDriver } = useApex();
  const [timeline, setTimeline] = useState<any>(null);
  const [keyMoments, setKeyMoments] = useState<KeyMomentsResponse | null>(null);
  const [momentsLoading, setMomentsLoading] = useState(false);
  const [momentsError, setMomentsError] = useState<string | null>(null);
  const [frames, setFrames] = useState<any[]>([]);
  const [frameIdx, setFrameIdx] = useState(0);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState(4);
  const [chunkStart, setChunkStart] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [momentFilter, setMomentFilter] = useState<MomentFilter>("all");
  const [activeMomentId, setActiveMomentId] = useState<string | null>(null);
  const [momentsOpen, setMomentsOpen] = useState(true);
  const frameIndexRef = useRef(frameIdx);
  const frameFloatRef = useRef(frameIdx);
  const lastCommitTsRef = useRef(0);
  const mapRef = useRef<CircuitMapCanvasHandle | null>(null);
  const playbackAnchorRef = useRef<{ index: number; time: number }>({ index: 0, time: 0 });
  const windowCtrlRef = useRef<AbortController | null>(null);
  const replaySeqRef = useRef(0);

  const setFrameWithAnchor = (nextIdx: number) => {
    frameIndexRef.current = nextIdx;
    frameFloatRef.current = nextIdx;
    lastCommitTsRef.current = performance.now();
    playbackAnchorRef.current = { index: nextIdx, time: lastCommitTsRef.current };
    mapRef.current?.clearImperativePositions();
    setFrameIdx(nextIdx);
  };

  useEffect(() => {
    windowCtrlRef.current?.abort();
    setPlaying(false);
    setTimeline(null);
    setKeyMoments(null);
    setFrames([]);
    setFrameWithAnchor(0);
    setChunkStart(0);
    setActiveMomentId(null);
    setMomentFilter("all");
    setMomentsError(null);
    setError(null);
    if (season == null || roundNumber == null) {
      setLoading(false);
      setMomentsLoading(false);
      return;
    }

    const ctrl = new AbortController();
    const initialSeq = ++replaySeqRef.current;
    setLoading(true);
    setMomentsLoading(true);

    apiGet<KeyMomentsResponse>(`/races/${season}/${roundNumber}/key-moments`, ctrl.signal)
      .then((res) => {
        if (!ctrl.signal.aborted) setKeyMoments(res);
      })
      .catch((e) => {
        if (e?.name !== "AbortError" && !ctrl.signal.aborted) {
          setKeyMoments(null);
          setMomentsError(e?.message || "Failed to load recorded key moments");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setMomentsLoading(false);
      });

    apiGet(`/races/${season}/${roundNumber}`, ctrl.signal)
      .then((res) => {
        if (ctrl.signal.aborted) return null;
        setTimeline(res);
        // Start directly at active green-flag racing (before the first genuine pass, or ~3.5 min in).
        const firstOv = (res.overtakes || []).find(
          (o: any) =>
            o.is_genuine_on_track &&
            o.event_time_s !== null &&
            o.event_time_s !== undefined &&
            Number.isFinite(Number(o.event_time_s)) &&
            Number(o.event_time_s) > 120
        );
        const minT = res.min_time_s != null && Number.isFinite(Number(res.min_time_s)) ? Number(res.min_time_s) : 0;
        const rawStartAt = firstOv ? Number(firstOv.event_time_s) - 25 : minT + 210;
        const startAt = clampInitialReplayStart(res.min_time_s, res.max_time_s, rawStartAt);
        return apiGet(
          `/races/${season}/${roundNumber}/replay?start_s=${startAt}&end_s=${startAt + 420}&step_s=1.0`,
          ctrl.signal
        ).then((rep) => {
          if (ctrl.signal.aborted || replaySeqRef.current !== initialSeq) return;
          setChunkStart(startAt);
          setFrames(rep.frames || []);
          setFrameWithAnchor(0);
        });
      })
      .catch((e) => {
        if (e?.name !== "AbortError" && !ctrl.signal.aborted) {
          setFrames([]);
          setError(e?.message || "Failed to load race replay");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted && replaySeqRef.current === initialSeq) setLoading(false);
      });

    return () => {
      ctrl.abort();
      windowCtrlRef.current?.abort();
    };
  }, [season, roundNumber]);

  useEffect(() => {
    const list = keyMoments?.moments || [];
    setActiveMomentId((prev) => (prev && list.some((m) => m.id === prev) ? prev : list[0]?.id ?? null));
  }, [keyMoments]);

  const loadWindow = (startS: number, opts?: { targetS?: number; momentId?: string }) => {
    if (season == null || roundNumber == null) return;
    const clamped = Math.max(0, startS);
    windowCtrlRef.current?.abort();
    const ctrl = new AbortController();
    windowCtrlRef.current = ctrl;
    const seq = ++replaySeqRef.current;
    if (opts?.momentId) setActiveMomentId(opts.momentId);
    setPlaying(false);
    setFrames([]);
    setFrameWithAnchor(0);
    setLoading(true);
    setError(null);
    apiGet(`/races/${season}/${roundNumber}/replay?start_s=${clamped}&end_s=${clamped + 420}&step_s=1.0`, ctrl.signal)
      .then((rep) => {
        if (ctrl.signal.aborted || replaySeqRef.current !== seq) return;
        const nextFrames: any[] = rep.frames || [];
        setChunkStart(clamped);
        setFrames(nextFrames);
        if (nextFrames.length === 0) {
          setFrameWithAnchor(0);
          setError("No replay frames are available for this window.");
          return;
        }
        let nextIdx = 0;
        if (opts?.targetS !== undefined) {
          let bestDiff = Number.POSITIVE_INFINITY;
          nextFrames.forEach((f: any, i: number) => {
            const diff = Math.abs(Number(f.t) - Number(opts.targetS));
            if (diff < bestDiff) {
              bestDiff = diff;
              nextIdx = i;
            }
          });
        }
        setFrameWithAnchor(Math.max(0, Math.min(nextFrames.length - 1, nextIdx)));
      })
      .catch((e) => {
        if (e?.name !== "AbortError" && !ctrl.signal.aborted && replaySeqRef.current === seq) {
          setFrames([]);
          setError(e?.message || "Failed to load replay window");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted && replaySeqRef.current === seq) setLoading(false);
      });
  };

  const seekToMoment = (moment: ReplayMoment) => {
    setActiveMomentId(moment.id);
    if (!moment.seekable || moment.seek_time_s === null || moment.seek_time_s === undefined) return;
    if (moment.kind === "overtake" && moment.facts?.attacker) {
      setSelectedDriver(String(moment.facts.attacker));
    } else if (moment.kind === "pit" && moment.driver_code) {
      setSelectedDriver(moment.driver_code);
    }
    loadWindow(Math.max(0, moment.seek_time_s - 30), {
      targetS: moment.seek_time_s,
      momentId: moment.id,
    });
  };

  // Compute scale-invariant jump guard from circuit geometry span
  const maxStepJump = useMemo(() => {
    const geom: any[] = timeline?.circuit?.geometry || [];
    if (geom.length < 2) return 2200;
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    for (let i = 0; i < geom.length; i++) {
      const g = geom[i];
      if (!g || !Number.isFinite(g.x) || !Number.isFinite(g.y)) continue;
      if (g.x < minX) minX = g.x;
      if (g.x > maxX) maxX = g.x;
      if (g.y < minY) minY = g.y;
      if (g.y > maxY) maxY = g.y;
    }
    const span = Math.max(maxX - minX, maxY - minY);
    return Number.isFinite(span) && span > 0 ? span * 0.22 : 2200;
  }, [timeline?.circuit]);

  // Pre-index frame car positions for allocation-light 60fps linear interpolation
  const frameCarMaps = useMemo(() => {
    return frames.map((f: any) => {
      const m = new Map<string, { x: number; y: number }>();
      const list: any[] = f?.cars || [];
      for (let i = 0; i < list.length; i++) {
        const c = list[i];
        if (c && c.d && c.x != null && c.y != null && Number.isFinite(c.x) && Number.isFinite(c.y)) {
          m.set(c.d, { x: c.x, y: c.y });
        }
      }
      return m;
    });
  }, [frames]);

  // True 60fps imperative car interpolation; React timing-tower state throttled to ~5-6 Hz
  useEffect(() => {
    if (!playing || frames.length === 0) return;
    const reducedMotion =
      typeof window !== "undefined" &&
      typeof window.matchMedia === "function" &&
      window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const startTime = performance.now();
    playbackAnchorRef.current = { index: frameFloatRef.current, time: startTime };
    lastCommitTsRef.current = startTime;

    const scratchPositions: Array<{ driver_code: string; x: number; y: number }> = [];
    let rafId = 0;
    const lastIdx = frames.length - 1;
    const uiThrottleMs = 180; // ~5.5 Hz React updates for tower / scrubber / timestamp

    const tick = (now: number) => {
      const anchor = playbackAnchorRef.current;
      const elapsedFrames = ((now - anchor.time) * speed) / 1000;
      const nextFloat = Math.max(0, Math.min(lastIdx, anchor.index + elapsedFrames));
      frameFloatRef.current = nextFloat;

      const i0 = Math.floor(nextFloat);
      const i1 = Math.min(lastIdx, i0 + 1);
      const alpha = nextFloat - i0;

      // Imperatively glide car <g> transforms at 60fps without triggering React renders
      if (!reducedMotion && frameCarMaps.length > 1) {
        const map0 = frameCarMaps[i0];
        const map1 = frameCarMaps[i1];
        scratchPositions.length = 0;
        map0.forEach((p0, driverCode) => {
          const p1 = map1.get(driverCode);
          if (p1 && i0 !== i1) {
            const dx = p1.x - p0.x;
            const dy = p1.y - p0.y;
            if (Math.hypot(dx, dy) <= maxStepJump) {
              scratchPositions.push({
                driver_code: driverCode,
                x: p0.x + dx * alpha,
                y: p0.y + dy * alpha,
              });
              return;
            }
          }
          scratchPositions.push({ driver_code: driverCode, x: p0.x, y: p0.y });
        });
        mapRef.current?.setCarPositions(scratchPositions);
      }

      // Throttle React state commits to ~5.5 Hz (or immediately on final frame)
      const finished = i0 >= lastIdx;
      if (finished || (i0 !== frameIndexRef.current && now - lastCommitTsRef.current >= uiThrottleMs)) {
        frameIndexRef.current = i0;
        lastCommitTsRef.current = now;
        setFrameIdx(i0);
      }

      if (finished) {
        mapRef.current?.clearImperativePositions();
        setPlaying(false);
        return;
      }
      rafId = window.requestAnimationFrame(tick);
    };

    rafId = window.requestAnimationFrame(tick);
    return () => {
      window.cancelAnimationFrame(rafId);
    };
  }, [playing, speed, frames.length, frameCarMaps, maxStepJump]);

  const moments = keyMoments?.moments || [];
  const filteredMoments = useMemo(() => filterMoments(moments, momentFilter), [moments, momentFilter]);
  const focusedMoment = useMemo(
    () => filteredMoments.find((m) => m.id === activeMomentId) ?? filteredMoments[0] ?? null,
    [filteredMoments, activeMomentId]
  );
  const countFor = (filter: MomentFilter) => (filter === "all" ? moments.length : filterMoments(moments, filter).length);

  const curFrame = frames[frameIdx] || { t: chunkStart, cars: [] };
  const cars = useMemo(() => curFrame.cars || [], [curFrame.cars]);
  const mapCars = useMemo(
    () =>
      cars.map((c: any) => ({
        driver_code: c.d,
        x: c.x,
        y: c.y,
        position: c.p,
        compound: c.comp,
        speed_kmh: c.spd,
        provenance: c.prov,
      })),
    [cars]
  );
  const highlightDrivers = useMemo(() => (selectedDriver ? [selectedDriver] : []), [selectedDriver]);

  const rcTimeline = useMemo(() => {
    const rows: any[] = timeline?.race_control || [];
    const minT = keyMoments?.min_time_s ?? timeline?.min_time_s ?? null;
    const maxT = keyMoments?.max_time_s ?? timeline?.max_time_s ?? null;
    return rows.filter((rc: any) => {
      if (rc.event_time_s === null || rc.event_time_s === undefined) return false;
      if (minT === null || maxT === null || maxT <= minT) return true;
      return rc.event_time_s >= Number(minT) - 1 && rc.event_time_s <= Number(maxT) + 1;
    });
  }, [timeline, keyMoments]);

  const focusedContext = focusedMoment?.context?.race_control || [];
  const focusedWindowS = Math.round(
    focusedMoment?.context?.window_s ?? keyMoments?.context_window_s ?? 60
  );
  const focusedOmitted = focusedMoment?.context?.omitted_count ?? 0;
  const frameTime =
    curFrame.t !== undefined && curFrame.t !== null && Number.isFinite(Number(curFrame.t))
      ? Number(curFrame.t)
      : null;

  return (
    <div className="space-y-4">
      {/* Control Bar + Attached Timeline Scrubber */}
      <div className="apex-panel p-3.5 space-y-3 apex-enter">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <MetricLabel
              label="FULL-RACE RECONSTRUCTION & REPLAY"
              title="Synchronised 60fps Replay"
              tip="Interpolates car track coordinates cleanly at 60fps while syncing timing-tower gaps, tyres, and race control events."
            />
            <h1 className="text-sm font-semibold text-[#FAFAFA] mt-0.5">
              {timeline?.race?.season
                ? `${timeline.race.season} ${timeline.race.race_name}`
                : roundNumber != null
                  ? `Round ${roundNumber}`
                  : "No race indexed"}
            </h1>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              onClick={() => loadWindow(Math.max(timeline?.min_time_s || 0, chunkStart - 360))}
              className="p-1.5 rounded bg-[#09090B] border border-[#26262E] hover:border-[#E10600] text-[#D4D4D8] transition-colors"
              aria-label="Previous 6 minute window"
              title="Previous 6 min window"
            >
              <SkipBack className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              onClick={() => {
                setPlaying((p) => {
                  if (p) {
                    const snapped = Math.max(
                      0,
                      Math.min(Math.max(0, frames.length - 1), Math.round(frameFloatRef.current))
                    );
                    frameIndexRef.current = snapped;
                    frameFloatRef.current = snapped;
                    mapRef.current?.clearImperativePositions();
                    setFrameIdx(snapped);
                  }
                  return !p;
                });
              }}
              disabled={frames.length === 0}
              className="px-3.5 py-1.5 rounded bg-[#E10600] border border-[#E10600] text-white text-xs font-mono-num font-semibold inline-flex items-center gap-1.5 disabled:opacity-40 transition-colors hover:bg-[#c80500]"
            >
              {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5 fill-current" />}
              {playing ? "PAUSE" : "PLAY"}
            </button>
            <button
              type="button"
              onClick={() => loadWindow(chunkStart + 360)}
              className="p-1.5 rounded bg-[#09090B] border border-[#26262E] hover:border-[#E10600] text-[#D4D4D8] transition-colors"
              aria-label="Next 6 minute window"
              title="Next 6 min window"
            >
              <SkipForward className="w-3.5 h-3.5" />
            </button>

            <div className="flex items-center bg-[#09090B] border border-[#26262E] rounded p-0.5 font-mono-num text-[11px]">
              {[1, 4, 10, 20].map((sp) => (
                <button
                  key={sp}
                  type="button"
                  onClick={() => setSpeed(sp)}
                  className={`px-2 py-0.5 rounded transition-colors ${
                    speed === sp ? "bg-[#E10600] text-white font-semibold" : "text-[#71717A] hover:text-[#FAFAFA]"
                  }`}
                  aria-pressed={speed === sp}
                >
                  {sp}x
                </button>
              ))}
            </div>

            <span className="font-mono-num text-xs text-[#A1A1AA] ml-1 inline-flex items-center gap-1.5">
              <span>t = {frameTime !== null ? `${frameTime.toFixed(1)}s` : "--"}</span>
              {playing && (
                <span className="px-1.5 py-0.5 rounded border border-[#00D67D]/40 bg-[#00D67D]/10 text-[9px] text-[#00D67D] font-semibold">
                  60 FPS
                </span>
              )}
              {loading ? "(loading...)" : ""}
            </span>
          </div>
        </div>

        {/* Scrubber directly under transport controls */}
        <div className="pt-2 border-t border-[#26262E] space-y-1.5">
          <input
            type="range"
            min={0}
            max={Math.max(0, frames.length - 1)}
            value={frameIdx}
            onChange={(e) => {
              const next = Math.max(0, Math.min(Math.max(0, frames.length - 1), Number(e.target.value)));
              setFrameWithAnchor(next);
            }}
            className="w-full accent-[#E10600]"
            aria-label="Replay frame scrubber"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono-num text-[#71717A]">
            <span>
              Window {formatReplayTime(chunkStart)} → {formatReplayTime(chunkStart + 420)} · frame{" "}
              {frames.length > 0 ? frameIdx + 1 : 0}/{frames.length}
            </span>
            <span>
              {momentsLoading
                ? "Loading replay timeline metadata..."
                : momentsError
                  ? "Replay timeline metadata unavailable"
                  : keyMoments?.replay_available
                    ? "Replay timeline recorded"
                    : keyMoments
                      ? "No replay timeline recorded"
                      : "Replay timeline metadata pending..."}
              {!momentsLoading && keyMoments?.has_telemetry === false
                ? " · positions from lap timing (no telemetry)"
                : ""}
            </span>
          </div>
        </div>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#FF3333]/40 text-xs text-[#FF3333]">{error}</div>
      )}
      {!loading && !error && frames.length === 0 && (
        <div className="apex-panel p-4 text-xs text-[#F5C518]">
          No replay frames available for this Grand Prix window. Select a telemetry-supported race (★) or jump to another timestamp.
        </div>
      )}

      {/* Primary Broadcast Stage (ABOVE THE FOLD): Track Map + Timing Tower */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Track Map Dominant Canvas */}
        <div className="xl:col-span-7 apex-panel p-3 apex-enter apex-enter-next">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2 px-1">
            <MetricLabel
              label="LIVE TRACK RECONSTRUCTION"
              tip="Real GPS track spline with smoothly interpolated car dots and the active focus car highlighted. Click any Timing Tower row to follow a car."
            />
            {selectedDriver && (
              <span className="font-mono-num text-[11px] text-[#FAFAFA] inline-flex items-center gap-1.5">
                <span
                  className="w-2 h-2 rounded-full"
                  style={{ backgroundColor: getTeamColor(null, selectedDriver) }}
                />
                FOCUS: <strong>{selectedDriver}</strong>
              </span>
            )}
          </div>
          <CircuitMapCanvas
            ref={mapRef}
            carMotionMs={0}
            tweenMs={0}
            circuit={timeline?.circuit || null}
            cars={mapCars}
            highlightDrivers={highlightDrivers}
            showSpeedHeat={false}
            showNetwork={false}
            height={420}
          />
        </div>

        {/* Synchronised F1 TV Timing Tower */}
        <div className="xl:col-span-5 apex-panel overflow-hidden apex-enter apex-enter-next">
          <div className="px-3.5 py-2.5 border-b border-[#26262E] flex items-center justify-between">
            <MetricLabel
              label="SYNCHRONISED TIMING TOWER"
              tip="Live position order, gap ahead (interval), active tyre compound, speed, and telemetry data provenance."
            />
            <span className="text-[10px] font-mono-num text-[#71717A]">Click row to focus car</span>
          </div>
          <div className="max-h-[430px] overflow-y-auto apex-scrollbar">
            <table className="w-full text-xs">
              <thead className="sticky top-0 z-10 bg-[#09090B] text-[10px] font-mono-num text-[#71717A] uppercase border-b border-[#26262E]">
                <tr>
                  <th className="px-2.5 py-1.5 text-left">P</th>
                  <th className="px-2.5 py-1.5 text-left">DRV</th>
                  <th className="px-2.5 py-1.5 text-right">LAP</th>
                  <th className="px-2.5 py-1.5 text-right">INT</th>
                  <th className="px-2.5 py-1.5 text-left">TYRE</th>
                  <th className="px-2.5 py-1.5 text-right">SPD</th>
                  <th className="px-2.5 py-1.5 text-right">
                    <MetricLabel label="PROV" tip="OBS = observed car telemetry at frame; INT = interpolated position; UNA = unavailable." />
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#26262E] font-mono-num">
                {cars.map((c: any) => {
                  const stripe = getTeamColor(c.constructor_id ?? null, c.d);
                  const active = selectedDriver === c.d;
                  return (
                    <tr
                      key={c.d}
                      onClick={() => setSelectedDriver(c.d)}
                      className={`cursor-pointer hover:bg-[#1A1A20] transition-colors ${
                        active ? "bg-[#E10600]/12" : ""
                      }`}
                    >
                      <td className="px-2.5 py-1.5 text-[#A1A1AA]">{c.p ?? "--"}</td>
                      <td
                        className="px-2.5 py-1.5 font-semibold text-[#FAFAFA] whitespace-nowrap"
                        style={{ borderLeft: `3px solid ${stripe}` }}
                      >
                        {c.d}
                      </td>
                      <td className="px-2.5 py-1.5 text-right text-[#A1A1AA]">{c.l ?? "--"}</td>
                      <td className={`px-2.5 py-1.5 text-right ${c.p === 1 ? "text-[#C084FC] font-semibold" : "text-[#A1A1AA]"}`}>
                        {c.p === 1
                          ? "LDR"
                          : c.int !== null && c.int !== undefined && Number.isFinite(Number(c.int))
                            ? `+${Number(c.int).toFixed(2)}`
                            : "--"}
                      </td>
                      <td className="px-2.5 py-1.5">
                        <TyrePill compound={c.comp} age={c.age} />
                      </td>
                      <td className="px-2.5 py-1.5 text-right text-[#00D67D]">
                        {c.spd !== null && c.spd !== undefined && Number.isFinite(Number(c.spd))
                          ? `${Number(c.spd).toFixed(0)}`
                          : "--"}
                      </td>
                      <td className="px-2.5 py-1.5 text-right">
                        <StatusBadge
                          status={c.prov === "observed" ? "OBSERVED" : c.prov === "interpolated" ? "INTERPOLATED" : "UNAVAILABLE"}
                          label={(c.prov || "unavailable").slice(0, 3).toUpperCase()}
                        />
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Below the Fold: Recorded Key Moments + FIA Race Control */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Recorded Key Moments Compact Collapsible Strip */}
        <div className="xl:col-span-7 apex-panel p-3.5 space-y-2.5 apex-enter apex-enter-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => setMomentsOpen((v) => !v)}
                aria-expanded={momentsOpen}
                className="inline-flex items-center gap-1.5 text-left"
              >
                <ChevronDown
                  className={`w-3.5 h-3.5 text-[#A1A1AA] transition-transform duration-150 ${
                    momentsOpen ? "" : "-rotate-90"
                  }`}
                />
                <MetricLabel
                  label="RECORDED KEY MOMENTS"
                  tip="Overtakes, pit-in stops, and flags extracted strictly from recorded data. Strategic motives are marked unknown unless explicitly logged by race control."
                />
              </button>
              <span className="font-mono-num text-[10px] text-[#71717A]">{moments.length} total</span>
            </div>
            <div className="flex flex-wrap items-center gap-1 bg-[#09090B] p-0.5 rounded border border-[#26262E]">
              {MOMENT_FILTERS.map((f) => (
                <button
                  key={f.id}
                  type="button"
                  onClick={() => setMomentFilter(f.id)}
                  aria-pressed={momentFilter === f.id}
                  className={`px-2 py-0.5 rounded text-[11px] font-mono-num transition-colors ${
                    momentFilter === f.id
                      ? "bg-[#E10600] text-white"
                      : "text-[#A1A1AA] hover:text-[#FAFAFA]"
                  }`}
                >
                  {f.label} <span className={momentFilter === f.id ? "text-white/80" : "text-[#71717A]"}>{countFor(f.id)}</span>
                </button>
              ))}
            </div>
          </div>

          {momentsOpen && (
            <>
              {momentsLoading && (
                <div className="text-xs font-mono-num text-[#A1A1AA]">Loading recorded key moments...</div>
              )}
              {momentsError && !momentsLoading && (
                <div className="rounded border border-[#FF3333]/40 bg-[#FF3333]/5 p-2 text-xs text-[#FF3333]">
                  {momentsError}
                </div>
              )}
              {!momentsLoading && !momentsError && moments.length === 0 && (
                <div className="text-[11px] text-[#71717A]">
                  No recorded key moments for this race: the archive has no genuine on-track overtakes, recorded pit-in laps or notable race-control flags.
                </div>
              )}
              {!momentsLoading && !momentsError && isFilteredEmpty(moments, filteredMoments) && (
                <div className="text-[11px] text-[#71717A]">
                  No {MOMENT_FILTERS.find((f) => f.id === momentFilter)?.label.toLowerCase()} recorded for this race. Choose another filter.
                </div>
              )}

              {filteredMoments.length > 0 && (
                <div
                  className="flex gap-2 overflow-x-auto apex-scrollbar pb-1.5 snap-x"
                  aria-label="Recorded key moments"
                >
                  {filteredMoments.map((m) => {
                    const isActive = focusedMoment?.id === m.id;
                    const seekable = m.seekable && m.seek_time_s !== null && m.seek_time_s !== undefined;
                    const tone = KIND_TONE[m.kind] || "text-[#A1A1AA] border-[#26262E] bg-[#141418]";
                    return (
                      <button
                        key={m.id}
                        type="button"
                        onClick={() => seekToMoment(m)}
                        title={seekable ? "Seek replay to this moment" : m.seek_note || "Replay is not available for this moment"}
                        aria-label={`${m.title} at ${formatEventTime(m.event_time_s)}${seekable ? ", click to seek replay" : ", replay unavailable"}`}
                        className={`snap-start shrink-0 w-[240px] text-left rounded-lg border p-2.5 flex flex-col gap-1.5 transition-colors ${
                          isActive
                            ? "border-[#E10600] bg-[#E10600]/10"
                            : "border-[#26262E] bg-[#09090B] hover:border-[#3F3F46]"
                        } ${!seekable ? "opacity-80" : ""}`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-mono-num font-semibold uppercase ${tone}`}>
                            <MomentIcon kind={m.kind} />
                            {momentKindLabel(m.kind)}
                          </span>
                          <span className="font-mono-num text-[10px] text-[#71717A]">
                            L{m.lap_number ?? "--"} · {formatEventTime(m.event_time_s)}
                          </span>
                        </div>
                        <div className="text-xs font-semibold text-[#FAFAFA] leading-snug">{m.title}</div>
                        <MomentFacts moment={m} />
                        <div className="mt-auto flex items-center justify-between gap-2 pt-1 border-t border-[#26262E]">
                          <span className="text-[10px] font-mono-num text-[#A1A1AA]">
                            Motive: {m.motive?.inferred ? "inferred" : "unknown"}
                          </span>
                          <span className={`text-[10px] font-mono-num ${seekable ? "text-[#E10600]" : "text-[#71717A]"}`}>
                            {seekable ? "Seek →" : "No replay"}
                          </span>
                        </div>
                      </button>
                    );
                  })}
                </div>
              )}

              {focusedMoment && (
                <div className="rounded-lg border border-[#26262E] bg-[#09090B] p-3 space-y-2">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono-num text-[#A1A1AA]">
                        <span className="uppercase text-[#E10600] font-semibold">{momentKindLabel(focusedMoment.kind)}</span>
                        <span>{formatEventTime(focusedMoment.event_time_s)}</span>
                        <span>Lap {focusedMoment.lap_number ?? "--"}</span>
                        {focusedMoment.driver_code && <span>Driver {focusedMoment.driver_code}</span>}
                      </div>
                      <div className="text-sm font-semibold text-[#FAFAFA]">{focusedMoment.title}</div>
                      <div className="text-[11px] text-[#A1A1AA]">{focusedMoment.summary}</div>
                    </div>
                    <button
                      type="button"
                      onClick={() => seekToMoment(focusedMoment)}
                      disabled={!focusedMoment.seekable || focusedMoment.seek_time_s === null || focusedMoment.seek_time_s === undefined}
                      className="px-2.5 py-1.5 rounded bg-[#E10600] border border-[#E10600] text-white text-[11px] font-mono-num font-semibold inline-flex items-center gap-1.5 disabled:opacity-40 disabled:cursor-not-allowed hover:bg-[#c80500]"
                      title={focusedMoment.seekable ? "Load replay window and jump to this moment" : focusedMoment.seek_note || "Replay unavailable"}
                    >
                      <Play className="w-3 h-3 fill-current" aria-hidden="true" />
                      {focusedMoment.seekable ? "Seek replay" : "Replay unavailable"}
                    </button>
                  </div>

                  {!focusedMoment.seekable && (
                    <div className="text-[10px] text-[#71717A]">
                      {focusedMoment.seek_note || "No replay timeline is recorded for this moment."}
                    </div>
                  )}

                  <div className="flex flex-wrap items-center gap-1.5">
                    <InfoTooltip
                      title="Provenance of Motive"
                      content="Unless race control explicitly logged a mechanical or penalty motive, strategic reasons (undercut vs tyre wear) remain marked unknown rather than invented."
                    >
                      <span className="inline-flex items-center px-1.5 py-0.5 rounded border border-[#F5C518]/40 bg-[#F5C518]/10 text-[10px] font-mono-num font-semibold text-[#F5C518] cursor-help">
                        {motiveLabel(focusedMoment.motive)}
                      </span>
                    </InfoTooltip>
                    {focusedMoment.kind === "pit" && (
                      <>
                        <span className="inline-flex items-center px-1.5 py-0.5 rounded border border-[#26262E] bg-[#141418] text-[10px] font-mono-num text-[#D4D4D8]">
                          Tyres: {formatPitCompounds(focusedMoment.facts)}
                          {focusedMoment.facts?.tyre_age_laps !== null && focusedMoment.facts?.tyre_age_laps !== undefined
                            ? ` · age ${focusedMoment.facts.tyre_age_laps}L`
                            : ""}
                        </span>
                        <span className="inline-flex items-center px-1.5 py-0.5 rounded border border-[#26262E] bg-[#141418] text-[10px] font-mono-num text-[#D4D4D8]">
                          Pit duration: {formatPitDuration(focusedMoment.facts)}
                        </span>
                        {focusedMoment.facts?.in_lap_flags?.length > 0 && (
                          <span className="rounded border border-[#F5C518]/40 bg-[#F5C518]/10 px-1.5 py-0.5 text-xs text-[#F5C518]">
                            Recorded on in-lap: {focusedMoment.facts.in_lap_flags.join(", ")}
                          </span>
                        )}
                      </>
                    )}
                    {focusedMoment.kind === "overtake" && (
                      <>
                        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-[#26262E] bg-[#141418] text-[10px] font-mono-num text-[#D4D4D8]">
                          {focusedMoment.facts?.attacker || "ATT"}{" "}
                          <TyrePill compound={String(focusedMoment.facts?.attacker_compound || "UNKNOWN").toUpperCase()} />
                        </span>
                        <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-[#26262E] bg-[#141418] text-[10px] font-mono-num text-[#D4D4D8]">
                          {focusedMoment.facts?.defender || "DEF"}{" "}
                          <TyrePill compound={String(focusedMoment.facts?.defender_compound || "UNKNOWN").toUpperCase()} />
                        </span>
                        <span className="inline-flex items-center px-1.5 py-0.5 rounded border border-[#26262E] bg-[#141418] text-[10px] font-mono-num text-[#D4D4D8]">
                          {focusedMoment.facts?.drs_or_assist ? "DRS/assist flagged" : "No DRS/assist flagged"}
                        </span>
                      </>
                    )}
                    {focusedMoment.motive?.note && (
                      <span className="text-[10px] text-[#71717A]">{focusedMoment.motive.note}</span>
                    )}
                  </div>

                  <div className="pt-1.5 border-t border-[#26262E]">
                    <div className="apex-label mb-1">
                      NEARBY RACE CONTROL · OBSERVED WITHIN ±{focusedWindowS}s
                    </div>
                    {focusedContext.length === 0 ? (
                      <div className="text-[11px] text-[#71717A]">
                        No nearby race-control messages were observed in this window.
                      </div>
                    ) : (
                      <div className="space-y-1">
                        {focusedContext.map((c, i) => (
                          <div
                            key={`${c.event_time_s ?? "na"}-${i}`}
                            className="flex flex-wrap items-start gap-x-2 gap-y-0.5 text-[11px] font-mono-num"
                          >
                            <span className="text-[#71717A] shrink-0 w-14">{formatReplayTime(c.event_time_s)}</span>
                            <span className="text-[#71717A] shrink-0">L{c.lap_number ?? "--"}</span>
                            <span className="text-[#F5C518] shrink-0">{c.flag || c.category || "RC"}</span>
                            <span className="text-[#FAFAFA] min-w-0 flex-1">{c.message}</span>
                            <span className="text-[#71717A] shrink-0">{formatDelta(c.delta_s)}</span>
                          </div>
                        ))}
                        {focusedOmitted > 0 && (
                          <div className="text-[10px] font-mono-num text-[#71717A]">
                            +{focusedOmitted} more observed message{focusedOmitted === 1 ? "" : "s"} in this window not shown.
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                </div>
              )}
            </>
          )}
        </div>

        {/* FIA Race Control Timeline */}
        <div className="xl:col-span-5 apex-panel p-3.5 flex flex-col apex-enter apex-enter-4">
          <div className="flex items-center justify-between gap-2 mb-2 pb-2 border-b border-[#26262E]">
            <MetricLabel
              label="FIA RACE CONTROL TIMELINE"
              tip="Official race-director flags, track limits, Safety Car deployments, and steward notices synchronized to replay time."
            />
            <span className="text-[10px] font-mono-num text-[#71717A]">
              {rcTimeline.length} messages
            </span>
          </div>
          {rcTimeline.length === 0 ? (
            <div className="text-[11px] text-[#71717A]">
              No race-control messages are recorded inside the race timeline.
            </div>
          ) : (
            <div className="max-h-72 overflow-y-auto apex-scrollbar space-y-1">
              {rcTimeline.map((rc: any, i: number) => {
                const isCurrent =
                  frameTime !== null &&
                  rc.event_time_s !== null &&
                  rc.event_time_s !== undefined &&
                  Math.abs(Number(rc.event_time_s) - frameTime) <= 4;
                return (
                  <div
                    key={`${rc.event_time_s}-${i}`}
                    className={`text-[11px] font-mono-num flex items-start gap-2 rounded px-1.5 py-1 ${
                      isCurrent ? "text-[#FAFAFA] bg-[#E10600]/15 border-l-2 border-l-[#E10600]" : "text-[#A1A1AA]"
                    }`}
                  >
                    <span className="text-[#71717A] shrink-0 w-12">{formatReplayTime(rc.event_time_s)}</span>
                    <span className="text-[#71717A] shrink-0 w-7">L{rc.lap_number ?? "--"}</span>
                    <span className="text-[#F5C518] shrink-0">{rc.flag || rc.category}</span>
                    <span className="text-[#FAFAFA] min-w-0">{rc.message}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
