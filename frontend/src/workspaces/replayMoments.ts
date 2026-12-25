export type ReplayMomentKind = "overtake" | "pit" | "flag" | "safety_car" | string;

export interface ReplayRaceControlContext {
  event_time_s: number | null;
  lap_number: number | null;
  category?: string | null;
  flag?: string | null;
  scope?: string | null;
  sector?: number | null;
  driver_number?: number | null;
  message: string;
  delta_s?: number;
  relation?: "before" | "after" | "same_time" | string;
}

export interface ReplayMomentContext {
  window_s?: number;
  observed_count?: number;
  omitted_count?: number;
  race_control?: ReplayRaceControlContext[];
}

export interface ReplayMomentMotive {
  label?: string;
  status?: string;
  inferred?: boolean;
  note?: string;
}

export interface ReplayMoment {
  id: string;
  kind: ReplayMomentKind;
  event_time_s: number | null;
  lap_number: number | null;
  driver_code?: string | null;
  title: string;
  summary: string;
  facts: Record<string, any>;
  motive?: ReplayMomentMotive | null;
  context?: ReplayMomentContext | null;
  seekable: boolean;
  seek_time_s: number | null;
  seek_note?: string | null;
  provenance?: string;
}

export type MomentFilter = "all" | "overtake" | "pit" | "flag";

export function filterMoments(moments: ReplayMoment[], filter: MomentFilter): ReplayMoment[] {
  if (filter === "all") return moments;
  if (filter === "flag") return moments.filter((m) => m.kind === "flag" || m.kind === "safety_car");
  return moments.filter((m) => m.kind === filter);
}

/** Formats race-elapsed seconds as m:ss.s (negative / missing values are explicit). */
export function formatReplayTime(seconds: number | null | undefined): string {
  if (seconds === null || seconds === undefined || !Number.isFinite(Number(seconds))) return "--:--";
  const value = Number(seconds);
  const sign = value < 0 ? "-" : "";
  const deciseconds = Math.round(Math.abs(value) * 10);
  const minutes = Math.floor(deciseconds / 600);
  const secs = (deciseconds % 600) / 10;
  return `${sign}${minutes}:${secs.toFixed(1).padStart(4, "0")}`;
}

export function formatEventTime(seconds: number | null | undefined): string {
  return seconds === null || seconds === undefined ? "time not recorded" : `t=${formatReplayTime(seconds)}`;
}

export function formatDelta(delta: number | null | undefined): string {
  if (delta === null || delta === undefined || !Number.isFinite(Number(delta))) return "";
  const value = Number(delta);
  const abs = Math.abs(value);
  const label = `${abs < 10 ? abs.toFixed(1) : abs.toFixed(0)}s`;
  if (Math.abs(value) <= 0.05) return "same time";
  return value < 0 ? `${label} before` : `${label} after`;
}

/** Pit duration is only shown when the archive records a comparable value. */
export function formatPitDuration(facts: Record<string, any> | null | undefined): string {
  if (!facts) return "Not recorded";
  if (facts.duration_status === "observed" && facts.duration_s !== null && facts.duration_s !== undefined) {
    const value = Number(facts.duration_s);
    return Number.isFinite(value) ? `${value.toFixed(1)}s` : "Not recorded";
  }
  if (facts.duration_status === "excluded_outlier") return "Not comparable";
  return "Not recorded";
}

export function formatPitCompounds(facts: Record<string, any> | null | undefined): string {
  if (!facts) return "Compound not recorded";
  const before = facts.compound || "Compound not recorded";
  const after = facts.compound_after || "next compound not recorded";
  return `${before} → ${after}`;
}

/** Makes the provenance of a motive explicit: inferred, unknown, or recorded. */
export function motiveLabel(motive: ReplayMomentMotive | null | undefined): string {
  const label = (motive?.label || "Unknown").trim() || "Unknown";
  const isUnknown = label.toLowerCase() === "unknown" || (motive?.status || "").toLowerCase() === "unknown";
  if (motive?.inferred === true) return `Inferred motive: ${label}`;
  if (isUnknown) return "Motive: Unknown (not inferred)";
  return `Motive: ${label} (recorded)`;
}

export function momentKindLabel(kind: string): string {
  if (kind === "overtake") return "Overtake";
  if (kind === "pit") return "Pit stop";
  if (kind === "flag") return "Flag";
  if (kind === "safety_car") return "Safety car";
  return kind;
}

export function isFilteredEmpty(moments: ReplayMoment[], filtered: ReplayMoment[]): boolean {
  return moments.length > 0 && filtered.length === 0;
}

export function clampInitialReplayStart(
  minTimeS: number | null | undefined,
  maxTimeS: number | null | undefined,
  rawStartAt: number
): number {
  const minT = minTimeS != null && Number.isFinite(Number(minTimeS)) ? Number(minTimeS) : 0;
  const candidate = Number.isFinite(rawStartAt) ? rawStartAt : minT;
  if (maxTimeS != null && Number.isFinite(Number(maxTimeS))) {
    const maxT = Number(maxTimeS);
    const upper = Math.max(minT, maxT - 60);
    return Math.min(upper, Math.max(minT, candidate));
  }
  return Math.max(minT, candidate);
}
