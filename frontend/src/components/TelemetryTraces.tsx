import React, { useMemo, useState } from "react";
import type { CornerMeta } from "../types/apex";
import { getTeamColor } from "../utils/teamColors";
import { InfoTooltip } from "./InfoTooltip";

export interface TelemetryTraceSeries {
  lap_number: number;
  distance_m: number[];
  speed_kmh: Array<number | null>;
  throttle_pct: Array<number | null>;
  brake: Array<number | null>;
  gear: Array<number | null>;
  delta_to_ref_s: Array<number | null>;
}

const CHANNEL_TIPS: Record<string, { title: string; tip: string }> = {
  "SPEED (km/h)": {
    title: "Speed Trace",
    tip: "GPS/ECU speed aligned by lap distance. Steeper drops indicate later or harder braking zones; higher apex troughs indicate stronger mid-corner speed.",
  },
  "DELTA TO REF (s)": {
    title: "Delta to Reference",
    tip: "Cumulative lap-time gap vs the first driver (dashed 0.0 line). A downward slope means gaining time; upward means losing time.",
  },
  "THROTTLE (%)": {
    title: "Throttle Application",
    tip: "Percentage pedal input (0–100%). Early ramps out of hairpins and chicanes highlight traction advantage.",
  },
  GEAR: {
    title: "Gear Selection",
    tip: "Active gearbox ratio (1–8). Short-shifting or holding a lower gear reveals traction, exit balance, and engine-braking differences.",
  },
  "BRAKE (ON/OFF)": {
    title: "Brake Trace",
    tip: "Binary ECU brake-pressure switch (1 = braking, 0 = released). Compare initial stomp markers to judge braking-point confidence.",
  },
};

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

function getDriverTraceColor(driverCode: string, index: number): string {
  const team = getTeamColor(undefined, driverCode);
  if (team && team !== "#A1A1AA") return team;
  const fallback = ["#E10600", "#2D9CDB", "#F5C518", "#00D67D"];
  return fallback[index % fallback.length];
}

export const TelemetryTraces: React.FC<{
  series: Record<string, TelemetryTraceSeries>;
  corners?: CornerMeta[];
  onSelectCorner?: (c: number) => void;
}> = ({ series, corners = [], onSelectCorner }) => {
  const drivers = Object.keys(series);
  const [hoverIdx, setHoverIdx] = useState<number | null>(null);

  // Key forces crisp .apex-trace-draw replay whenever drivers, laps, or sample payloads change.
  const traceKey = useMemo(() => {
    return drivers
      .map((d) => {
        const s = series[d];
        const len = s?.distance_m?.length ?? 0;
        const sample = len > 0 ? s?.speed_kmh?.[Math.floor(len / 2)] ?? 0 : 0;
        return `${d}:${s?.lap_number ?? 0}:${len}:${Math.round(Number(sample) || 0)}`;
      })
      .join("|");
  }, [series, drivers.join(",")]);

  if (drivers.length === 0 || !series[drivers[0]]?.distance_m?.length) {
    return (
      <div className="apex-well p-6 text-center text-xs text-[#A1A1AA]">
        No telemetry series available for this selection.
      </div>
    );
  }

  const refSeries = series[drivers[0]];
  const n = refSeries.distance_m.length;
  const lastD = refSeries.distance_m[n - 1];
  const maxD = Number.isFinite(lastD) && lastD > 0 ? lastD : 5000;
  const W = 820;

  // Assign distinct colors when teammates share the same team livery.
  const driverColors = drivers.map((drv, di) => {
    const base = getDriverTraceColor(drv, di);
    if (di > 0 && base === getDriverTraceColor(drivers[0], 0)) {
      return "#FAFAFA";
    }
    return base;
  });

  const renderChannel = (
    title: string,
    h: number,
    yMin: number,
    yMax: number,
    accessor: (s: TelemetryTraceSeries) => Array<number | null>,
    unit: string,
    zeroLine = false
  ) => {
    const padL = 46;
    const padR = 14;
    const padT = title.startsWith("SPEED") ? 18 : 10;
    const padB = 14;
    const pw = W - padL - padR;
    const ph = h - padT - padB;

    const xOf = (d: number) => padL + (d / maxD) * pw;
    const yOf = (v: number) => padT + ph - ((Math.max(yMin, Math.min(yMax, v)) - yMin) / (yMax - yMin || 1)) * ph;

    // Anti-overlap layout for corner markers (stagger row 0/1 or skip when < 22px apart)
    const sortedCorners = corners
      .filter((c) => c.distance_m != null && Number.isFinite(c.distance_m) && c.distance_m <= maxD)
      .slice()
      .sort((a, b) => Number(a.distance_m) - Number(b.distance_m));

    let lastRow0X = -Infinity;
    let lastRow1X = -Infinity;
    const cornerLayout = sortedCorners.map((c) => {
      const cx = xOf(Number(c.distance_m));
      let labelRow: 0 | 1 | null = null;
      if (title.startsWith("SPEED")) {
        if (cx - lastRow0X >= 22) {
          labelRow = 0;
          lastRow0X = cx;
        } else if (cx - lastRow1X >= 22) {
          labelRow = 1;
          lastRow1X = cx;
        }
      }
      return { corner: c, cx, labelRow };
    });

    const tipMeta = CHANNEL_TIPS[title];

    return (
      <div className="border-b border-[#26262E] last:border-b-0 py-1.5">
        <div className="flex items-center justify-between px-3 mb-0.5">
          <span className="inline-flex items-center gap-1.5">
            <span className="apex-label text-[#A1A1AA]">{title}</span>
            {tipMeta && <InfoTooltip title={tipMeta.title} content={tipMeta.tip} side="top" />}
          </span>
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
                  <span key={drv} className="inline-flex items-center gap-1" style={{ color: driverColors[di] }}>
                    <span className="w-1.5 h-1.5 rounded-full" style={{ backgroundColor: driverColors[di] }} />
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
              <line x1={padL} x2={W - padR} y1={yOf(gv)} y2={yOf(gv)} stroke="#26262E" strokeWidth="0.8" />
              <text x={padL - 6} y={yOf(gv) + 3} textAnchor="end" fontSize="9" fill="#71717A" fontFamily="JetBrains Mono Variable, JetBrains Mono, monospace">
                {gv.toFixed(unit === "s" ? 1 : 0)}
              </text>
            </g>
          ))}

          {zeroLine && (
            <line x1={padL} x2={W - padR} y1={yOf(0)} y2={yOf(0)} stroke="#71717A" strokeDasharray="3 3" strokeWidth="1" />
          )}

          {/* Corner vertical markers with anti-overlap stagger */}
          {cornerLayout.map(({ corner: c, cx, labelRow }) => {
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
                <line x1={cx} x2={cx} y1={padT} y2={h - padB} stroke="#26262E" strokeDasharray="2 3" />
                {labelRow !== null && (
                  <text
                    x={cx}
                    y={labelRow === 0 ? 8 : 16}
                    textAnchor="middle"
                    fontSize="8"
                    fontWeight={600}
                    fill={labelRow === 0 ? "#A1A1AA" : "#71717A"}
                    fontFamily="JetBrains Mono Variable, JetBrains Mono, monospace"
                  >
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
                key={`${drv}-${traceKey}-${title}`}
                d={dPath}
                pathLength={1}
                strokeDasharray={1}
                className="apex-trace-draw"
                fill="none"
                stroke={driverColors[di]}
                strokeWidth={di === 0 ? 2 : 1.6}
                strokeLinecap="round"
                strokeLinejoin="round"
                style={di > 0 && driverColors[di] === "#FAFAFA" ? { opacity: 0.9 } : undefined}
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
              stroke="#E10600"
              strokeWidth="1"
              strokeOpacity="0.85"
            />
          )}
        </svg>
      </div>
    );
  };

  return (
    <div className="bg-[#0F0F12] border border-[#26262E] rounded-md overflow-hidden">
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 border-b border-[#26262E] bg-[#09090B]">
        <div className="flex items-center gap-3.5">
          {drivers.map((drv, di) => (
            <span
              key={drv}
              className="inline-flex items-center gap-2 text-xs font-mono-num font-semibold text-[#FAFAFA]"
            >
              <span
                className="w-3 h-1 rounded-full inline-block"
                style={{ backgroundColor: driverColors[di] }}
              />
              <span>{drv}</span>
              <span className="text-[10px] font-normal text-[#71717A]">
                L{series[drv].lap_number}
              </span>
            </span>
          ))}
        </div>
        <span className="text-[11px] font-mono-num text-[#A1A1AA]">
          {hoverIdx !== null && refSeries.distance_m[hoverIdx] != null && Number.isFinite(refSeries.distance_m[hoverIdx])
            ? `Dist: ${refSeries.distance_m[hoverIdx].toFixed(0)} m`
            : "Hover traces to inspect · Click turn label to jump"}
        </span>
      </div>
      {renderChannel("SPEED (km/h)", 142, 50, 345, (s) => s.speed_kmh, " km/h")}
      {renderChannel("DELTA TO REF (s)", 96, -1.5, 1.5, (s) => s.delta_to_ref_s, "s", true)}
      {renderChannel("THROTTLE (%)", 86, 0, 105, (s) => s.throttle_pct, "%")}
      {renderChannel("GEAR", 76, 0, 8, (s) => s.gear, "")}
      {renderChannel("BRAKE (ON/OFF)", 58, 0, 1, (s) => s.brake, "")}
    </div>
  );
};
