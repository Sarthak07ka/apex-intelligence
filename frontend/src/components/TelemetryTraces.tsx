import React, { useState } from "react";
import type { CornerMeta } from "../types/apex";

export interface TelemetryTraceSeries {
  lap_number: number;
  distance_m: number[];
  speed_kmh: number[];
  throttle_pct: number[];
  brake: number[];
  gear: number[];
  delta_to_ref_s: number[];
}

const DRIVER_COLORS = ["#00D2BE", "#F59E0B", "#38BDF8", "#10B981"];

export const TelemetryTraces: React.FC<{
  series: Record<string, TelemetryTraceSeries>;
  corners?: CornerMeta[];
  onSelectCorner?: (c: number) => void;
}> = ({ series, corners = [], onSelectCorner }) => {
  const drivers = Object.keys(series);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (drivers.length === 0) {
    return (
      <div className="apex-well p-6 text-center text-xs text-[#94A3B8]">
        No telemetry series available for this selection.
      </div>
    );
  }

  const refSeries = series[drivers[0]];
  const n = refSeries.distance_m.length;
  const maxD = refSeries.distance_m[n - 1] || 5000;
  const W = 820;

  const renderChannel = (
    title: string,
    h: number,
    yMin: number,
    yMax: number,
    accessor: (s: TelemetryTraceSeries) => number[],
    unit: string,
    zeroLine = false
  ) => {
    const padL = 44;
    const padR = 14;
    const padT = 10;
    const padB = 14;
    const pw = W - padL - padR;
    const ph = h - padT - padB;

    const xOf = (d: number) => padL + (d / maxD) * pw;
    const yOf = (v: number) => padT + ph - ((Math.max(yMin, Math.min(yMax, v)) - yMin) / (yMax - yMin || 1)) * ph;

    return (
      <div className="border-b border-[#1E2631] last:border-b-0 py-1.5">
        <div className="flex items-center justify-between px-3 mb-0.5">
          <span className="apex-label">{title}</span>
          {hoverIdx !== null && (
            <div className="flex items-center gap-3 font-mono-num text-[11px]">
              {drivers.map((drv, di) => {
                const arr = accessor(series[drv]);
                const val = arr[Math.min(hoverIdx, arr.length - 1)];
                return (
                  <span key={drv} style={{ color: DRIVER_COLORS[di % DRIVER_COLORS.length] }}>
                    {drv}: {val !== undefined ? val.toFixed(unit === "s" ? 3 : 1) : "--"}
                    {unit}
                  </span>
                );
              })}
            </div>
          )}
        </div>
        <svg
          viewBox={`0 0 ${W} ${h}`}
          className="w-full h-auto block cursor-crosshair"
          onMouseMove={(e) => {
            const rect = e.currentTarget.getBoundingClientRect();
            const relX = ((e.clientX - rect.left) / rect.width) * W - padL;
            const idx = Math.max(0, Math.min(n - 1, Math.round((relX / pw) * (n - 1))));
            setHoverIdx(idx);
          }}
          onMouseLeave={() => setHoverIdx(null)}
        >
          {/* Grid lines */}
          {[yMin, (yMin + yMax) / 2, yMax].map((gv, gi) => (
            <g key={gi}>
              <line x1={padL} x2={W - padR} y1={yOf(gv)} y2={yOf(gv)} stroke="#1E2631" strokeWidth="0.8" />
              <text x={padL - 5} y={yOf(gv) + 3} textAnchor="end" fontSize="9" fill="#64748B" fontFamily="JetBrains Mono">
                {gv.toFixed(unit === "s" ? 1 : 0)}
              </text>
            </g>
          ))}

          {zeroLine && (
            <line x1={padL} x2={W - padR} y1={yOf(0)} y2={yOf(0)} stroke="#475569" strokeDasharray="3 3" strokeWidth="1" />
          )}

          {/* Corner vertical markers */}
          {corners.map((c) => {
            if (c.distance_m > maxD) return null;
            const cx = xOf(c.distance_m);
            return (
              <g key={c.number} onClick={() => onSelectCorner?.(c.number)} className="cursor-pointer">
                <line x1={cx} x2={cx} y1={padT} y2={h - padB} stroke="#1E2631" strokeDasharray="2 3" />
                {title.startsWith("SPEED") && (
                  <text x={cx} y={padT + 8} textAnchor="middle" fontSize="8" fill="#64748B" fontFamily="JetBrains Mono">
                    T{c.number}
                  </text>
                )}
              </g>
            );
          })}

          {/* Driver traces */}
          {drivers.map((drv, di) => {
            const s = series[drv];
            const vals = accessor(s);
            const pts = s.distance_m.map((d, i) => `${xOf(d).toFixed(1)},${yOf(vals[i] ?? 0).toFixed(1)}`).join(" ");
            return (
              <polyline
                key={drv}
                fill="none"
                stroke={DRIVER_COLORS[di % DRIVER_COLORS.length]}
                strokeWidth={di === 0 ? 1.8 : 1.5}
                points={pts}
              />
            );
          })}

          {/* Synchronized Crosshair */}
          {hoverIdx !== null && (
            <line
              x1={xOf(refSeries.distance_m[hoverIdx])}
              x2={xOf(refSeries.distance_m[hoverIdx])}
              y1={padT}
              y2={h - padB}
              stroke="#94A3B8"
              strokeWidth="1"
            />
          )}
        </svg>
      </div>
    );
  };

  return (
    <div className="apex-well overflow-hidden">
      <div className="flex items-center justify-between px-3 py-2 border-b border-[#1E2631] bg-[#0E1217]">
        <div className="flex items-center gap-3">
          {drivers.map((drv, di) => (
            <span key={drv} className="inline-flex items-center gap-1.5 text-xs font-mono-num font-semibold">
              <span className="w-2.5 h-0.5 inline-block" style={{ backgroundColor: DRIVER_COLORS[di % DRIVER_COLORS.length] }} />
              {drv} (L{series[drv].lap_number})
            </span>
          ))}
        </div>
        <span className="text-[11px] font-mono-num text-[#94A3B8]">
          {hoverIdx !== null ? `Dist: ${refSeries.distance_m[hoverIdx]?.toFixed(0)} m` : "Hover traces to inspect"}
        </span>
      </div>
      {renderChannel("SPEED (km/h)", 130, 50, 345, (s) => s.speed_kmh, " km/h")}
      {renderChannel("DELTA TO REF (s)", 95, -1.5, 1.5, (s) => s.delta_to_ref_s, "s", true)}
      {renderChannel("THROTTLE (%)", 85, 0, 105, (s) => s.throttle_pct, "%")}
      {renderChannel("GEAR / BRAKE", 75, 0, 8, (s) => s.gear, "")}
    </div>
  );
};
