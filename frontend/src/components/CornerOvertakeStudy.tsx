import { useEffect, useState } from "react";
import { Activity, ChevronRight } from "lucide-react";
import { apiGet } from "../api/client";

export interface CornerEvidence {
  corner_number: number;
  name: string | null;
  assigned_overtakes: number | null;
  sampled_sessions: number;
  sampled_passages: number;
  overtakes_in_sampled_sessions?: number | null;
  overtakes_per_1000_passages: number | null;
  mean_attribution_confidence?: number | null;
}

export interface CornerOvertakeStudyData {
  circuit_id?: string;
  season?: number | null;
  session_code?: string;
  corners: CornerEvidence[];
  sampled_sessions: number;
  attributed_corner_overtakes?: number;
  unassigned_overtakes: number;
  straight_or_unattributed_overtakes?: number;
  scope_note?: string;
}

export function CornerOvertakeStudy({
  circuitId,
  seasons,
  defaultSeason,
  selectedCorner,
  onSelect,
  onHoverCorner,
  onStudyLoaded,
}: {
  circuitId: string;
  seasons: number[];
  defaultSeason?: number;
  selectedCorner: number | null;
  onSelect: (corner: number) => void;
  onHoverCorner?: (corner: number | null) => void;
  onStudyLoaded?: (study: CornerOvertakeStudyData | null) => void;
}) {
  const [season, setSeason] = useState(defaultSeason ? String(defaultSeason) : "");
  const [result, setResult] = useState<CornerOvertakeStudyData | null>(null);
  const [error, setError] = useState(false);
  const [sort, setSort] = useState<"track" | "passes" | "rate">("track");

  useEffect(() => {
    const controller = new AbortController();
    setResult(null);
    setError(false);
    onStudyLoaded?.(null);
    const suffix = season ? `?season=${season}` : "";
    apiGet<CornerOvertakeStudyData>(`/circuits/${encodeURIComponent(circuitId)}/overtake-study${suffix}`, controller.signal)
      .then((data) => {
        if (!controller.signal.aborted) {
          setResult(data);
          onStudyLoaded?.(data);
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setError(true);
          onStudyLoaded?.(null);
        }
      });
    return () => controller.abort();
  }, [circuitId, season]);

  const corners = result?.corners ?? [];
  const ordered =
    sort === "track"
      ? corners
      : sort === "rate"
        ? [...corners].sort((a, b) => (b.overtakes_per_1000_passages ?? -1) - (a.overtakes_per_1000_passages ?? -1))
        : [...corners].sort((a, b) => (b.assigned_overtakes ?? -1) - (a.assigned_overtakes ?? -1));

  const maxPasses = Math.max(1, ...corners.map((corner) => corner.assigned_overtakes ?? 0));
  const maxRate = Math.max(0.01, ...corners.map((corner) => corner.overtakes_per_1000_passages ?? 0));

  const attributedTotal =
    result?.attributed_corner_overtakes ??
    corners.reduce((sum, c) => sum + (c.assigned_overtakes ?? 0), 0);
  const straightTotal =
    result?.straight_or_unattributed_overtakes ?? result?.unassigned_overtakes ?? 0;
  const totalPasses = attributedTotal + straightTotal;
  const cornerPct = totalPasses > 0 ? (attributedTotal / totalPasses) * 100 : 0;
  const straightPct = totalPasses > 0 ? (straightTotal / totalPasses) * 100 : 0;

  const sampledSessions = result?.sampled_sessions ?? 0;
  const evidenceTier =
    sampledSessions === 0
      ? { label: "NO TELEMETRY", cls: "text-[#94A3B8] border-[#334155] bg-[#141920]" }
      : sampledSessions === 1
        ? { label: "SINGLE RACE", cls: "text-[#F59E0B] border-[#F59E0B]/40 bg-[#F59E0B]/10" }
        : { label: `MULTI-RACE · ${sampledSessions}`, cls: "text-[#10B981] border-[#10B981]/40 bg-[#10B981]/10" };

  return (
    <section
      className="apex-panel apex-evidence"
      aria-labelledby="corner-evidence-title"
      onMouseLeave={() => onHoverCorner?.(null)}
    >
      <header className="apex-evidence-header">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="corner-evidence-title">
              <Activity size={17} /> Overtakes by corner
            </h2>
            {result && <span className={`apex-tier-pill ${evidenceTier.cls}`}>{evidenceTier.label}</span>}
          </div>
          <p>Genuine on-track passes within 260m of a registered apex vs straight-segment / unattributed passes.</p>
        </div>
        <div className="apex-evidence-controls">
          <select aria-label="Corner study season" value={season} onChange={(event) => setSeason(event.target.value)}>
            <option value="">All seasons</option>
            {seasons.map((year) => (
              <option key={year} value={year}>
                {year}
              </option>
            ))}
          </select>
          <select
            aria-label="Sort corners"
            value={sort}
            onChange={(event) => {
              const v = event.target.value;
              setSort(v === "passes" ? "passes" : v === "rate" ? "rate" : "track");
            }}
          >
            <option value="track">Track order</option>
            <option value="passes">Most passes</option>
            <option value="rate">Rate / 1,000</option>
          </select>
        </div>
      </header>

      {error && (
        <p className="apex-evidence-note text-[#F87171]" role="alert">
          Could not load corner evidence.
        </p>
      )}
      {!result && !error && (
        <p className="apex-evidence-note font-mono-num text-xs" role="status">
          Loading corner evidence…
        </p>
      )}

      {result && (
        <>
          {/* Wave 2B Attribution Split Bar */}
          <div className="px-5 py-3 border-y border-[#1E2631] bg-[#0B0F14]/70 space-y-2.5">
            <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 text-xs font-mono-num">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                <span className="inline-flex items-center gap-1.5 text-[#CBD5E1]">
                  <span className="w-2 h-2 rounded-[2px] bg-[#00D2BE]" />
                  <strong className="text-[#EDF2F7]">{attributedTotal}</strong> corner-zone passes
                  {totalPasses > 0 && <span className="text-[#64748B]">({cornerPct.toFixed(1)}%)</span>}
                </span>
                <span className="inline-flex items-center gap-1.5 text-[#CBD5E1]">
                  <span className="w-2 h-2 rounded-[2px] bg-[#F59E0B]" />
                  <strong className="text-[#EDF2F7]">{straightTotal}</strong> straight / unattributed
                  {totalPasses > 0 && <span className="text-[#64748B]">({straightPct.toFixed(1)}%)</span>}
                </span>
              </div>
              <span className="text-[11px] text-[#94A3B8]">
                <strong className="text-[#EDF2F7]">{sampledSessions}</strong> sampled{" "}
                {sampledSessions === 1 ? "session" : "sessions"}
                {result.session_code ? ` · ${result.session_code}` : ""}
              </span>
            </div>
            <div
              className="apex-attribution-bar"
              role="img"
              aria-label={
                totalPasses > 0
                  ? `${cornerPct.toFixed(1)}% corner-zone overtakes, ${straightPct.toFixed(1)}% straight or unattributed`
                  : "No recorded overtakes in selected sample"
              }
            >
              {totalPasses > 0 ? (
                <>
                  <div
                    className="h-full bg-[#00D2BE] origin-left transition-transform duration-300"
                    style={{ width: `${cornerPct}%` }}
                  />
                  <div
                    className="h-full bg-[#F59E0B]/85 origin-left transition-transform duration-300"
                    style={{ width: `${straightPct}%` }}
                  />
                </>
              ) : (
                <div className="h-full w-full bg-[#1E2631]/60" />
              )}
            </div>
          </div>

          {sampledSessions === 0 && totalPasses === 0 ? (
            <div className="px-5 py-7 text-center space-y-1">
              <div className="text-xs font-mono-num uppercase tracking-wider text-[#64748B]">
                No Telemetry Evidence Yet
              </div>
              <p className="text-xs text-[#94A3B8] max-w-md mx-auto">
                No sampled corner passages or telemetry-attributed passes are indexed for this circuit and season
                filter. Select a telemetry-supported circuit or clear the season filter.
              </p>
            </div>
          ) : ordered.length > 0 ? (
            <div className="apex-evidence-rows apex-scrollbar">
              {ordered.map((corner) => {
                const count = corner.assigned_overtakes;
                const rate = corner.overtakes_per_1000_passages;
                const passScale = count && count > 0 ? count / maxPasses : 0;
                const rateScale = rate && rate > 0 ? rate / maxRate : 0;
                const isZero = count === 0;
                return (
                  <button
                    key={corner.corner_number}
                    type="button"
                    aria-pressed={selectedCorner === corner.corner_number}
                    onClick={() => onSelect(corner.corner_number)}
                    onMouseEnter={() => onHoverCorner?.(corner.corner_number)}
                    onFocus={() => onHoverCorner?.(corner.corner_number)}
                    onBlur={() => onHoverCorner?.(null)}
                    className="apex-evidence-row"
                  >
                    <span className="apex-evidence-label">
                      <strong>{corner.name ?? `Turn ${corner.corner_number}`}</strong>
                      <small className="font-mono-num">
                        {corner.name ? `T${corner.corner_number}` : ""}
                        {corner.mean_attribution_confidence != null
                          ? `${corner.name ? " · " : ""}conf ${(corner.mean_attribution_confidence * 100).toFixed(0)}%`
                          : ""}
                      </small>
                    </span>
                    <span className="space-y-1.5 min-w-0" aria-hidden="true">
                      <span className="apex-evidence-meter block">
                        <span
                          style={{
                            transform: `scaleX(${passScale})`,
                            backgroundColor: isZero ? "#475569" : "#00D2BE",
                          }}
                        />
                      </span>
                      <span className="apex-evidence-meter block" style={{ height: 3 }}>
                        <span
                          style={{
                            transform: `scaleX(${rateScale})`,
                            backgroundColor: rateScale > 0.65 ? "#EF4444" : "#F59E0B",
                            opacity: 0.85,
                          }}
                        />
                      </span>
                    </span>
                    <span
                      className={`apex-evidence-count font-mono-num text-xs ${
                        isZero ? "text-[#64748B]" : "text-[#D6F6F1] font-semibold"
                      }`}
                    >
                      {count === null ? "No data" : `${count} ${count === 1 ? "pass" : "passes"}`}
                    </span>
                    <span className="apex-evidence-rate font-mono-num">
                      {rate === null
                        ? "No sampled passages"
                        : `${rate.toFixed(1)} / 1,000 · ${corner.sampled_passages.toLocaleString()} lap-pass`}
                    </span>
                    <ChevronRight size={14} aria-hidden="true" className="text-[#64748B]" />
                  </button>
                );
              })}
            </div>
          ) : (
            <p className="apex-evidence-note">Corner evidence is unavailable for this layout.</p>
          )}

          <p className="apex-evidence-note border-t border-[#1E2631]/70 text-[11px] leading-relaxed">
            {result.scope_note ??
              "Corner-zone passes sit within 260m of a registered apex. Straight-segment passes (e.g. Kemmel Straight) and passes without telemetry remain in straight / unattributed. Zero means no assigned passes in the sampled sessions."}
          </p>
        </>
      )}
    </section>
  );
}
