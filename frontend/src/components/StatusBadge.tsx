import React from "react";

const BADGE_STYLES: Record<string, string> = {
  OBSERVED: "bg-[#10B981]/15 text-[#10B981] border-[#10B981]/40",
  FULLY_SUPPORTED: "bg-[#10B981]/15 text-[#10B981] border-[#10B981]/40",
  OPERATIONAL: "bg-[#00D2BE]/15 text-[#00D2BE] border-[#00D2BE]/40",
  VALIDATED: "bg-[#10B981]/15 text-[#10B981] border-[#10B981]/40",
  INTERPOLATED: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
  PARTIALLY_SUPPORTED: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
  PREDICTED: "bg-[#0EA5E9]/15 text-[#38BDF8] border-[#38BDF8]/40",
  SIMULATED: "bg-[#A855F7]/15 text-[#C084FC] border-[#C084FC]/40",
  RESEARCH_ONLY: "bg-[#F59E0B]/15 text-[#F59E0B] border-[#F59E0B]/40",
  INCONCLUSIVE_OR_NEGATIVE: "bg-[#64748B]/20 text-[#CBD5E1] border-[#475569]",
  BASELINE: "bg-[#64748B]/20 text-[#94A3B8] border-[#334155]",
  UNAVAILABLE: "bg-[#EF4444]/15 text-[#F87171] border-[#EF4444]/40",
  METADATA_ONLY: "bg-[#64748B]/15 text-[#94A3B8] border-[#334155]",
};

export const COMPOUND_COLORS: Record<string, string> = {
  SOFT: "#E8002D",
  MEDIUM: "#FACC15",
  HARD: "#E2E8F0",
  INTERMEDIATE: "#22C55E",
  WET: "#0EA5E9",
  UNKNOWN: "#64748B",
};

export const StatusBadge: React.FC<{ status?: string | null; label?: string }> = ({ status, label }) => {
  const safe = status || "UNKNOWN";
  const key = safe.toUpperCase();
  const cls = BADGE_STYLES[key] || "bg-[#1E2631] text-[#94A3B8] border-[#2C3746]";
  return (
    <span
      className={`inline-flex items-center px-1.5 py-0.5 text-[10px] font-mono-num font-semibold tracking-wider uppercase border rounded ${cls}`}
    >
      {label || safe.replace(/_/g, " ")}
    </span>
  );
};

export const TyrePill: React.FC<{ compound?: string | null; age?: number | null }> = ({ compound, age }) => {
  const c = (compound || "UNKNOWN").toUpperCase();
  const col = COMPOUND_COLORS[c] || COMPOUND_COLORS.UNKNOWN;
  return (
    <span className="inline-flex items-center gap-1.5 px-1.5 py-0.5 rounded bg-[#141920] border border-[#1E2631] font-mono-num text-[11px]">
      <span className="w-2 h-2 rounded-full shrink-0" style={{ backgroundColor: col }} />
      <span className="text-[#EDF2F7] font-medium">{c.slice(0, 1)}</span>
      {age !== null && age !== undefined && <span className="text-[#94A3B8]">{age}L</span>}
    </span>
  );
};
