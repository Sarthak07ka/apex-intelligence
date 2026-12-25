import { useEffect, useRef, useState } from "react";
import { AlertTriangle, FlaskConical, ShieldCheck } from "lucide-react";
import { apiGet } from "../api/client";
import { AnimatedNumber } from "./AnimatedNumber";
import { InfoTooltip, MetricLabel } from "./InfoTooltip";
import { TyrePill } from "./StatusBadge";

interface DonorRow {
  lap_number: number;
  window_time_s: number;
  delta_s: number;
  entry_speed_kmh: number;
  exit_speed_kmh: number;
  max_abs_boundary_speed_mismatch_kmh: number;
  selected?: boolean;
  compound?: string | null;
  compound_matched?: boolean | null;
  tyre_age_gap_laps?: number | null;
  fuel_lap_gap?: number | null;
  in_traffic?: boolean | null;
  interval_s?: number | null;
}

interface CounterfactualResult {
  supported: boolean;
  abstained?: boolean;
  abstention?: { code?: string; message: string } | null;
  dataset?: {
    season?: number;
    round_number?: number;
    event?: string | null;
    circuit?: string | null;
    session_code?: string;
    session_name?: string;
  };
  baseline?: { lap_number: number; telemetry_lap_time_s?: number };
  alternate?: { donor_lap_number: number; delta_vs_baseline_window_s?: number };
  whole_lap?: { observed_lap_time_s: number; counterfactual_lap_time_s: number; delta_s: number };
  matching?: {
    matched_donor_count: number;
    min_required_donors?: number;
    boundary_speed_tolerance_kmh?: number;
    compound_filter_applied?: boolean;
    baseline_compound?: string | null;
    baseline_tyre_life?: number | null;
    baseline_in_traffic?: boolean | null;
    baseline_interval_s?: number | null;
    donor_tyre_age_gap_laps?: number | null;
    donor_fuel_lap_gap?: number | null;
    donor_in_traffic?: boolean | null;
    unmatched_confounders?: string[];
  };
  uncertainty?: {
    donor_delta_range_s?: [number, number];
    donor_delta_median_s?: number;
    donor_delta_p25_s?: number;
    donor_delta_p75_s?: number;
    donor_delta_iqr_s?: number;
    winners_curse_gap_s?: number;
    cut_point_jitter_m?: number;
    cut_point_delta_range_s?: [number, number];
    pool_cut_point_delta_range_s?: [number, number];
    combined_sensitivity_range_s: [number, number];
    n_faster_donors?: number;
    n_slower_donors?: number;
    n_tied_donors?: number;
    sign_robust: boolean;
    sign_interpretation?: string;
    note?: string;
  };
  donor_pool?: DonorRow[];
  fixed_assumptions?: string[];
}

const signedSeconds = (value: number) => `${value > 0 ? "+" : ""}${value.toFixed(3)}s`;
const signedLaps = (value: number | null | undefined) => {
  if (value === null || value === undefined || !Number.isFinite(value)) return "N/A";
  if (value === 0) return "0 laps";
  return `${value > 0 ? "+" : ""}${value} ${Math.abs(value) === 1 ? "lap" : "laps"}`;
};
const trafficLabel = (value: boolean | null | undefined) =>
  value === true ? "TRAFFIC" : value === false ? "CLEAR" : "UNKNOWN";

function DonorPoolRangeChart({
  minVal,
  p25,
  median,
  p75,
  maxVal,
  poolJitterRange,
}: {
  minVal: number;
  p25: number;
  median: number;
  p75: number;
  maxVal: number;
  poolJitterRange?: [number, number] | null;
}) {
  const candidates = [minVal, p25, median, p75, maxVal, 0];
  if (poolJitterRange && poolJitterRange.every(Number.isFinite)) {
    candidates.push(poolJitterRange[0], poolJitterRange[1]);
  }
  const rawMin = Math.min(...candidates);
  const rawMax = Math.max(...candidates);
  const span = Math.max(rawMax - rawMin, 0.08);
  const pad = span * 0.1;
  const lo = rawMin - pad;
  const hi = rawMax + pad;
  const pct = (v: number) => Math.max(0, Math.min(100, ((v - lo) / (hi - lo)) * 100));

  const zeroX = pct(0);
  const minX = pct(minVal);
  const p25X = pct(p25);
  const medX = pct(median);
  const p75X = pct(p75);
  const maxX = pct(maxVal);
  const jitterValid = Boolean(poolJitterRange && poolJitterRange.every(Number.isFinite));
  const jitLoX = jitterValid ? pct(poolJitterRange![0]) : 0;
  const jitHiX = jitterValid ? pct(poolJitterRange![1]) : 0;

  return (
    <div className="apex-well p-3.5 space-y-2.5 apex-enter">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono-num uppercase tracking-wider text-[#71717A]">
        <MetricLabel
          label="Donor-Pool Delta Distribution (vs 0.000s baseline)"
          title="Donor-Pool Delta Distribution"
          tip="Empirical distribution across all entry/exit boundary-matched same-driver laps. Showing Best (min), P25–P75 interquartile range (IQR), Median (P50), and Slowest (max), plus outer cut-point jitter sensitivity."
        />
        <span className="flex flex-wrap items-center gap-3 normal-case tracking-normal text-[#A1A1AA]">
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-[#00D67D]" /> Best ({signedSeconds(minVal)})
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2 rounded-[2px] bg-[#2D9CDB]/30 border border-[#2D9CDB]/70" /> P25–P75
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-0.5 h-3 bg-[#F5C518]" /> Med ({signedSeconds(median)})
          </span>
        </span>
      </div>

      {/* Pure CSS/SVG GPU-friendly coordinate plot (zero layout animation) */}
      <div className="relative h-12 w-full">
        <svg viewBox="0 0 1000 64" preserveAspectRatio="none" className="w-full h-full overflow-visible">
          {/* Axis baseline */}
          <line x1="0" y1="32" x2="1000" y2="32" stroke="#26262E" strokeWidth="2" />

          {/* Pool cut-point jitter outer envelope */}
          {jitterValid && (
            <line
              x1={jitLoX * 10}
              y1="32"
              x2={jitHiX * 10}
              y2="32"
              stroke="#71717A"
              strokeWidth="4"
              strokeOpacity="0.45"
              strokeDasharray="6 4"
            />
          )}

          {/* Zero reference line */}
          <line
            x1={zeroX * 10}
            y1="8"
            x2={zeroX * 10}
            y2="56"
            stroke="#A1A1AA"
            strokeWidth="1.5"
            strokeDasharray="4 3"
          />

          {/* Min -> Max donor range whisker */}
          <line x1={minX * 10} y1="32" x2={maxX * 10} y2="32" stroke="#52525B" strokeWidth="3" />
          <line x1={minX * 10} y1="22" x2={minX * 10} y2="42" stroke="#00D67D" strokeWidth="2.5" />
          <line x1={maxX * 10} y1="24" x2={maxX * 10} y2="40" stroke="#A1A1AA" strokeWidth="2" />

          {/* P25–P75 IQR Box */}
          <rect
            x={p25X * 10}
            y="18"
            width={Math.max(4, (p75X - p25X) * 10)}
            height="28"
            rx="3"
            fill="#2D9CDB"
            fillOpacity="0.22"
            stroke="#2D9CDB"
            strokeWidth="1.8"
            className="apex-bar-sweep"
            style={{ transformBox: "fill-box", transformOrigin: "left center" }}
          />

          {/* Median marker */}
          <line x1={medX * 10} y1="12" x2={medX * 10} y2="52" stroke="#F5C518" strokeWidth="3.2" />

          {/* Best donor point (min) */}
          <circle cx={minX * 10} cy="32" r="5" fill="#00D67D" stroke="#09090B" strokeWidth="1.8" />
        </svg>
      </div>

      {/* Numeric scale labels */}
      <div className="grid grid-cols-3 sm:grid-cols-5 gap-2 text-[10.5px] font-mono-num pt-0.5 border-t border-[#26262E]">
        <div>
          <span className="text-[#71717A] block">Best (min)</span>
          <strong className="text-[#00D67D]">{signedSeconds(minVal)}</strong>
        </div>
        <div>
          <span className="text-[#71717A] block">P25</span>
          <strong className="text-[#D4D4D8]">{signedSeconds(p25)}</strong>
        </div>
        <div>
          <span className="text-[#71717A] block">Median (P50)</span>
          <strong className="text-[#F5C518]">{signedSeconds(median)}</strong>
        </div>
        <div>
          <span className="text-[#71717A] block">P75</span>
          <strong className="text-[#D4D4D8]">{signedSeconds(p75)}</strong>
        </div>
        <div>
          <span className="text-[#71717A] block">Slowest (max)</span>
          <strong className="text-[#D4D4D8]">{signedSeconds(maxVal)}</strong>
        </div>
      </div>
    </div>
  );
}

export function CornerWhatIf({
  number,
  distance,
  length,
  season,
  roundNumber,
  circuitId,
  circuitName,
}: {
  number: number;
  distance: number;
  length: number;
  season?: number | null;
  roundNumber?: number | null;
  circuitId?: string | null;
  circuitName?: string | null;
}) {
  const [driver, setDriver] = useState("LEC");
  const [lap, setLap] = useState("");
  const [result, setResult] = useState<CounterfactualResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState(false);
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  const query = () => {
    request.current?.abort();
    const ctrl = new AbortController();
    request.current = ctrl;
    setResult(null);
    setError(false);
    setLoading(true);
    const params = new URLSearchParams({
      driver: driver.toUpperCase(),
      corner_number: String(number),
      start_fraction: String(Math.max(0, (distance - 120) / length)),
      end_fraction: String(Math.min(1, (distance + 120) / length)),
    });
    if (lap) params.set("baseline_lap", lap);
    if (season != null) params.set("season", String(season));
    if (roundNumber != null) params.set("round_number", String(roundNumber));
    if (circuitId) params.set("circuit_id", circuitId);

    apiGet<CounterfactualResult>(`/telemetry/counterfactual?${params}`, ctrl.signal)
      .then((data) => {
        if (!ctrl.signal.aborted) setResult(data);
      })
      .catch(() => {
        if (!ctrl.signal.aborted) setError(true);
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
  };

  const comparison = result?.whole_lap;
  const unc = result?.uncertainty;
  const match = result?.matching;
  const range = unc?.combined_sensitivity_range_s;
  const donorRange = unc?.donor_delta_range_s;
  const poolJitter = unc?.pool_cut_point_delta_range_s;

  // Multi-circuit ready header copy: prefer backend returned dataset metadata, else props, else generic
  const metaEvent =
    result?.dataset?.event ||
    (circuitName ? `${season ? `${season} ` : ""}${circuitName}` : null) ||
    (circuitId ? `${season ? `${season} ` : ""}${circuitId}` : "Observed telemetry extract");
  const metaSeason =
    result?.dataset?.season != null && !metaEvent.includes(String(result.dataset.season))
      ? `${result.dataset.season} `
      : "";

  const hasIqr =
    donorRange?.every(Number.isFinite) &&
    unc?.donor_delta_p25_s != null &&
    Number.isFinite(unc.donor_delta_p25_s) &&
    unc?.donor_delta_median_s != null &&
    Number.isFinite(unc.donor_delta_median_s) &&
    unc?.donor_delta_p75_s != null &&
    Number.isFinite(unc.donor_delta_p75_s);

  return (
    <section className="apex-panel apex-evidence" aria-labelledby="corner-what-if">
      <header className="apex-evidence-header">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="corner-what-if">
              <FlaskConical size={17} /> Lap-time what-if
            </h2>
            {result?.supported && unc && (
              <InfoTooltip
                title={unc.sign_robust ? "Sign-Robust Counterfactual" : "Sign-Mixed Counterfactual"}
                content={
                  unc.sign_robust
                    ? "100% of matched donor corner traversals produced the same direction of lap-time change (zero sign flips across the donor pool)."
                    : "Matched donor laps disagree in direction: some faster, some slower. Expect higher uncertainty around any single-donor gain."
                }
              >
                <span
                  className={`apex-tier-pill cursor-help ${
                    unc.sign_robust
                      ? "text-[#00D67D] border-[#00D67D]/40 bg-[#00D67D]/10"
                      : "text-[#F5C518] border-[#F5C518]/40 bg-[#F5C518]/10"
                  }`}
                >
                  {unc.sign_robust ? (
                    <>
                      <ShieldCheck className="w-3 h-3" /> SIGN ROBUST
                    </>
                  ) : (
                    <>
                      <AlertTriangle className="w-3 h-3" /> SIGN MIXED
                    </>
                  )}
                </span>
              </InfoTooltip>
            )}
          </div>
          <p>
            {metaSeason}
            {metaEvent} · Turn {number} · boundary-matched same-driver donor comparison
          </p>
        </div>
      </header>

      <form
        className="apex-evidence-controls apex-what-if-controls"
        onSubmit={(event) => {
          event.preventDefault();
          query();
        }}
      >
        <label>
          Driver code
          <input
            value={driver}
            onChange={(event) => setDriver(event.target.value.toUpperCase())}
            pattern="[A-Z]{3}"
            maxLength={3}
            required
          />
        </label>
        <label>
          Baseline lap
          <input
            type="number"
            value={lap}
            onChange={(event) => setLap(event.target.value)}
            min={1}
            max={100}
            placeholder="Auto"
          />
        </label>
        <button
          type="submit"
          className="px-3.5 py-2 rounded font-mono-num text-xs font-semibold bg-[#E10600] text-white border border-[#E10600] hover:bg-[#c80500] disabled:opacity-60 transition-colors cursor-pointer"
          disabled={loading}
        >
          {loading ? "Matching laps…" : "Compare approaches"}
        </button>
      </form>

      {error && (
        <p className="apex-evidence-note text-[#FF3333]" role="alert">
          Could not load the telemetry comparison.
        </p>
      )}
      {result && !result.supported && (
        <div className="px-5 pb-4">
          <div className="apex-well p-3 border-[#F5C518]/30 text-xs text-[#D4D4D8]" role="status">
            <span className="font-mono-num uppercase text-[10px] text-[#F5C518] block mb-0.5">
              Abstained · {result.abstention?.code || "insufficient_evidence"}
            </span>
            {result.abstention?.message ?? "Too little matched evidence for an estimate."}
          </div>
        </div>
      )}

      {result?.supported && comparison && (
        <div className="px-5 pb-4 space-y-3 apex-enter" aria-live="polite">
          {/* Headline KPI Row */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 font-mono-num">
            <div className="apex-well p-2.5">
              <MetricLabel
                label="Observed Lap"
                tip="Actual telemetry-measured whole lap time for the selected baseline lap."
              />
              <div className="text-sm font-bold text-[#FAFAFA] mt-0.5">
                <AnimatedNumber value={comparison.observed_lap_time_s} decimals={3} suffix="s" />
              </div>
              <div className="text-[10px] text-[#71717A]">Lap {result.baseline?.lap_number}</div>
            </div>
            <div className="apex-well p-2.5">
              <MetricLabel
                label="Best-Donor CF"
                tip="Counterfactual lap time when substituting the corner segment from the fastest boundary-matched donor lap."
              />
              <div className="text-sm font-bold text-[#00D67D] mt-0.5">
                <AnimatedNumber value={comparison.counterfactual_lap_time_s} decimals={3} suffix="s" />
              </div>
              <div className="text-[10px] text-[#71717A]">Donor L{result.alternate?.donor_lap_number}</div>
            </div>
            <div className="apex-well p-2.5">
              <MetricLabel
                label="Best Delta"
                tip="Best achievable lap-time shift from substituting this single corner segment (negative = faster)."
              />
              <div
                className={`text-sm font-bold mt-0.5 ${
                  comparison.delta_s < 0 ? "text-[#00D67D]" : "text-[#FF3333]"
                }`}
              >
                <AnimatedNumber
                  value={comparison.delta_s}
                  decimals={3}
                  prefix={comparison.delta_s > 0 ? "+" : ""}
                  suffix="s"
                />
              </div>
              <div className="text-[10px] text-[#71717A]">
                {match?.matched_donor_count ?? 0} matched donors
              </div>
            </div>
            <div className="apex-well p-2.5">
              <MetricLabel
                label="Median Donor"
                tip="Median (P50) lap-time delta across the entire matched donor pool — robust against single-lap selection optimism."
              />
              <div className="text-sm font-bold text-[#F5C518] mt-0.5">
                {unc?.donor_delta_median_s != null && Number.isFinite(unc.donor_delta_median_s) ? (
                  <AnimatedNumber
                    value={unc.donor_delta_median_s}
                    decimals={3}
                    prefix={unc.donor_delta_median_s > 0 ? "+" : ""}
                    suffix="s"
                  />
                ) : (
                  "N/A"
                )}
              </div>
              <div className="text-[10px] text-[#71717A]">
                {unc?.n_faster_donors ?? 0} faster / {unc?.n_slower_donors ?? 0} slower
              </div>
            </div>
          </div>

          {/* Winner's-Curse Callout */}
          {unc?.winners_curse_gap_s != null && Number.isFinite(unc.winners_curse_gap_s) && (
            <div className="rounded-md border border-[#F5C518]/35 bg-[#F5C518]/[0.06] p-3 flex items-start gap-2.5 text-xs">
              <AlertTriangle className="w-4 h-4 text-[#F5C518] shrink-0 mt-0.5" />
              <div className="space-y-0.5 min-w-0">
                <div className="font-semibold text-[#FDE68A] font-mono-num flex flex-wrap items-center gap-1.5">
                  <InfoTooltip
                    title="Winner's-Curse Bias"
                    content="The gap between the single fastest matched donor lap and the pool median (P50). Cherry-picking the best traversal overstates expected repeatable corner gain."
                  >
                    <span className="cursor-help underline decoration-dotted decoration-[#F5C518]/60 underline-offset-2">
                      Winner&apos;s-curse gap: {unc.winners_curse_gap_s.toFixed(3)}s
                    </span>
                  </InfoTooltip>
                  <span className="font-normal text-[#D4D4D8]">
                    ({signedSeconds(donorRange?.[0] ?? comparison.delta_s)} best vs{" "}
                    {signedSeconds(unc.donor_delta_median_s ?? 0)} median)
                  </span>
                </div>
                <p className="text-[11px] text-[#D4D4D8] leading-relaxed">
                  Selecting the single fastest matched traversal exaggerates expected gain relative to the median
                  donor. {unc.sign_interpretation ?? ""}
                </p>
              </div>
            </div>
          )}

          {/* Horizontal Donor-Pool Range Bar */}
          {hasIqr && donorRange && (
            <DonorPoolRangeChart
              minVal={donorRange[0]}
              p25={unc!.donor_delta_p25_s!}
              median={unc!.donor_delta_median_s!}
              p75={unc!.donor_delta_p75_s!}
              maxVal={donorRange[1]}
              poolJitterRange={poolJitter ?? null}
            />
          )}

          {/* Wave 2B Confounder & Matching Diagnostics Grid */}
          {match && (
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2 text-[11px] font-mono-num">
              <div className="apex-well p-2">
                <MetricLabel
                  label="Compound Filter"
                  tip="Whether donor laps were strictly restricted to the exact same Pirelli tyre compound as the baseline lap."
                />
                <span
                  className={`inline-block mt-1 px-1.5 py-0.5 rounded text-[10px] border ${
                    match.compound_filter_applied
                      ? "text-[#00D67D] border-[#00D67D]/40 bg-[#00D67D]/10"
                      : "text-[#F5C518] border-[#F5C518]/40 bg-[#F5C518]/10"
                  }`}
                >
                  {match.compound_filter_applied ? "APPLIED" : "UNFILTERED"}
                </span>
              </div>
              <div className="apex-well p-2">
                <MetricLabel
                  label="Baseline Compound"
                  tip="Pirelli compound and tyre age (laps completed on this set) for the baseline lap."
                />
                <div className="mt-1">
                  {match.baseline_compound ? (
                    <TyrePill compound={match.baseline_compound} age={match.baseline_tyre_life ?? null} />
                  ) : (
                    <span className="text-[#71717A]">UNKNOWN</span>
                  )}
                </div>
              </div>
              <div className="apex-well p-2">
                <MetricLabel
                  label="Tyre Age Gap"
                  tip="Difference in tyre life (laps) between donor and baseline. Large gaps confound grip comparisons."
                />
                <strong className="text-[#FAFAFA] block mt-1">{signedLaps(match.donor_tyre_age_gap_laps)}</strong>
              </div>
              <div className="apex-well p-2">
                <MetricLabel
                  label="Fuel Lap Gap"
                  tip="Race lap difference between donor and baseline — proxy for residual fuel mass (~0.03s/lap effect)."
                />
                <strong className="text-[#FAFAFA] block mt-1">{signedLaps(match.donor_fuel_lap_gap)}</strong>
              </div>
              <div className="apex-well p-2">
                <MetricLabel
                  label="Baseline Traffic"
                  tip="Whether the baseline car was within dirty-air wake (<2.0s behind a car ahead; interval 0.0s leader = clear)."
                />
                <strong
                  className={`block mt-1 ${
                    match.baseline_in_traffic === true
                      ? "text-[#F5C518]"
                      : match.baseline_in_traffic === false
                        ? "text-[#00D67D]"
                        : "text-[#71717A]"
                  }`}
                >
                  {trafficLabel(match.baseline_in_traffic)}
                </strong>
              </div>
              <div className="apex-well p-2">
                <MetricLabel
                  label="Donor Traffic"
                  tip="Whether the selected best donor traversal experienced dirty-air traffic ahead."
                />
                <strong
                  className={`block mt-1 ${
                    match.donor_in_traffic === true
                      ? "text-[#F5C518]"
                      : match.donor_in_traffic === false
                        ? "text-[#00D67D]"
                        : "text-[#71717A]"
                  }`}
                >
                  {trafficLabel(match.donor_in_traffic)}
                </strong>
              </div>
              <div className="apex-well p-2 col-span-2">
                <MetricLabel
                  label="Pool Cut-Point Jitter Range"
                  tip="Full sensitivity envelope when shifting window entry/exit cut points ±15 m across the entire donor pool."
                />
                <strong className="text-[#D4D4D8] block mt-1">
                  {poolJitter?.every(Number.isFinite)
                    ? `${signedSeconds(poolJitter[0])} → ${signedSeconds(poolJitter[1])}`
                    : range?.every(Number.isFinite)
                      ? `${signedSeconds(range[0])} → ${signedSeconds(range[1])}`
                      : "N/A"}
                </strong>
              </div>
            </div>
          )}

          {/* Optional expandable matched donor pool */}
          {result.donor_pool && result.donor_pool.length > 0 && (
            <details className="text-xs">
              <summary className="cursor-pointer font-mono-num text-[11px] text-[#E10600] hover:underline select-none">
                Inspect {result.donor_pool.length} matched donor laps
              </summary>
              <div className="mt-2 max-h-48 overflow-auto apex-scrollbar apex-well">
                <table className="w-full text-[11px] font-mono-num border-collapse">
                  <thead className="sticky top-0 bg-[#09090B] text-[10px] text-[#71717A] uppercase border-b border-[#26262E]">
                    <tr>
                      <th className="px-2.5 py-1.5 text-left">Lap</th>
                      <th className="px-2 py-1.5 text-right">Delta</th>
                      <th className="px-2 py-1.5 text-left">Comp</th>
                      <th className="px-2 py-1.5 text-right">Age Δ</th>
                      <th className="px-2 py-1.5 text-right">Fuel Δ</th>
                      <th className="px-2 py-1.5 text-center">Traffic</th>
                      <th className="px-2.5 py-1.5 text-right">Max V-err</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#26262E]">
                    {result.donor_pool.map((row) => (
                      <tr
                        key={row.lap_number}
                        className={row.selected ? "bg-[#00D67D]/10" : "hover:bg-[#1A1A20]"}
                      >
                        <td className="px-2.5 py-1 text-[#FAFAFA]">
                          L{row.lap_number}
                          {row.selected && <span className="ml-1 text-[9px] text-[#00D67D]">BEST</span>}
                        </td>
                        <td
                          className={`px-2 py-1 text-right font-semibold ${
                            row.delta_s < 0 ? "text-[#00D67D]" : "text-[#FF3333]"
                          }`}
                        >
                          {signedSeconds(row.delta_s)}
                        </td>
                        <td className="px-2 py-1">
                          {row.compound ? <TyrePill compound={row.compound} /> : <span className="text-[#71717A]">—</span>}
                        </td>
                        <td className="px-2 py-1 text-right text-[#A1A1AA]">{signedLaps(row.tyre_age_gap_laps)}</td>
                        <td className="px-2 py-1 text-right text-[#A1A1AA]">{signedLaps(row.fuel_lap_gap)}</td>
                        <td className="px-2 py-1 text-center text-[#A1A1AA]">{trafficLabel(row.in_traffic)}</td>
                        <td className="px-2.5 py-1 text-right text-[#A1A1AA]">
                          {row.max_abs_boundary_speed_mismatch_kmh.toFixed(1)} km/h
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          )}
        </div>
      )}

      <details className="apex-evidence-note border-t border-[#26262E]">
        <summary className="cursor-pointer select-none">Method and limits</summary>
        <p className="mt-1.5">
          Matches entry and exit speeds at the ends of a bounded ~240 m window. It is a sensitivity envelope, not a
          sampling confidence interval. A faster segment does not establish what caused the difference or whether a
          driver could repeat it.
        </p>
        {result?.fixed_assumptions?.length ? (
          <ul className="list-disc pl-5 mt-1 space-y-0.5 text-[11px] text-[#A1A1AA]">
            {result.fixed_assumptions.map((value) => (
              <li key={value}>{value}</li>
            ))}
          </ul>
        ) : null}
      </details>
    </section>
  );
}
