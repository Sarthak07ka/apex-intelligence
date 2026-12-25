import React, {
  forwardRef,
  useCallback,
  useEffect,
  useId,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { RotateCcw, ZoomIn, ZoomOut } from "lucide-react";
import type { CircuitRecord } from "../types/apex";
import { COMPOUND_COLORS } from "./StatusBadge";

export interface MapCarMarker {
  driver_code: string;
  x: number | null;
  y: number | null;
  position?: number | null;
  compound?: string | null;
  speed_kmh?: number | null;
  provenance?: string;
}

export interface OpportunityEdge {
  origin_corner: number;
  conversion_corner: number;
  total_encounters?: number;
  converted_count?: number;
}

export interface CircuitMapCanvasHandle {
  /** Imperatively move car <g> markers at 60fps with zero React re-renders. */
  setCarPositions: (
    positions: ReadonlyArray<{ driver_code: string; x: number | null; y: number | null }>
  ) => void;
  /** Cancel active tweens and clear imperative transform overrides. */
  clearImperativePositions: () => void;
}

interface CircuitMapCanvasProps {
  circuit: CircuitRecord | null;
  selectedCorner?: number | null;
  hoveredCorner?: number | null;
  onSelectCorner?: (cornerNum: number) => void;
  cars?: MapCarMarker[];
  highlightDrivers?: string[];
  opportunityEdges?: OpportunityEdge[];
  overtakeCountsByCorner?: Record<number, number | null> | null;
  showSpeedHeat?: boolean;
  showNetwork?: boolean;
  height?: number;
  /** Legacy CSS transition fallback (used only when tweenMs=0 and not driven imperatively). */
  carMotionMs?: number;
  /** Imperative rAF cubic-out glide duration (ms) between incoming telemetry snapshots. */
  tweenMs?: number;
}

function rotatePoint(x: number, y: number, deg: number): [number, number] {
  const rad = (deg * Math.PI) / 180;
  const c = Math.cos(rad);
  const s = Math.sin(rad);
  return [x * c - y * s, x * s + y * c];
}

function speedToColor(spd: number): string {
  if (spd < 110) return "#EF4444";
  if (spd < 185) return "#F59E0B";
  if (spd < 255) return "#00D2BE";
  return "#38BDF8";
}

function prefersReducedMotion(): boolean {
  if (typeof window === "undefined" || typeof window.matchMedia !== "function") return false;
  return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

function easeOutCubic(t: number): number {
  const inv = 1 - Math.max(0, Math.min(1, t));
  return 1 - inv * inv * inv;
}

/** Slate -> Amber -> Crimson corner overtake density scale. */
function overtakeDensityColors(count: number | null | undefined, maxCount: number): {
  fill: string;
  stroke: string;
  text: string;
} {
  if (count === null || count === undefined) {
    return { fill: "#0E1217", stroke: "#334155", text: "#94A3B8" };
  }
  if (count <= 0) {
    return { fill: "#131922", stroke: "#475569", text: "#CBD5E1" };
  }
  const ratio = Math.min(1, count / Math.max(1, maxCount));
  if (ratio < 0.34) {
    return { fill: "#2B2111", stroke: "#F59E0B", text: "#FDE68A" };
  }
  if (ratio < 0.7) {
    return { fill: "#3B1B12", stroke: "#F97316", text: "#FFEDD5" };
  }
  return { fill: "#451218", stroke: "#EF4444", text: "#FEE2E2" };
}

const TrackLayer = React.memo(function TrackLayer({
  points,
  zoom,
  showHeat,
}: {
  points: { sx: number; sy: number; speed: number }[];
  zoom: number;
  showHeat: boolean;
}) {
  const polyline = useMemo(() => points.map((point) => `${point.sx},${point.sy}`).join(" "), [points]);
  const heatPaths = useMemo(() => {
    const paths = new Map<string, string>();
    for (let index = 0; index < points.length - 1; index++) {
      const from = points[index];
      const to = points[index + 1];
      const color = speedToColor(from.speed);
      const segment = `M${from.sx.toFixed(1)},${from.sy.toFixed(1)}L${to.sx.toFixed(1)},${to.sy.toFixed(1)}`;
      paths.set(color, (paths.get(color) ?? "") + segment);
    }
    return Array.from(paths);
  }, [points]);
  const scale = Math.sqrt(zoom);
  return (
    <g fill="none" strokeLinecap="round" strokeLinejoin="round">
      <polyline points={polyline} stroke="#1B232E" strokeWidth={10.5 / scale} />
      {showHeat ? (
        heatPaths.map(([color, path]) => (
          <path key={color} d={path} stroke={color} strokeWidth={3.1 / scale} strokeOpacity={0.92} />
        ))
      ) : (
        <polyline points={polyline} stroke="#475569" strokeWidth={3.1 / scale} />
      )}
    </g>
  );
});

const CarMarker = React.memo(function CarMarker({
  car,
  x,
  y,
  zoom,
  highlighted,
  motionMs,
  teleportThreshold,
  useImperative,
  registerNode,
}: {
  car: MapCarMarker;
  x: number;
  y: number;
  zoom: number;
  highlighted: boolean;
  motionMs: number;
  teleportThreshold: number;
  useImperative: boolean;
  registerNode: (code: string, node: SVGGElement | null) => void;
}) {
  const gRef = useRef<SVGGElement | null>(null);
  const previous = useRef({ x, y });
  const distance = Math.hypot(x - previous.current.x, y - previous.current.y);

  useLayoutEffect(() => {
    registerNode(car.driver_code, gRef.current);
    return () => registerNode(car.driver_code, null);
  }, [car.driver_code, registerNode]);

  useLayoutEffect(() => {
    previous.current = { x, y };
  }, [x, y]);

  const scale = Math.sqrt(zoom);
  const color = highlighted
    ? "#00D2BE"
    : COMPOUND_COLORS[(car.compound || "UNKNOWN").toUpperCase()] || "#00D2BE";
  const shouldAnimateCss =
    !useImperative && motionMs > 0 && Number.isFinite(distance) && distance <= teleportThreshold;

  return (
    <g
      ref={gRef}
      className={shouldAnimateCss ? "apex-car-motion" : undefined}
      style={
        useImperative
          ? {
              transform: `translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0)`,
              willChange: "transform",
            }
          : {
              transform: `translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0)`,
              transitionDuration: `${motionMs}ms`,
            }
      }
    >
      {highlighted && (
        <circle
          r={11.5 / scale}
          fill="none"
          stroke="#00D2BE"
          strokeWidth={1.3 / scale}
          strokeOpacity={0.55}
        />
      )}
      <circle
        r={(highlighted ? 7.5 : 5.4) / scale}
        fill={color}
        stroke="#080A0D"
        strokeWidth={1.5 / scale}
        strokeDasharray={car.provenance === "interpolated" ? "2 1.5" : undefined}
      />
      <text
        x={8.2 / scale}
        y={3 / scale}
        fontSize={8.5 / scale}
        fontWeight={highlighted ? 700 : 600}
        fontFamily="JetBrains Mono Variable, JetBrains Mono, monospace"
        fill={highlighted ? "#00D2BE" : "#EDF2F7"}
      >
        {car.driver_code}
      </text>
    </g>
  );
});

interface TweenState {
  fromX: number;
  fromY: number;
  toX: number;
  toY: number;
  curX: number;
  curY: number;
  startTime: number;
}

export const CircuitMapCanvas = forwardRef<CircuitMapCanvasHandle, CircuitMapCanvasProps>(
  function CircuitMapCanvas(
    {
      circuit,
      selectedCorner,
      hoveredCorner,
      onSelectCorner,
      cars = [],
      highlightDrivers = [],
      opportunityEdges = [],
      overtakeCountsByCorner = null,
      showSpeedHeat = true,
      showNetwork = true,
      height = 420,
      carMotionMs = 155,
      tweenMs = 0,
    },
    ref
  ) {
    const [zoom, setZoom] = useState(1);
    const [pan, setPan] = useState({ x: 0, y: 0 });
    const svgRef = useRef<SVGSVGElement | null>(null);
    const markerId = `apexArrow-${useId().replace(/:/g, "")}`;
    const panRafRef = useRef<number | null>(null);
    const carNodesRef = useRef<Map<string, SVGGElement>>(new Map());
    const tweenStatesRef = useRef<Map<string, TweenState>>(new Map());
    const imperativeCoordsRef = useRef<Map<string, { x: number; y: number }>>(new Map());
    const tweenRafRef = useRef<number | null>(null);
    const imperativeActiveRef = useRef(false);

    const dragRef = useRef<{
      active: boolean;
      sx: number;
      sy: number;
      px: number;
      py: number;
      scaleX: number;
      scaleY: number;
      lastX: number;
      lastY: number;
    }>({
      active: false,
      sx: 0,
      sy: 0,
      px: 0,
      py: 0,
      scaleX: 1,
      scaleY: 1,
      lastX: 0,
      lastY: 0,
    });

    const registerCarNode = useCallback((code: string, node: SVGGElement | null) => {
      if (node) {
        carNodesRef.current.set(code, node);
      } else {
        carNodesRef.current.delete(code);
      }
    }, []);

    const cancelTween = useCallback(() => {
      if (tweenRafRef.current !== null) {
        window.cancelAnimationFrame(tweenRafRef.current);
        tweenRafRef.current = null;
      }
    }, []);

    useEffect(() => {
      return () => {
        cancelTween();
        if (panRafRef.current !== null) {
          window.cancelAnimationFrame(panRafRef.current);
          panRafRef.current = null;
        }
      };
    }, [cancelTween]);

    const highlightKey = highlightDrivers.filter(Boolean).join("\0");
    const highlightSet = useMemo(
      () => new Set(highlightKey ? highlightKey.split("\0") : []),
      [highlightKey]
    );

    const circuitRef = useRef(circuit);
    circuitRef.current = circuit;
    const geomLen = circuit?.geometry?.length ?? 0;
    const firstPt = geomLen > 0 ? circuit!.geometry![0] : null;
    const lastPt = geomLen > 0 ? circuit!.geometry![geomLen - 1] : null;
    const circuitKey = circuit
      ? `${circuit.circuit_id ?? ""}|${circuit.layout_version ?? ""}|${circuit.rotation_deg ?? 0}|${geomLen}|${firstPt?.x ?? ""},${firstPt?.y ?? ""}|${lastPt?.x ?? ""},${lastPt?.y ?? ""}|${circuit.corners?.length ?? 0}`
      : "";

    useEffect(() => {
      const el = svgRef.current;
      if (!el) return;
      const onWheel = (e: WheelEvent) => {
        if (!e.ctrlKey && !e.metaKey) return;
        e.preventDefault();
        setZoom((z) => Math.max(0.7, Math.min(4.5, z * (e.deltaY < 0 ? 1.12 : 0.89))));
      };
      el.addEventListener("wheel", onWheel, { passive: false });
      return () => el.removeEventListener("wheel", onWheel);
    }, [circuit?.circuit_id, geomLen]);

    const proj = useMemo(() => {
      const cur = circuitRef.current;
      if (!cur || !cur.geometry || cur.geometry.length === 0) return null;
      const rot = cur.rotation_deg || 0;
      const validGeom = cur.geometry.filter((g) => g != null && Number.isFinite(g.x) && Number.isFinite(g.y));
      if (validGeom.length === 0) return null;
      const pts = validGeom.map((g) => {
        const [rx, ry] = rotatePoint(g.x, g.y, rot);
        return { rx, ry: -ry, d: g.d, speed: Number.isFinite(g.speed) ? g.speed : 0 };
      });
      const xs = pts.map((p) => p.rx);
      const ys = pts.map((p) => p.ry);
      const minX = Math.min(...xs);
      const maxX = Math.max(...xs);
      const minY = Math.min(...ys);
      const maxY = Math.max(...ys);
      const span = Math.max(maxX - minX, maxY - minY, 1);
      const vbW = 760;
      const vbH = 480;
      const pad = 48;
      const scale = Math.min(
        (vbW - pad * 2) / (maxX - minX || 1),
        (vbH - pad * 2) / (maxY - minY || 1)
      );
      const ox = (vbW - (maxX - minX) * scale) / 2 - minX * scale;
      const oy = (vbH - (maxY - minY) * scale) / 2 - minY * scale;

      const toSvg = (x: number, y: number): [number, number] => {
        const [rx, ry] = rotatePoint(x, y, rot);
        return [rx * scale + ox, -ry * scale + oy];
      };

      const trackPts = pts.map((p) => ({
        sx: p.rx * scale + ox,
        sy: p.ry * scale + oy,
        speed: p.speed,
        d: p.d,
      }));

      const cornersSvg = (cur.corners || [])
        .filter((c) => c != null && Number.isFinite(c.x) && Number.isFinite(c.y))
        .map((c) => {
          const [sx, sy] = toSvg(c.x, c.y);
          return { ...c, sx, sy };
        });

      const teleportThreshold = Math.max(vbW, vbH) * 0.25;
      return { vbW, vbH, trackPts, cornersSvg, toSvg, span, teleportThreshold };
    }, [circuitKey]);

    const projRef = useRef(proj);
    projRef.current = proj;

    // Reset tween states when switching circuits
    useEffect(() => {
      cancelTween();
      tweenStatesRef.current.clear();
      imperativeCoordsRef.current.clear();
      imperativeActiveRef.current = false;
    }, [circuitKey, cancelTween]);

    // Expose imperative 60fps handle for RaceReplayStudio
    useImperativeHandle(
      ref,
      () => ({
        setCarPositions(positions) {
          const p = projRef.current;
          if (!p) return;
          cancelTween();
          imperativeActiveRef.current = true;
          for (let i = 0; i < positions.length; i++) {
            const car = positions[i];
            if (car.x == null || car.y == null || !Number.isFinite(car.x) || !Number.isFinite(car.y)) continue;
            const node = carNodesRef.current.get(car.driver_code);
            const [sx, sy] = p.toSvg(car.x, car.y);
            imperativeCoordsRef.current.set(car.driver_code, { x: sx, y: sy });
            if (node) {
              node.style.transform = `translate3d(${sx.toFixed(2)}px, ${sy.toFixed(2)}px, 0)`;
            }
            const st = tweenStatesRef.current.get(car.driver_code);
            if (st) {
              st.curX = sx;
              st.curY = sy;
              st.toX = sx;
              st.toY = sy;
            }
          }
        },
        clearImperativePositions() {
          cancelTween();
          imperativeCoordsRef.current.clear();
          imperativeActiveRef.current = false;
        },
      }),
      [cancelTween]
    );

    // Smooth rAF tween between incoming WebSocket telemetry snapshots (e.g. LivePitWall tweenMs=900)
    useEffect(() => {
      if (!proj || tweenMs <= 0 || imperativeActiveRef.current) return;
      const reduced = prefersReducedMotion();
      const now = performance.now();
      let needsLoop = false;

      for (let i = 0; i < cars.length; i++) {
        const car = cars[i];
        if (car.x == null || car.y == null || !Number.isFinite(car.x) || !Number.isFinite(car.y)) continue;
        const [toX, toY] = proj.toSvg(car.x, car.y);
        const existing = tweenStatesRef.current.get(car.driver_code);
        const node = carNodesRef.current.get(car.driver_code);

        if (!existing || reduced) {
          tweenStatesRef.current.set(car.driver_code, {
            fromX: toX,
            fromY: toY,
            toX,
            toY,
            curX: toX,
            curY: toY,
            startTime: now,
          });
          if (node) node.style.transform = `translate3d(${toX.toFixed(2)}px, ${toY.toFixed(2)}px, 0)`;
          continue;
        }

        const jump = Math.hypot(toX - existing.curX, toY - existing.curY);
        if (jump > proj.teleportThreshold || jump < 0.05) {
          existing.fromX = toX;
          existing.fromY = toY;
          existing.toX = toX;
          existing.toY = toY;
          existing.curX = toX;
          existing.curY = toY;
          existing.startTime = now;
          if (node) node.style.transform = `translate3d(${toX.toFixed(2)}px, ${toY.toFixed(2)}px, 0)`;
        } else {
          existing.fromX = existing.curX;
          existing.fromY = existing.curY;
          existing.toX = toX;
          existing.toY = toY;
          existing.startTime = now;
          needsLoop = true;
        }
      }

      if (!needsLoop) return;
      cancelTween();
      const duration = Math.max(80, tweenMs);

      const step = (ts: number) => {
        if (imperativeActiveRef.current) {
          tweenRafRef.current = null;
          return;
        }
        let anyActive = false;
        tweenStatesRef.current.forEach((st, code) => {
          const rawT = (ts - st.startTime) / duration;
          if (rawT >= 1) {
            if (st.curX !== st.toX || st.curY !== st.toY) {
              st.curX = st.toX;
              st.curY = st.toY;
              const node = carNodesRef.current.get(code);
              if (node) node.style.transform = `translate3d(${st.toX.toFixed(2)}px, ${st.toY.toFixed(2)}px, 0)`;
            }
            return;
          }
          anyActive = true;
          const eased = easeOutCubic(rawT);
          const x = st.fromX + (st.toX - st.fromX) * eased;
          const y = st.fromY + (st.toY - st.fromY) * eased;
          st.curX = x;
          st.curY = y;
          const node = carNodesRef.current.get(code);
          if (node) node.style.transform = `translate3d(${x.toFixed(2)}px, ${y.toFixed(2)}px, 0)`;
        });

        tweenRafRef.current = anyActive ? window.requestAnimationFrame(step) : null;
      };

      tweenRafRef.current = window.requestAnimationFrame(step);
      return cancelTween;
    }, [cars, proj, tweenMs, cancelTween]);

    // Precompute track-progress highlight segment around selected or hovered corner
    const focusCornerNum = hoveredCorner ?? selectedCorner ?? null;
    const focusHighlightPath = useMemo(() => {
      if (!proj || focusCornerNum == null) return null;
      const corner = proj.cornersSvg.find((c) => c.number === focusCornerNum);
      if (!corner || !Number.isFinite(corner.distance_m)) return null;
      const targetD = Number(corner.distance_m);
      const pts = proj.trackPts;
      if (pts.length < 2) return null;
      const totalD = pts[pts.length - 1].d ?? 0;
      const halfWindow = 165;
      const matching = pts.filter((pt) => {
        if (!Number.isFinite(pt.d)) return false;
        let diff = Math.abs(pt.d - targetD);
        if (totalD > 1000) diff = Math.min(diff, totalD - diff);
        return diff <= halfWindow;
      });
      if (matching.length >= 2) {
        return matching.map((p) => `${p.sx.toFixed(1)},${p.sy.toFixed(1)}`).join(" ");
      }
      // Fallback: nearest geometry points by Euclidean distance
      const byDist = pts
        .map((p, idx) => ({ idx, p, dist: Math.hypot(p.sx - corner.sx, p.sy - corner.sy) }))
        .sort((a, b) => a.dist - b.dist);
      const centerIdx = byDist[0]?.idx ?? 0;
      const slice = pts.slice(Math.max(0, centerIdx - 6), Math.min(pts.length, centerIdx + 7));
      return slice.length >= 2 ? slice.map((p) => `${p.sx.toFixed(1)},${p.sy.toFixed(1)}`).join(" ") : null;
    }, [proj, focusCornerNum]);

    const maxOvertakeCount = useMemo(() => {
      if (!overtakeCountsByCorner) return 0;
      let max = 0;
      for (const v of Object.values(overtakeCountsByCorner)) {
        if (typeof v === "number" && Number.isFinite(v) && v > max) max = v;
      }
      return max;
    }, [overtakeCountsByCorner]);

    const hasCornerHeat = Boolean(overtakeCountsByCorner && Object.keys(overtakeCountsByCorner).length > 0);

    if (!circuit || !proj) {
      return (
        <div
          style={{ height }}
          className="apex-well flex flex-col items-center justify-center text-center p-6 text-[#94A3B8]"
        >
          <div className="text-xs font-mono-num uppercase tracking-wider text-[#64748B] mb-1">
            Circuit Geometry Unavailable
          </div>
          <div className="text-xs max-w-sm">
            {circuit?.circuit_name || "Selected circuit"} currently has metadata only. Select a telemetry-supported Grand
            Prix to inspect full track geometry, corner telemetry, and trajectory overlay.
          </div>
        </div>
      );
    }

    const cornerLookup = new Map(proj.cornersSvg.map((c) => [c.number, c]));
    const useImperativeCars = tweenMs > 0 || carMotionMs === 0;

    return (
      <div className="relative apex-well overflow-hidden select-none" style={{ height }}>
        {/* Provenance & Controls Overlay */}
        <div className="absolute top-2.5 left-3 z-10 flex items-center gap-2 pointer-events-none">
          <span className="px-2 py-0.5 rounded bg-[#080A0D]/88 border border-[#1E2631] text-[10px] font-mono-num text-[#94A3B8]">
            {circuit.circuit_name} ·{" "}
            {circuit.length_m != null && Number.isFinite(circuit.length_m)
              ? `${(circuit.length_m / 1000).toFixed(3)} km`
              : "Length N/A"}{" "}
            · {circuit.overtaking_assistance_type}
          </span>
          {circuit.registration_uncertainty_m && (
            <span className="px-2 py-0.5 rounded bg-[#080A0D]/88 border border-[#1E2631] text-[10px] font-mono-num text-[#64748B]">
              ±{circuit.registration_uncertainty_m}m reg
            </span>
          )}
        </div>

        <div className="absolute top-2.5 right-3 z-10 flex items-center gap-1">
          <button
            type="button"
            onClick={() => setZoom((z) => Math.min(4, z * 1.25))}
            aria-label="Zoom in circuit map"
            className="p-1.5 rounded bg-[#0E1217]/90 border border-[#1E2631] text-[#94A3B8] hover:text-[#EDF2F7] hover:border-[#2C3746] transition-colors"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => setZoom((z) => Math.max(0.75, z * 0.8))}
            aria-label="Zoom out circuit map"
            className="p-1.5 rounded bg-[#0E1217]/90 border border-[#1E2631] text-[#94A3B8] hover:text-[#EDF2F7] hover:border-[#2C3746] transition-colors"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={() => {
              setZoom(1);
              setPan({ x: 0, y: 0 });
            }}
            aria-label="Reset circuit map view"
            className="p-1.5 rounded bg-[#0E1217]/90 border border-[#1E2631] text-[#94A3B8] hover:text-[#EDF2F7] hover:border-[#2C3746] transition-colors"
          >
            <RotateCcw className="w-3.5 h-3.5" />
          </button>
        </div>

        <div className="absolute bottom-2.5 left-3 right-3 z-10 flex flex-wrap items-center justify-between gap-2 pointer-events-none">
          {showSpeedHeat ? (
            <div className="flex items-center gap-2 px-2 py-1 rounded bg-[#080A0D]/88 border border-[#1E2631] text-[10px] font-mono-num text-[#94A3B8]">
              <span className="flex items-center gap-1">
                <span className="w-2 h-1.5 bg-[#EF4444] inline-block rounded-[1px]" /> &lt;110
              </span>
              <span className="flex items-center gap-1">
                <span className="w-2 h-1.5 bg-[#F59E0B] inline-block rounded-[1px]" /> 110–185
              </span>
              <span className="flex items-center gap-1">
                <span className="w-2 h-1.5 bg-[#00D2BE] inline-block rounded-[1px]" /> 185–255
              </span>
              <span className="flex items-center gap-1">
                <span className="w-2 h-1.5 bg-[#38BDF8] inline-block rounded-[1px]" /> 255+ km/h
              </span>
            </div>
          ) : (
            <span />
          )}

          {hasCornerHeat && (
            <div className="flex items-center gap-2 px-2 py-1 rounded bg-[#080A0D]/88 border border-[#1E2631] text-[10px] font-mono-num text-[#94A3B8]">
              <span className="text-[#64748B] uppercase tracking-wider">Passes</span>
              <span className="flex items-center gap-1">
                <span className="w-2 h-2 rounded-full bg-[#131922] border border-[#475569]" /> 0
              </span>
              <span className="flex items-center gap-1">
                <span className="w-2 h-2 rounded-full bg-[#2B2111] border border-[#F59E0B]" /> Low
              </span>
              <span className="flex items-center gap-1">
                <span className="w-2 h-2 rounded-full bg-[#451218] border border-[#EF4444]" />{" "}
                {maxOvertakeCount > 0 ? maxOvertakeCount : "Peak"}
              </span>
            </div>
          )}
        </div>

        <svg
          ref={svgRef}
          viewBox={`0 0 ${proj.vbW} ${proj.vbH}`}
          className="w-full h-full cursor-grab active:cursor-grabbing"
          style={{ touchAction: zoom > 1 ? "none" : "pan-y" }}
          onPointerDown={(e) => {
            if (e.button !== 0) return;
            if ((e.target as Element | null)?.closest?.('[role="button"]')) return;
            const rect = e.currentTarget.getBoundingClientRect();
            try {
              e.currentTarget.setPointerCapture(e.pointerId);
            } catch {
              // Pointer capture optional on synthetic events
            }
            dragRef.current = {
              active: true,
              sx: e.clientX,
              sy: e.clientY,
              px: pan.x,
              py: pan.y,
              scaleX: rect.width > 0 ? proj.vbW / rect.width : 1,
              scaleY: rect.height > 0 ? proj.vbH / rect.height : 1,
              lastX: e.clientX,
              lastY: e.clientY,
            };
          }}
          onPointerMove={(e) => {
            if (!dragRef.current.active) return;
            dragRef.current.lastX = e.clientX;
            dragRef.current.lastY = e.clientY;
            if (panRafRef.current !== null) return;
            panRafRef.current = window.requestAnimationFrame(() => {
              panRafRef.current = null;
              if (!dragRef.current.active) return;
              const d = dragRef.current;
              setPan({
                x: d.px + (d.lastX - d.sx) * d.scaleX,
                y: d.py + (d.lastY - d.sy) * d.scaleY,
              });
            });
          }}
          onPointerUp={(e) => {
            dragRef.current.active = false;
            try {
              if (e.currentTarget.hasPointerCapture(e.pointerId)) {
                e.currentTarget.releasePointerCapture(e.pointerId);
              }
            } catch {
              // ignore
            }
            if (panRafRef.current !== null) {
              window.cancelAnimationFrame(panRafRef.current);
              panRafRef.current = null;
            }
          }}
          onPointerCancel={() => {
            dragRef.current.active = false;
            if (panRafRef.current !== null) {
              window.cancelAnimationFrame(panRafRef.current);
              panRafRef.current = null;
            }
          }}
        >
          <defs>
            <marker id={markerId} markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">
              <path d="M0,0 L6,3 L0,6 Z" fill="#10B981" opacity="0.85" />
            </marker>
          </defs>
          <g
            transform={`translate(${pan.x}, ${pan.y}) translate(${proj.vbW / 2}, ${proj.vbH / 2}) scale(${zoom}) translate(${-proj.vbW / 2}, ${-proj.vbH / 2})`}
          >
            <TrackLayer points={proj.trackPts} zoom={zoom} showHeat={showSpeedHeat} />

            {/* Subtle Track-Progress Highlight Around Selected / Hovered Corner */}
            {focusHighlightPath && (
              <g fill="none" strokeLinecap="round" strokeLinejoin="round" pointerEvents="none">
                <polyline
                  points={focusHighlightPath}
                  stroke="#00D2BE"
                  strokeWidth={13 / Math.sqrt(zoom)}
                  strokeOpacity={0.18}
                />
                <polyline
                  points={focusHighlightPath}
                  stroke="#00D2BE"
                  strokeWidth={4.4 / Math.sqrt(zoom)}
                  strokeOpacity={0.85}
                />
              </g>
            )}

            {/* Cross-Corner Opportunity Network Edges */}
            {showNetwork &&
              opportunityEdges.slice(0, 8).map((e, i) => {
                const orig = cornerLookup.get(e.origin_corner);
                const conv = cornerLookup.get(e.conversion_corner);
                if (!orig || !conv || e.origin_corner === e.conversion_corner) return null;
                const mx = (orig.sx + conv.sx) / 2;
                const my = (orig.sy + conv.sy) / 2 - 22;
                return (
                  <path
                    key={`${e.origin_corner}-${e.conversion_corner}-${i}`}
                    d={`M ${orig.sx} ${orig.sy} Q ${mx} ${my} ${conv.sx} ${conv.sy}`}
                    fill="none"
                    stroke="#10B981"
                    strokeWidth={1.6 / Math.sqrt(zoom)}
                    strokeDasharray="4 3"
                    opacity={0.72}
                    markerEnd={`url(#${markerId})`}
                  />
                );
              })}

            {/* Clickable Corner Nodes */}
            {proj.cornersSvg.map((c) => {
              const isSel = selectedCorner === c.number;
              const isHover = hoveredCorner === c.number;
              const count = overtakeCountsByCorner ? overtakeCountsByCorner[c.number] : undefined;
              const heatColors = hasCornerHeat ? overtakeDensityColors(count, maxOvertakeCount) : null;
              const baseR = isSel ? 11.2 : isHover ? 10.2 : hasCornerHeat && (count ?? 0) > 0 ? 9.4 : 8.5;
              const r = baseR / Math.sqrt(zoom);
              const fill = isSel ? "#00D2BE" : heatColors ? heatColors.fill : "#0E1217";
              const stroke = isSel
                ? "#EDF2F7"
                : isHover
                  ? "#00D2BE"
                  : heatColors
                    ? heatColors.stroke
                    : "#38BDF8";
              const textFill = isSel ? "#080A0D" : heatColors ? heatColors.text : "#EDF2F7";
              const passLabel =
                count === null || count === undefined ? "" : ` (${count} ${count === 1 ? "pass" : "passes"})`;

              return (
                <g
                  key={`${c.number}${c.letter || ""}`}
                  role="button"
                  tabIndex={0}
                  aria-label={`Inspect Turn ${c.number}${c.letter || ""}${passLabel}`}
                  aria-pressed={isSel}
                  className="cursor-pointer focus:outline-none apex-corner-node-hover"
                  onClick={(ev) => {
                    ev.stopPropagation();
                    onSelectCorner?.(c.number);
                  }}
                  onKeyDown={(ev) => {
                    if (ev.key === "Enter" || ev.key === " ") {
                      ev.preventDefault();
                      ev.stopPropagation();
                      onSelectCorner?.(c.number);
                    }
                  }}
                >
                  {(isSel || isHover) && (
                    <circle
                      cx={c.sx}
                      cy={c.sy}
                      r={r}
                      fill="none"
                      stroke={isSel ? "#00D2BE" : "#38BDF8"}
                      strokeWidth={1.6 / Math.sqrt(zoom)}
                      className={isSel ? "apex-corner-pulse-ring" : undefined}
                      opacity={isSel ? 0.75 : 0.45}
                    />
                  )}
                  <circle
                    cx={c.sx}
                    cy={c.sy}
                    r={r}
                    fill={fill}
                    stroke={stroke}
                    strokeWidth={(isSel || isHover ? 1.8 : 1.4) / Math.sqrt(zoom)}
                  />
                  <text
                    x={c.sx}
                    y={c.sy + 3 / Math.sqrt(zoom)}
                    textAnchor="middle"
                    fontSize={8.5 / Math.sqrt(zoom)}
                    fontWeight={700}
                    fontFamily="JetBrains Mono Variable, JetBrains Mono, monospace"
                    fill={textFill}
                  >
                    {c.number}
                    {c.letter || ""}
                  </text>
                </g>
              );
            })}

            {/* Live / Replay Car Markers */}
            {cars.map((car) => {
              if (car.x == null || car.y == null || !Number.isFinite(car.x) || !Number.isFinite(car.y)) return null;
              const impPos = imperativeActiveRef.current
                ? imperativeCoordsRef.current.get(car.driver_code)
                : undefined;
              const tweenSt = tweenMs > 0 ? tweenStatesRef.current.get(car.driver_code) : undefined;
              const [projX, projY] = proj.toSvg(car.x, car.y);
              const renderX = impPos ? impPos.x : tweenSt ? tweenSt.curX : projX;
              const renderY = impPos ? impPos.y : tweenSt ? tweenSt.curY : projY;
              return (
                <CarMarker
                  key={car.driver_code}
                  car={car}
                  x={renderX}
                  y={renderY}
                  zoom={zoom}
                  highlighted={highlightSet.has(car.driver_code)}
                  motionMs={carMotionMs}
                  teleportThreshold={proj.teleportThreshold}
                  useImperative={useImperativeCars}
                  registerNode={registerCarNode}
                />
              );
            })}
          </g>
        </svg>
      </div>
    );
  }
);
