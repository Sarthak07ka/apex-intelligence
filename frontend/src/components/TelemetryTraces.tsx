import React, { useState } from "react";
import type { CornerMeta } from "../types/apex";

export interface TelemetryTraceSeries {
  lap_number: number;
  distance_m: number[];
  speed_kmh: Array<number | null>;
  throttle_pct: Array<number | null>;
  brake: Array<number | null>;
  gear: Array<number | null>;
  delta_to_ref_s: Array<number | null>;
}

const DRIVER_COLORS = ["#00D2BE", "#F59E0B", "#38BDF8", "#10B981"];

export function buildSegmentedPath(
  distances: number[] | null | undefined,
  values: Array<number | null> | null | undefined,
  xOf: (d: number) => number,
  yOf: (v: number) => number
): string {
  if (!Array.isArray(distances) || !Array.isArray(values)) return "";
  const parts: string[] = [];
  let inSeg = false;
  for (let i = 0; i < Math.min(distances.length, values.length); i++) {
    const v = values[i];
    const d = distances[i];
    if (v === null || v === undefined || !Number.isFinite(v) || d === null || d === undefined || !Number.isFinite(d)) {
      inSeg = false;
      continue;
    }
    const x = xOf(d);
    const y = yOf(v);
    if (!Number.isFinite(x) || !Number.isFinite(y)) {
      inSeg = false;
      continue;
    }
    const cmd = inSeg ? "L" : "M";
    parts.push(`${cmd}${x.toFixed(1)},${y.toFixed(1)}`);
    inSeg = true;
  }
  return parts.join(" ");
}

export const TelemetryTraces: React.FC<{
  series: Record<string, TelemetryTraceSeries>;
  corners?: CornerMeta[];
  onSelectCorner?: (c: number) => void;
}> = ({ series, corners = [], onSelectCorner }) => {
  const drivers = Object.keys(series);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  if (drivers.length === 0 || !series[drivers[0]]?.distance_m?.length) {
    return (
      <div className="apex-well p-6 text-center text-xs text-[#94A3B8]">
        No telemetry series available for this selection.
      </div>
    );
  }

  const refSeries = series[drivers[0]];
  const n = refSeries.distance_m.length;
  const lastD = refSeries.distance_m[n - 1];
  const maxD = Number.isFinite(lastD) && lastD > 0 ? lastD : 5000;
  const W = 820;

  const renderChannel = (
    title: string,
    h: number,
    yMin: number,
    yMax: number,
    accessor: (s: TelemetryTraceSeries) => Array<number | null>,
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
                const drvSeries = series[drv];
                const arr = drvSeries ? accessor(drvSeries) : null;
                const val =
                  Array.isArray(arr) && arr.length > 0
                    ? arr[Math.min(hoverIdx, arr.length - 1)]
                    : null;
                const formatted =
                  val !== null && val !== undefined && Number.isFinite(val)
                    ? `${val.toFixed(unit === "s" ? 3 : unit === "" ? 0 : 1)}${unit}`
                    : "--";
                return (
                  <span key={drv} style={{ color: DRIVER_COLORS[di % DRIVER_COLORS.length] }}>
                    {drv}: {formatted}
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
            if (rect.width <= 0) return;
            const relX = ((e.clientX - rect.left) / rect.width) * W - padL;
            const idx = Math.max(0, Math.min(n - 1, Math.round((relX / pw) * Math.max(1, n - 1))));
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
            if (c.distance_m == null || !Number.isFinite(c.distance_m) || c.distance_m > maxD) return null;
            const cx = xOf(c.distance_m);
            const interactive = Boolean(onSelectCorner) && title.startsWith("SPEED");
            return (
              <g
                key={`${c.number}${c.letter || ""}`}
                role={interactive ? "button" : undefined}
                tabIndex={interactive ? 0 : undefined}
                aria-label={interactive ? `Select Turn ${c.number}${c.letter || ""}` : undefined}
                onClick={() => onSelectCorner?.(c.number)}
                onKeyDown={
                  interactive
                    ? (e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          onSelectCorner?.(c.number);
                        }
                      }
                    : undefined
                }
                className={onSelectCorner ? "cursor-pointer focus:outline-none" : undefined}
              >
                <line x1={cx} x2={cx} y1={padT} y2={h - padB} stroke="#1E2631" strokeDasharray="2 3" />
                {title.startsWith("SPEED") && (
                  <text x={cx} y={padT + 8} textAnchor="middle" fontSize="8" fill="#64748B" fontFamily="JetBrains Mono">
                    T{c.number}
                  </text>
                )}
              </g>
            );
          })}

          {/* Driver traces (broken across null samples to avoid false zero spikes) */}
          {drivers.map((drv, di) => {
            const s = series[drv];
            if (!s) return null;
            const dPath = buildSegmentedPath(s.distance_m, accessor(s), xOf, yOf);
            if (!dPath) return null;
            return (
              <path
                key={drv}
                d={dPath}
                fill="none"
                stroke={DRIVER_COLORS[di % DRIVER_COLORS.length]}
                strokeWidth={di === 0 ? 1.8 : 1.5}
              />
            );
          })}

          {/* Synchronized Crosshair */}
          {hoverIdx !== null && Number.isFinite(refSeries.distance_m[hoverIdx]) && (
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
          {hoverIdx !== null && refSeries.distance_m[hoverIdx] != null && Number.isFinite(refSeries.distance_m[hoverIdx])
            ? `Dist: ${refSeries.distance_m[hoverIdx].toFixed(0)} m`
            : "Hover traces to inspect"}
        </span>
      </div>
      {renderChannel("SPEED (km/h)", 130, 50, 345, (s) => s.speed_kmh, " km/h")}
      {renderChannel("DELTA TO REF (s)", 95, -1.5, 1.5, (s) => s.delta_to_ref_s, "s", true)}
      {renderChannel("THROTTLE (%)", 85, 0, 105, (s) => s.throttle_pct, "%")}
      {renderChannel("GEAR", 75, 0, 8, (s) => s.gear, "")}
      {renderChannel("BRAKE (ON/OFF)", 58, 0, 1, (s) => s.brake, "")}
    </div>
  );
};
