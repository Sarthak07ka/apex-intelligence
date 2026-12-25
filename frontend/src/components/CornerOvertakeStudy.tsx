import { useEffect, useState } from "react";
import { Activity, ChevronRight } from "lucide-react";
import { apiGet } from "../api/client";
import { InfoTooltip } from "./InfoTooltip";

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
      ? {
          label: "NO TELEMETRY",
          cls: "text-[#A1A1AA] border-[#3F3F46] bg-[#141418]",
          tip: "No telemetry-indexed race sessions match this circuit and season filter yet.",
        }
      : sampledSessions === 1
        ? {
            label: "SINGLE RACE",
            cls: "text-[#F5C518] border-[#F5C518]/45 bg-[#F5C518]/10",
            tip: "Statistics come from a single race. Treat rankings as descriptive — safety cars, tyres, or weather can skew one-off counts.",
          }
        : {
            label: `MULTI-RACE · ${sampledSessions}`,
            cls: "text-[#00D67D] border-[#00D67D]/45 bg-[#00D67D]/10",
            tip: `Pooled across ${sampledSessions} indexed races, reducing single-race noise from safety cars or outlier incidents.`,
          };

  return (
    <section
      className="bg-[#0F0F12] border border-[#26262E] rounded-md apex-evidence"
      aria-labelledby="corner-evidence-title"
      onMouseLeave={() => onHoverCorner?.(null)}
    >
      <header className="apex-evidence-header">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="corner-evidence-title" className="text-[#FAFAFA]">
              <Activity size={17} className="text-[#E10600]" /> Overtakes by corner
            </h2>
            {result && (
              <InfoTooltip title="Sample Evidence Tier" content={evidenceTier.tip} side="top">
                <span className={`apex-tier-pill cursor-help ${evidenceTier.cls}`}>
                  {evidenceTier.label}
                </span>
              </InfoTooltip>
            )}
          </div>
          <p className="text-[#A1A1AA]">
            Genuine on-track passes within 260m of a registered apex vs straight-segment / unattributed passes.
          </p>
        </div>
        <div className="apex-evidence-controls">
          <select
            aria-label="Corner study season"
            value={season}
            onChange={(event) => setSeason(event.target.value)}
            className="bg-[#09090B] border border-[#26262E] text-[#FAFAFA] rounded"
          >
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
            className="bg-[#09090B] border border-[#26262E] text-[#FAFAFA] rounded"
          >
            <option value="track">Track order</option>
            <option value="passes">Most passes</option>
            <option value="rate">Rate / 1,000</option>
          </select>
        </div>
      </header>

      {error && (
        <p className="apex-evidence-note text-[#FF3333]" role="alert">
          Could not load corner evidence.
        </p>
      )}
      {!result && !error && (
        <p className="apex-evidence-note font-mono-num text-xs text-[#A1A1AA]" role="status">
          Loading corner evidence…
        </p>
      )}

      {result && (
        <>
          {/* Attribution Split Bar */}
          <div className="px-5 py-3 border-y border-[#26262E] bg-[#09090B]/80 space-y-2.5">
            <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 text-xs font-mono-num">
              <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                <InfoTooltip
                  title="Corner-Zone Passes"
                  content="Genuine on-track overtakes whose completion point lies within 260m of a registered turn apex."
                  side="top"
                >
                  <span className="inline-flex items-center gap-1.5 text-[#A1A1AA] cursor-help hover:text-[#FAFAFA]">
                    <span className="w-2 h-2 rounded-[2px] bg-[#E10600]" />
                    <strong className="text-[#FAFAFA]">{attributedTotal}</strong> corner-zone passes
                    {totalPasses > 0 && <span className="text-[#71717A]">({cornerPct.toFixed(1)}%)</span>}
                  </span>
                </InfoTooltip>
                <InfoTooltip
                  title="Straight / Unattributed Passes"
                  content="Passes completed on long straights (>260m from any registered corner) or laps without fine-grained position telemetry."
                  side="top"
                >
                  <span className="inline-flex items-center gap-1.5 text-[#A1A1AA] cursor-help hover:text-[#FAFAFA]">
                    <span className="w-2 h-2 rounded-[2px] bg-[#F5C518]" />
                    <strong className="text-[#FAFAFA]">{straightTotal}</strong> straight / unattributed
                    {totalPasses > 0 && <span className="text-[#71717A]">({straightPct.toFixed(1)}%)</span>}
                  </span>
                </InfoTooltip>
              </div>
              <span className="text-[11px] text-[#A1A1AA]">
                <strong className="text-[#FAFAFA]">{sampledSessions}</strong> sampled{" "}
                {sampledSessions === 1 ? "session" : "sessions"}
                {result.session_code ? ` · ${result.session_code}` : ""}
              </span>
            </div>
            <div
              className="flex h-2 w-full rounded-full overflow-hidden bg-[#1A1A20] border border-[#26262E]"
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
                    className="h-full bg-[#E10600] origin-left apex-bar-sweep transition-transform duration-300"
                    style={{ width: `${cornerPct}%` }}
                  />
                  <div
                    className="h-full bg-[#F5C518]/90 origin-left apex-bar-sweep transition-transform duration-300"
                    style={{ width: `${straightPct}%`, animationDelay: "120ms" }}
                  />
                </>
              ) : (
                <div className="h-full w-full bg-[#26262E]/70" />
              )}
            </div>
          </div>

          {sampledSessions === 0 && totalPasses === 0 ? (
            <div className="px-5 py-7 text-center space-y-1">
              <div className="text-xs font-mono-num uppercase tracking-wider text-[#71717A]">
                No Telemetry Evidence Yet
              </div>
              <p className="text-xs text-[#A1A1AA] max-w-md mx-auto">
                No sampled corner passages or telemetry-attributed passes are indexed for this circuit and season
                filter. Select a telemetry-supported circuit or clear the season filter.
              </p>
            </div>
          ) : ordered.length > 0 ? (
            <div className="apex-evidence-rows apex-scrollbar">
              {ordered.map((corner, idx) => {
                const count = corner.assigned_overtakes;
                const rate = corner.overtakes_per_1000_passages;
                const passScale = count && count > 0 ? count / maxPasses : 0;
                const rateScale = rate && rate > 0 ? rate / maxRate : 0;
                const isZero = count === 0;
                const isSelected = selectedCorner === corner.corner_number;
                return (
                  <button
                    key={corner.corner_number}
                    type="button"
                    aria-pressed={isSelected}
                    onClick={() => onSelect(corner.corner_number)}
                    onMouseEnter={() => onHoverCorner?.(corner.corner_number)}
                    onFocus={() => onHoverCorner?.(corner.corner_number)}
                    onBlur={() => onHoverCorner?.(null)}
                    className={`apex-evidence-row ${isSelected ? "!bg-[#E10600]/10 !shadow-[inset_3px_0_0_#E10600]" : "hover:!bg-[#141418]"}`}
                    style={{ borderColor: "#26262E" }}
                  >
                    <span className="apex-evidence-label">
                      <strong className="text-[#FAFAFA]">{corner.name ?? `Turn ${corner.corner_number}`}</strong>
                      <small className="font-mono-num text-[#71717A] inline-flex items-center gap-1">
                        {corner.name ? `T${corner.corner_number}` : ""}
                        {corner.mean_attribution_confidence != null && (
                          <InfoTooltip
                            title="Attribution Confidence"
                            content="Mean geometric certainty (0–100%) that each pass completed inside this corner zone rather than a neighboring turn or straight."
                            side="top"
                          >
                            <span className="cursor-help hover:text-[#FAFAFA]">
                              {corner.name ? " · " : ""}conf {(corner.mean_attribution_confidence * 100).toFixed(0)}%
                            </span>
                          </InfoTooltip>
                        )}
                      </small>
                    </span>
                    <span className="space-y-1.5 min-w-0" aria-hidden="true">
                      <span className="relative h-[5px] bg-[#1A1A20] rounded-full overflow-hidden block">
                        <span
                          className="absolute inset-0 rounded-full origin-left apex-bar-sweep"
                          style={{
                            transform: `scaleX(${passScale})`,
                            backgroundColor: isZero ? "#3F3F46" : "#FAFAFA",
                            animationDelay: `${Math.min(idx * 25, 320)}ms`,
                          }}
                        />
                      </span>
                      <span className="relative h-[3px] bg-[#1A1A20] rounded-full overflow-hidden block">
                        <span
                          className="absolute inset-0 rounded-full origin-left apex-bar-sweep"
                          style={{
                            transform: `scaleX(${rateScale})`,
                            backgroundColor: rateScale > 0.65 ? "#E10600" : "#F5C518",
                            animationDelay: `${Math.min(idx * 25 + 60, 380)}ms`,
                          }}
                        />
                      </span>
                    </span>
                    <span
                      className={`apex-evidence-count font-mono-num text-xs ${
                        isZero ? "text-[#71717A]" : "text-[#FAFAFA] font-semibold"
                      }`}
                    >
                      {count === null ? "No data" : `${count} ${count === 1 ? "pass" : "passes"}`}
                    </span>
                    <span className="apex-evidence-rate font-mono-num text-[#A1A1AA]">
                      {rate === null ? (
                        "No sampled passages"
                      ) : (
                        <InfoTooltip
                          title="Overtake Rate per 1,000 Lap-Passages"
                          content="Normalized count of genuine passes per 1,000 times a car drove through this corner — lets you compare circuits with different lap counts or field sizes fairly."
                          side="left"
                        >
                          <span className="cursor-help hover:text-[#FAFAFA]">
                            {rate.toFixed(1)} / 1,000 · {corner.sampled_passages.toLocaleString()} lap-pass
                          </span>
                        </InfoTooltip>
                      )}
                    </span>
                    <ChevronRight size={14} aria-hidden="true" className="text-[#71717A]" />
                  </button>
                );
              })}
            </div>
          ) : (
            <p className="apex-evidence-note text-[#A1A1AA]">Corner evidence is unavailable for this layout.</p>
          )}

          <p className="apex-evidence-note border-t border-[#26262E] text-[11px] leading-relaxed text-[#71717A]">
            {result.scope_note ??
              "Corner-zone passes sit within 260m of a registered apex. Straight-segment passes (e.g. Kemmel Straight) and passes without telemetry remain in straight / unattributed. Zero means no assigned passes in the sampled sessions."}
          </p>
        </>
      )}
    </section>
  );
}
