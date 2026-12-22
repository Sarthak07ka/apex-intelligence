import React, { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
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

interface CircuitMapCanvasProps {
  circuit: CircuitRecord | null;
  selectedCorner?: number | null;
  onSelectCorner?: (cornerNum: number) => void;
  cars?: MapCarMarker[];
  highlightDrivers?: string[];
  opportunityEdges?: OpportunityEdge[];
  showSpeedHeat?: boolean;
  showNetwork?: boolean;
  height?: number;
  carMotionMs?: number;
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

const TrackLayer = React.memo(function TrackLayer({ points, zoom, showHeat }: {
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
      <polyline points={polyline} stroke="#1E2631" strokeWidth={10 / scale} />
      {showHeat ? heatPaths.map(([color, path]) => (
        <path key={color} d={path} stroke={color} strokeWidth={3.2 / scale} />
      )) : <polyline points={polyline} stroke="#475569" strokeWidth={3.2 / scale} />}
    </g>
  );
});

const CarMarker = React.memo(function CarMarker({ car, x, y, zoom, highlighted, motionMs }: {
  car: MapCarMarker; x: number; y: number; zoom: number; highlighted: boolean; motionMs: number;
}) {
  const previous = useRef({ x, y });
  const distance = Math.hypot(x - previous.current.x, y - previous.current.y);
  useLayoutEffect(() => { previous.current = { x, y }; }, [x, y]);
  const scale = Math.sqrt(zoom);
  const color = highlighted ? "#00D2BE" : COMPOUND_COLORS[(car.compound || "UNKNOWN").toUpperCase()] || "#00D2BE";
  return (
    <g className={distance <= 18 && motionMs > 0 ? "apex-car-motion" : undefined}
      style={{ transform: `translate(${x}px, ${y}px)`, transitionDuration: `${motionMs}ms` }}>
      <circle r={(highlighted ? 8 : 5.5) / scale} fill={color} stroke="#080A0D"
        strokeWidth={1.5 / scale} strokeDasharray={car.provenance === "interpolated" ? "2 1.5" : undefined} />
      <text x={8 / scale} y={3 / scale} fontSize={8.5 / scale} fontWeight={highlighted ? 700 : 600}
        fontFamily="JetBrains Mono, monospace" fill={highlighted ? "#00D2BE" : "#EDF2F7"}>
        {car.driver_code}
      </text>
    </g>
  );
});

export const CircuitMapCanvas: React.FC<CircuitMapCanvasProps> = ({
  circuit,
  selectedCorner,
  onSelectCorner,
  cars = [],
  highlightDrivers = [],
  opportunityEdges = [],
  showSpeedHeat = true,
  showNetwork = true,
  height = 420,
  carMotionMs = 155,
}) => {
  const [zoom, setZoom] = useState(1);
  const [pan, setPan] = useState({ x: 0, y: 0 });
  const svgRef = useRef<SVGSVGElement | null>(null);
  const markerId = `apexArrow-${useId().replace(/:/g, "")}`;
  const dragRef = useRef<{ active: boolean; sx: number; sy: number; px: number; py: number }>({
    active: false,
    sx: 0,
    sy: 0,
    px: 0,
    py: 0,
  });

  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      setZoom((z) => Math.max(0.7, Math.min(4.5, z * (e.deltaY < 0 ? 1.12 : 0.89))));
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [circuit?.circuit_id, circuit?.geometry?.length]);

  const proj = useMemo(() => {
    if (!circuit || !circuit.geometry || circuit.geometry.length === 0) return null;
    const rot = circuit.rotation_deg || 0;
    const pts = circuit.geometry.map((g) => {
      const [rx, ry] = rotatePoint(g.x, g.y, rot);
      return { rx, ry: -ry, d: g.d, speed: g.speed };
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
    const scale = Math.min((vbW - pad * 2) / (maxX - minX || 1), (vbH - pad * 2) / (maxY - minY || 1));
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

    const cornersSvg = (circuit.corners || []).map((c) => {
      const [sx, sy] = toSvg(c.x, c.y);
      return { ...c, sx, sy };
    });

    return { vbW, vbH, trackPts, cornersSvg, toSvg, span };
  }, [circuit]);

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

  return (
    <div className="relative apex-well overflow-hidden select-none" style={{ height }}>
      {/* Provenance & Controls Overlay */}
      <div className="absolute top-2.5 left-3 z-10 flex items-center gap-2 pointer-events-none">
        <span className="px-2 py-0.5 rounded bg-[#080A0D]/85 border border-[#1E2631] text-[10px] font-mono-num text-[#94A3B8]">
          {circuit.circuit_name} · {circuit.length_m ? `${(circuit.length_m / 1000).toFixed(3)} km` : "Length N/A"} ·{" "}
          {circuit.overtaking_assistance_type}
        </span>
        {circuit.registration_uncertainty_m && (
          <span className="px-2 py-0.5 rounded bg-[#080A0D]/85 border border-[#1E2631] text-[10px] font-mono-num text-[#64748B]">
            ±{circuit.registration_uncertainty_m}m reg
          </span>
        )}
      </div>

      <div className="absolute top-2.5 right-3 z-10 flex items-center gap-1">
        <button
          onClick={() => setZoom((z) => Math.min(4, z * 1.25))}
          aria-label="Zoom in circuit map"
          className="p-1.5 rounded bg-[#0E1217]/90 border border-[#1E2631] text-[#94A3B8] hover:text-[#EDF2F7]"
        >
          <ZoomIn className="w-3.5 h-3.5" />
        </button>
        <button
          onClick={() => setZoom((z) => Math.max(0.75, z * 0.8))}
          aria-label="Zoom out circuit map"
          className="p-1.5 rounded bg-[#0E1217]/90 border border-[#1E2631] text-[#94A3B8] hover:text-[#EDF2F7]"
        >
          <ZoomOut className="w-3.5 h-3.5" />
        </button>
        <button
          onClick={() => {
            setZoom(1);
            setPan({ x: 0, y: 0 });
          }}
          aria-label="Reset circuit map view"
          className="p-1.5 rounded bg-[#0E1217]/90 border border-[#1E2631] text-[#94A3B8] hover:text-[#EDF2F7]"
        >
          <RotateCcw className="w-3.5 h-3.5" />
        </button>
      </div>

      {showSpeedHeat && (
        <div className="absolute bottom-2.5 left-3 z-10 flex items-center gap-2 px-2 py-1 rounded bg-[#080A0D]/85 border border-[#1E2631] text-[10px] font-mono-num text-[#94A3B8]">
          <span className="flex items-center gap-1">
            <span className="w-2 h-1.5 bg-[#EF4444] inline-block" /> &lt;110
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-1.5 bg-[#F59E0B] inline-block" /> 110–185
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-1.5 bg-[#00D2BE] inline-block" /> 185–255
          </span>
          <span className="flex items-center gap-1">
            <span className="w-2 h-1.5 bg-[#38BDF8] inline-block" /> 255+ km/h
          </span>
        </div>
      )}

      <svg
        ref={svgRef}
        viewBox={`0 0 ${proj.vbW} ${proj.vbH}`}
        className="w-full h-full cursor-grab active:cursor-grabbing"
        onMouseDown={(e) => {
          dragRef.current = { active: true, sx: e.clientX, sy: e.clientY, px: pan.x, py: pan.y };
        }}
        onMouseMove={(e) => {
          if (!dragRef.current.active) return;
          setPan({
            x: dragRef.current.px + (e.clientX - dragRef.current.sx),
            y: dragRef.current.py + (e.clientY - dragRef.current.sy),
          });
        }}
        onMouseUp={() => {
          dragRef.current.active = false;
        }}
        onMouseLeave={() => {
          dragRef.current.active = false;
        }}
      >
        <defs>
          <marker id={markerId} markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto">
            <path d="M0,0 L6,3 L0,6 Z" fill="#10B981" opacity="0.85" />
          </marker>
        </defs>
        <g transform={`translate(${pan.x}, ${pan.y}) translate(${proj.vbW / 2}, ${proj.vbH / 2}) scale(${zoom}) translate(${-proj.vbW / 2}, ${-proj.vbH / 2})`}>
          <TrackLayer points={proj.trackPts} zoom={zoom} showHeat={showSpeedHeat} />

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
                  opacity={0.75}
                  markerEnd={`url(#${markerId})`}
                />
              );
            })}

          {/* Clickable Corner Nodes */}
          {proj.cornersSvg.map((c) => {
            const isSel = selectedCorner === c.number;
            const r = (isSel ? 11 : 8.5) / Math.sqrt(zoom);
            return (
              <g
                key={`${c.number}${c.letter || ""}`}
                className="cursor-pointer"
                onClick={(ev) => {
                  ev.stopPropagation();
                  onSelectCorner?.(c.number);
                }}
              >
                <circle
                  cx={c.sx}
                  cy={c.sy}
                  r={r}
                  fill={isSel ? "#00D2BE" : "#0E1217"}
                  stroke={isSel ? "#EDF2F7" : "#38BDF8"}
                  strokeWidth={1.5 / Math.sqrt(zoom)}
                />
                <text
                  x={c.sx}
                  y={c.sy + 3 / Math.sqrt(zoom)}
                  textAnchor="middle"
                  fontSize={8.5 / Math.sqrt(zoom)}
                  fontWeight={700}
                  fontFamily="JetBrains Mono, monospace"
                  fill={isSel ? "#080A0D" : "#EDF2F7"}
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
            const [x, y] = proj.toSvg(car.x, car.y);
            return (
              <CarMarker key={car.driver_code} car={car} x={x} y={y} zoom={zoom}
                highlighted={highlightDrivers.includes(car.driver_code)} motionMs={carMotionMs} />
            );
          })}
        </g>
      </svg>
    </div>
  );
};
