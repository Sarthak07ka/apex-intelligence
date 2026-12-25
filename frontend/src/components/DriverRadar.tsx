import React from "react";
import type { DriverProfile } from "../types/apex";
import { getTeamColor } from "../utils/teamColors";

const AXES: Array<{ key: keyof DriverProfile; label: string; transform?: (v: any) => number }> = [
  { key: "race_pace_z", label: "Race Pace", transform: (v) => (v != null && Number.isFinite(Number(v)) ? Math.max(0.05, Math.min(0.98, 0.5 + Number(v) * 0.25)) : 0.5) },
  { key: "qualifying_pace_z", label: "Quali Pace", transform: (v) => (v != null && Number.isFinite(Number(v)) ? Math.max(0.05, Math.min(0.98, 0.5 + Number(v) * 0.25)) : 0.5) },
  { key: "consistency_score", label: "Consistency" },
  { key: "braking_score", label: "Braking" },
  { key: "high_speed_corner_score", label: "High-Spd" },
  { key: "traction_exit_score", label: "Traction/Exit" },
  { key: "tyre_management_score", label: "Tyre Mgmt" },
  { key: "defensive_retention_rate", label: "Defence", transform: (v) => (v != null && Number.isFinite(Number(v)) ? Number(v) : 0.5) },
];

const FALLBACK_COLORS = ["#E10600", "#F5C518", "#2D9CDB"];

export const DriverRadar: React.FC<{ drivers: DriverProfile[] }> = ({ drivers }) => {
  const size = 280;
  const cx = size / 2;
  const cy = size / 2;
  const R = 95;
  const n = AXES.length;

  const pt = (idx: number, val: number): [number, number] => {
    const ang = (Math.PI * 2 * idx) / n - Math.PI / 2;
    return [cx + Math.cos(ang) * R * val, cy + Math.sin(ang) * R * val];
  };

  return (
    <div className="flex flex-col items-center">
      <svg viewBox={`0 0 ${size} ${size}`} className="w-full max-w-[290px]">
        {[0.25, 0.5, 0.75, 1.0].map((r) => (
          <polygon
            key={r}
            fill="none"
            stroke="#26262E"
            strokeWidth="1"
            points={AXES.map((_, i) => pt(i, r).join(",")).join(" ")}
          />
        ))}
        {AXES.map((ax, i) => {
          const [ex, ey] = pt(i, 1.0);
          const [lx, ly] = pt(i, 1.19);
          return (
            <g key={ax.label}>
              <line x1={cx} y1={cy} x2={ex} y2={ey} stroke="#26262E" strokeWidth="1" />
              <text
                x={lx}
                y={ly + 3}
                textAnchor="middle"
                fontSize="9"
                fontFamily="JetBrains Mono, monospace"
                fill="#A1A1AA"
              >
                {ax.label}
              </text>
            </g>
          );
        })}

        {drivers.slice(0, 3).map((drv, di) => {
          const col = getTeamColor(drv.constructor_id, drv.driver_code) || FALLBACK_COLORS[di % FALLBACK_COLORS.length];
          const polyPts = AXES.map((ax, i) => {
            const raw = drv[ax.key];
            const rawVal = ax.transform ? ax.transform(raw) : Number(raw ?? 0.5);
            const val = Number.isFinite(rawVal) ? rawVal : 0.5;
            return pt(i, Math.max(0.05, Math.min(1, val))).join(",");
          }).join(" ");
          return (
            <g key={`${drv.season}-${drv.driver_code}`}>
              <polygon points={polyPts} fill={col} fillOpacity={0.16} stroke={col} strokeWidth={1.9} />
            </g>
          );
        })}
      </svg>
      <div className="flex flex-wrap justify-center gap-3 mt-1 text-[11px] font-mono-num">
        {drivers.slice(0, 3).map((d, di) => {
          const col = getTeamColor(d.constructor_id, d.driver_code) || FALLBACK_COLORS[di % FALLBACK_COLORS.length];
          return (
            <span key={`${d.season}-${d.driver_code}`} className="inline-flex items-center gap-1.5">
              <span className="w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: col }} />
              <span className="text-[#FAFAFA] font-semibold">{d.driver_code}</span>
              <span className="text-[#71717A]">
                ±{d.uncertainty_radius != null && Number.isFinite(Number(d.uncertainty_radius)) ? Number(d.uncertainty_radius).toFixed(2) : "--"}
              </span>
            </span>
          );
        })}
      </div>
    </div>
  );
};
