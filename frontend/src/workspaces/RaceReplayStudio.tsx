import React, { useEffect, useMemo, useRef, useState } from "react";
import { AlertTriangle, Flag, Pause, Play, SkipBack, SkipForward, Timer, TrendingUp } from "lucide-react";
import { apiGet } from "../api/client";
import { CircuitMapCanvas, type CircuitMapCanvasHandle } from "../components/CircuitMapCanvas";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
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
  overtake: "text-[#00D2BE] border-[#00D2BE]/40 bg-[#00D2BE]/10",
  pit: "text-[#F59E0B] border-[#F59E0B]/40 bg-[#F59E0B]/10",
  flag: "text-[#F87171] border-[#EF4444]/40 bg-[#EF4444]/10",
  safety_car: "text-[#FACC15] border-[#FACC15]/40 bg-[#FACC15]/10",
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
        <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono-num text-[#94A3B8]">
          <TyrePill compound={compound(facts.compound)} age={facts.tyre_age_laps ?? null} />
          <span aria-hidden="true">→</span>
          <TyrePill compound={compoundAfter(facts.compound_after)} />
        </div>
        <div className="text-[10px] font-mono-num text-[#CBD5E1]">
          Pit duration: {formatPitDuration(facts)} · L{facts.lap_number ?? moment.lap_number ?? "--"}
        </div>
      </div>
    );
  }
  if (moment.kind === "overtake") {
    return (
      <div className="space-y-1">
        <div className="flex flex-wrap items-center gap-1.5 text-[10px] font-mono-num text-[#94A3B8]">
          <span>{facts.attacker || "ATT"}</span>
          <TyrePill compound={compound(facts.attacker_compound)} />
          <span aria-hidden="true">vs</span>
          <span>{facts.defender || "DEF"}</span>
          <TyrePill compound={compoundAfter(facts.defender_compound)} />
        </div>
        <div className="text-[10px] font-mono-num text-[#CBD5E1]">
          {facts.drs_or_assist ? "DRS/assist flagged" : "No DRS/assist flagged"}
          {facts.completion_corner !== null && facts.completion_corner !== undefined
            ? ` · completed at T${facts.completion_corner}`
            : ""}
        </div>
      </div>
    );
  }
  return (
    <div className="text-[10px] leading-snug text-[#CBD5E1]">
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
      {/* Control Bar */}
      <div className="apex-panel p-3.5 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label">FULL-RACE RECONSTRUCTION & REPLAY</span>
          <h1 className="text-sm font-semibold text-[#EDF2F7]">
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
            className="p-1.5 rounded bg-[#141920] border border-[#1E2631] hover:border-[#00D2BE]"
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
                  // Snap cleanly to rounded frame on pause so tower and map agree
                  const snapped = Math.max(0, Math.min(Math.max(0, frames.length - 1), Math.round(frameFloatRef.current)));
                  frameIndexRef.current = snapped;
                  frameFloatRef.current = snapped;
                  mapRef.current?.clearImperativePositions();
                  setFrameIdx(snapped);
                }
                return !p;
              });
            }}
            disabled={frames.length === 0}
            className="px-3 py-1.5 rounded bg-[#00D2BE]/15 border border-[#00D2BE]/40 text-[#00D2BE] text-xs font-mono-num font-semibold inline-flex items-center gap-1.5 disabled:opacity-40 transition-colors hover:bg-[#00D2BE]/22"
          >
            {playing ? <Pause className="w-3.5 h-3.5" /> : <Play className="w-3.5 h-3.5" />}
            {playing ? "PAUSE" : "PLAY"}
          </button>
          <button
            type="button"
            onClick={() => loadWindow(chunkStart + 360)}
            className="p-1.5 rounded bg-[#141920] border border-[#1E2631] hover:border-[#00D2BE]"
            aria-label="Next 6 minute window"
            title="Next 6 min window"
          >
            <SkipForward className="w-3.5 h-3.5" />
          </button>

          <div className="flex items-center bg-[#080A0D] border border-[#1E2631] rounded p-0.5 font-mono-num text-[11px]">
            {[1, 4, 10, 20].map((sp) => (
              <button
                key={sp}
                type="button"
                onClick={() => setSpeed(sp)}
                className={`px-2 py-0.5 rounded ${speed === sp ? "bg-[#00D2BE]/20 text-[#00D2BE]" : "text-[#64748B]"}`}
                aria-pressed={speed === sp}
              >
                {sp}x
              </button>
            ))}
          </div>

          <span className="font-mono-num text-xs text-[#94A3B8] ml-1 inline-flex items-center gap-1.5">
            <span>t = {frameTime !== null ? `${frameTime.toFixed(1)}s` : "--"}</span>
            {playing && (
              <span className="px-1.5 py-0.5 rounded border border-[#00D2BE]/30 bg-[#00D2BE]/10 text-[9px] text-[#00D2BE]">
                60 FPS
              </span>
            )}
            {loading ? "(loading...)" : ""}
          </span>
        </div>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#EF4444]/40 text-xs text-[#F87171]">{error}</div>
      )}
      {!loading && !error && frames.length === 0 && (
        <div className="apex-panel p-4 text-xs text-[#F59E0B]">
          No replay frames available for this Grand Prix window. Select a telemetry-supported race (★) or jump to another timestamp.
        </div>
      )}

      {/* Recorded Key Moments Rail */}
      <div className="apex-panel p-3 space-y-2.5">
        <div className="flex flex-wrap items-start justify-between gap-2">
          <div>
            <div className="apex-label">RECORDED KEY MOMENTS</div>
            <div className="text-[11px] text-[#64748B]">
              Overtakes, pit-in laps, flags and safety-car messages from the archive. Motives are unknown unless recorded; no causes are inferred.
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-1 bg-[#080A0D] p-0.5 rounded border border-[#1E2631]">
            {MOMENT_FILTERS.map((f) => (
              <button
                key={f.id}
                type="button"
                onClick={() => setMomentFilter(f.id)}
                aria-pressed={momentFilter === f.id}
                className={`px-2 py-1 rounded text-[11px] font-mono-num ${
                  momentFilter === f.id
                    ? "bg-[#00D2BE]/15 text-[#00D2BE]"
                    : "text-[#94A3B8] hover:text-[#EDF2F7]"
                }`}
              >
                {f.label} <span className="text-[#64748B]">{countFor(f.id)}</span>
              </button>
            ))}
          </div>
        </div>

        {momentsLoading && (
          <div className="text-xs font-mono-num text-[#94A3B8]">Loading recorded key moments...</div>
        )}
        {momentsError && !momentsLoading && (
          <div className="rounded border border-[#EF4444]/40 bg-[#EF4444]/5 p-2 text-xs text-[#F87171]">
            {momentsError}
          </div>
        )}
        {!momentsLoading && !momentsError && moments.length === 0 && (
          <div className="text-[11px] text-[#64748B]">
            No recorded key moments for this race: the archive has no genuine on-track overtakes, recorded pit-in laps or notable race-control flags.
          </div>
        )}
        {!momentsLoading && !momentsError && isFilteredEmpty(moments, filteredMoments) && (
          <div className="text-[11px] text-[#64748B]">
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
              const tone = KIND_TONE[m.kind] || "text-[#94A3B8] border-[#1E2631] bg-[#141920]";
              return (
                <button
                  key={m.id}
                  type="button"
                  onClick={() => seekToMoment(m)}
                  title={seekable ? "Seek replay to this moment" : m.seek_note || "Replay is not available for this moment"}
                  aria-label={`${m.title} at ${formatEventTime(m.event_time_s)}${seekable ? ", click to seek replay" : ", replay unavailable"}`}
                  className={`snap-start shrink-0 w-[252px] text-left rounded-lg border p-2.5 flex flex-col gap-1.5 transition-colors ${
                    isActive
                      ? "border-[#00D2BE] bg-[#00D2BE]/5"
                      : "border-[#1E2631] bg-[#0B0F14] hover:border-[#334155]"
                  } ${!seekable ? "opacity-80" : ""}`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded border text-[10px] font-mono-num font-semibold uppercase ${tone}`}>
                      <MomentIcon kind={m.kind} />
                      {momentKindLabel(m.kind)}
                    </span>
                    <span className="font-mono-num text-[10px] text-[#64748B]">
                      L{m.lap_number ?? "--"} · {formatEventTime(m.event_time_s)}
                    </span>
                  </div>
                  <div className="text-xs font-semibold text-[#EDF2F7] leading-snug">{m.title}</div>
                  <MomentFacts moment={m} />
                  <div className="mt-auto flex items-center justify-between gap-2 pt-1 border-t border-[#1E2631]/70">
                    <span className="text-[10px] font-mono-num text-[#94A3B8]">
                      Motive: {m.motive?.inferred ? "inferred" : "unknown"}
                    </span>
                    <span className={`text-[10px] font-mono-num ${seekable ? "text-[#00D2BE]" : "text-[#64748B]"}`}>
                      {seekable ? "Seek →" : "No replay"}
                    </span>
                  </div>
                </button>
              );
            })}
          </div>
        )}

        {focusedMoment && (
          <div className="rounded-lg border border-[#1E2631] bg-[#080A0D]/70 p-3 space-y-2">
            <div className="flex flex-wrap items-start justify-between gap-2">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2 text-[10px] font-mono-num text-[#94A3B8]">
                  <span className="uppercase text-[#00D2BE]">{momentKindLabel(focusedMoment.kind)}</span>
                  <span>{formatEventTime(focusedMoment.event_time_s)}</span>
                  <span>Lap {focusedMoment.lap_number ?? "--"}</span>
                  {focusedMoment.driver_code && <span>Driver {focusedMoment.driver_code}</span>}
                </div>
                <div className="text-sm font-semibold text-[#EDF2F7]">{focusedMoment.title}</div>
                <div className="text-[11px] text-[#94A3B8]">{focusedMoment.summary}</div>
              </div>
              <button
                type="button"
                onClick={() => seekToMoment(focusedMoment)}
                disabled={!focusedMoment.seekable || focusedMoment.seek_time_s === null || focusedMoment.seek_time_s === undefined}
                className="px-2.5 py-1.5 rounded bg-[#00D2BE]/15 border border-[#00D2BE]/40 text-[#00D2BE] text-[11px] font-mono-num font-semibold inline-flex items-center gap-1.5 disabled:opacity-40 disabled:cursor-not-allowed"
                title={focusedMoment.seekable ? "Load replay window and jump to this moment" : focusedMoment.seek_note || "Replay unavailable"}
              >
                <Play className="w-3 h-3" aria-hidden="true" />
                {focusedMoment.seekable ? "Seek replay" : "Replay unavailable"}
              </button>
            </div>

            {!focusedMoment.seekable && (
              <div className="text-[10px] text-[#64748B]">
                {focusedMoment.seek_note || "No replay timeline is recorded for this moment."}
              </div>
            )}

            <div className="flex flex-wrap items-center gap-1.5">
              <span className="inline-flex items-center px-1.5 py-0.5 rounded border border-[#F59E0B]/40 bg-[#F59E0B]/10 text-[10px] font-mono-num font-semibold text-[#F59E0B]">
                {motiveLabel(focusedMoment.motive)}
              </span>
              {focusedMoment.kind === "pit" && (
                <>
                  <span className="inline-flex items-center px-1.5 py-0.5 rounded border border-[#1E2631] bg-[#141920] text-[10px] font-mono-num text-[#CBD5E1]">
                    Tyres: {formatPitCompounds(focusedMoment.facts)}
                    {focusedMoment.facts?.tyre_age_laps !== null && focusedMoment.facts?.tyre_age_laps !== undefined
                      ? ` · age ${focusedMoment.facts.tyre_age_laps}L`
                      : ""}
                  </span>
                  <span className="inline-flex items-center px-1.5 py-0.5 rounded border border-[#1E2631] bg-[#141920] text-[10px] font-mono-num text-[#CBD5E1]">
                    Pit duration: {formatPitDuration(focusedMoment.facts)}
                  </span>
                  {focusedMoment.facts?.in_lap_flags?.length > 0 && (
                    <span className="rounded border border-[#3f3524] bg-[#241d13] px-1.5 py-0.5 text-xs text-[#f8d699]">
                      Recorded on in-lap: {focusedMoment.facts.in_lap_flags.join(", ")}
                    </span>
                  )}
                </>
              )}
              {focusedMoment.kind === "overtake" && (
                <>
                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-[#1E2631] bg-[#141920] text-[10px] font-mono-num text-[#CBD5E1]">
                    {focusedMoment.facts?.attacker || "ATT"}{" "}
                    <TyrePill compound={String(focusedMoment.facts?.attacker_compound || "UNKNOWN").toUpperCase()} />
                  </span>
                  <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded border border-[#1E2631] bg-[#141920] text-[10px] font-mono-num text-[#CBD5E1]">
                    {focusedMoment.facts?.defender || "DEF"}{" "}
                    <TyrePill compound={String(focusedMoment.facts?.defender_compound || "UNKNOWN").toUpperCase()} />
                  </span>
                  <span className="inline-flex items-center px-1.5 py-0.5 rounded border border-[#1E2631] bg-[#141920] text-[10px] font-mono-num text-[#CBD5E1]">
                    {focusedMoment.facts?.drs_or_assist ? "DRS/assist flagged" : "No DRS/assist flagged"}
                  </span>
                </>
              )}
              {focusedMoment.motive?.note && (
                <span className="text-[10px] text-[#64748B]">{focusedMoment.motive.note}</span>
              )}
            </div>

            <div className="pt-1 border-t border-[#1E2631]/70">
              <div className="apex-label mb-1">
                NEARBY RACE CONTROL · OBSERVED WITHIN ±{focusedWindowS}s
              </div>
              {focusedContext.length === 0 ? (
                <div className="text-[11px] text-[#64748B]">
                  No nearby race-control messages were observed in this window.
                </div>
              ) : (
                <div className="space-y-1">
                  {focusedContext.map((c, i) => (
                    <div
                      key={`${c.event_time_s ?? "na"}-${i}`}
                      className="flex flex-wrap items-start gap-x-2 gap-y-0.5 text-[11px] font-mono-num"
                    >
                      <span className="text-[#64748B] shrink-0 w-14">{formatReplayTime(c.event_time_s)}</span>
                      <span className="text-[#64748B] shrink-0">L{c.lap_number ?? "--"}</span>
                      <span className="text-[#F59E0B] shrink-0">{c.flag || c.category || "RC"}</span>
                      <span className="text-[#EDF2F7] min-w-0 flex-1">{c.message}</span>
                      <span className="text-[#64748B] shrink-0">{formatDelta(c.delta_s)}</span>
                    </div>
                  ))}
                  {focusedOmitted > 0 && (
                    <div className="text-[10px] font-mono-num text-[#64748B]">
                      +{focusedOmitted} more observed message{focusedOmitted === 1 ? "" : "s"} in this window not shown.
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Scrubber */}
      <div className="apex-panel p-3 space-y-2">
        <input
          type="range"
          min={0}
          max={Math.max(0, frames.length - 1)}
          value={frameIdx}
          onChange={(e) => {
            const next = Math.max(0, Math.min(Math.max(0, frames.length - 1), Number(e.target.value)));
            setFrameWithAnchor(next);
          }}
          className="w-full accent-[#00D2BE]"
          aria-label="Replay frame scrubber"
        />
        <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono-num text-[#64748B]">
          <span>
            Window {formatReplayTime(chunkStart)} → {formatReplayTime(chunkStart + 420)} · frame {frames.length > 0 ? frameIdx + 1 : 0}/
            {frames.length}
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
            {!momentsLoading && keyMoments?.has_telemetry === false ? " · positions from lap timing (no telemetry)" : ""}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Timing Tower */}
        <div className="xl:col-span-5 apex-panel overflow-hidden">
          <div className="px-3 py-2 border-b border-[#1E2631] flex items-center justify-between">
            <span className="apex-label">SYNCHRONISED TIMING TOWER</span>
            <span className="text-[10px] font-mono-num text-[#64748B]">Click row to focus car</span>
          </div>
          <div className="max-h-[450px] overflow-y-auto apex-scrollbar">
            <table className="w-full text-xs">
              <thead className="bg-[#080A0D] text-[10px] font-mono-num text-[#64748B] uppercase">
                <tr>
                  <th className="px-2.5 py-1.5 text-left">P</th>
                  <th className="px-2.5 py-1.5 text-left">DRV</th>
                  <th className="px-2.5 py-1.5 text-right">LAP</th>
                  <th className="px-2.5 py-1.5 text-right">INT</th>
                  <th className="px-2.5 py-1.5 text-left">TYRE</th>
                  <th className="px-2.5 py-1.5 text-right">SPD</th>
                  <th className="px-2.5 py-1.5 text-right">PROV</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E2631]/60 font-mono-num">
                {cars.map((c: any) => (
                  <tr
                    key={c.d}
                    onClick={() => setSelectedDriver(c.d)}
                    className={`cursor-pointer hover:bg-[#141920] ${
                      selectedDriver === c.d ? "bg-[#00D2BE]/10" : ""
                    }`}
                  >
                    <td className="px-2.5 py-1.5 text-[#94A3B8]">{c.p ?? "--"}</td>
                    <td className="px-2.5 py-1.5 font-semibold text-[#EDF2F7]">{c.d}</td>
                    <td className="px-2.5 py-1.5 text-right text-[#94A3B8]">{c.l ?? "--"}</td>
                    <td className="px-2.5 py-1.5 text-right text-[#94A3B8]">
                      {c.int !== null && c.int !== undefined && Number.isFinite(Number(c.int))
                        ? `+${Number(c.int).toFixed(2)}`
                        : "--"}
                    </td>
                    <td className="px-2.5 py-1.5">
                      <TyrePill compound={c.comp} age={c.age} />
                    </td>
                    <td className="px-2.5 py-1.5 text-right text-[#00D2BE]">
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
                ))}
              </tbody>
            </table>
          </div>
        </div>

        {/* Circuit Map & Race Control */}
        <div className="xl:col-span-7 space-y-4">
          <div className="apex-panel p-3">
            <CircuitMapCanvas
              ref={mapRef}
              carMotionMs={0}
              tweenMs={0}
              circuit={timeline?.circuit || null}
              cars={mapCars}
              highlightDrivers={highlightDrivers}
              showSpeedHeat={false}
              showNetwork={false}
              height={360}
            />
          </div>

          <div className="apex-panel p-3">
            <div className="flex items-center justify-between gap-2 mb-1.5">
              <div className="apex-label">FIA RACE CONTROL TIMELINE</div>
              <span className="text-[10px] font-mono-num text-[#64748B]">
                Race window · {rcTimeline.length} recorded messages
              </span>
            </div>
            {rcTimeline.length === 0 ? (
              <div className="text-[11px] text-[#64748B]">
                No race-control messages are recorded inside the race timeline.
              </div>
            ) : (
              <div className="max-h-52 overflow-y-auto apex-scrollbar space-y-1">
                {rcTimeline.map((rc: any, i: number) => {
                  const isCurrent =
                    frameTime !== null &&
                    rc.event_time_s !== null &&
                    rc.event_time_s !== undefined &&
                    Math.abs(Number(rc.event_time_s) - frameTime) <= 4;
                  return (
                    <div
                      key={`${rc.event_time_s}-${i}`}
                      className={`text-[11px] font-mono-num flex items-start gap-2 ${
                        isCurrent ? "text-[#EDF2F7] bg-[#00D2BE]/10 rounded px-1 -mx-1" : "text-[#94A3B8]"
                      }`}
                    >
                      <span className="text-[#64748B] shrink-0 w-12">{formatReplayTime(rc.event_time_s)}</span>
                      <span className="text-[#64748B] shrink-0 w-7">L{rc.lap_number ?? "--"}</span>
                      <span className="text-[#F59E0B] shrink-0">{rc.flag || rc.category}</span>
                      <span className="text-[#EDF2F7] min-w-0">{rc.message}</span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
};
