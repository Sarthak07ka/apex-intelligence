import { useEffect, useRef, useState } from "react";
import { AlertTriangle, FlaskConical, ShieldCheck } from "lucide-react";
import { apiGet } from "../api/client";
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
    <div className="apex-well p-3.5 space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2 text-[10px] font-mono-num uppercase tracking-wider text-[#64748B]">
        <span>Donor-Pool Delta Distribution (vs 0.000s baseline)</span>
        <span className="flex flex-wrap items-center gap-3 normal-case tracking-normal text-[#94A3B8]">
          <span className="inline-flex items-center gap-1">
            <span className="w-2 h-2 rounded-full bg-[#00D2BE]" /> Best ({signedSeconds(minVal)})
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-2.5 h-2 rounded-[2px] bg-[#38BDF8]/30 border border-[#38BDF8]/70" /> P25–P75
          </span>
          <span className="inline-flex items-center gap-1">
            <span className="w-0.5 h-3 bg-[#F59E0B]" /> Med ({signedSeconds(median)})
          </span>
        </span>
      </div>

      {/* Pure CSS/SVG GPU-friendly coordinate plot (zero layout animation) */}
      <div className="relative h-12 w-full">
        <svg viewBox="0 0 1000 64" preserveAspectRatio="none" className="w-full h-full overflow-visible">
          {/* Axis baseline */}
          <line x1="0" y1="32" x2="1000" y2="32" stroke="#1E2631" strokeWidth="2" />

          {/* Pool cut-point jitter outer envelope */}
          {jitterValid && (
            <line
              x1={jitLoX * 10}
              y1="32"
              x2={jitHiX * 10}
              y2="32"
              stroke="#64748B"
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
            stroke="#94A3B8"
            strokeWidth="1.5"
            strokeDasharray="4 3"
          />

          {/* Min -> Max donor range whisker */}
          <line x1={minX * 10} y1="32" x2={maxX * 10} y2="32" stroke="#475569" strokeWidth="3" />
          <line x1={minX * 10} y1="22" x2={minX * 10} y2="42" stroke="#00D2BE" strokeWidth="2.5" />
          <line x1={maxX * 10} y1="24" x2={maxX * 10} y2="40" stroke="#94A3B8" strokeWidth="2" />

          {/* P25–P75 IQR Box */}
          <rect
            x={p25X * 10}
            y="18"
            width={Math.max(4, (p75X - p25X) * 10)}
            height="28"
            rx="3"
            fill="#38BDF8"
            fillOpacity="0.22"
            stroke="#38BDF8"
            strokeWidth="1.8"
          />

          {/* Median marker */}
          <line x1={medX * 10} y1="12" x2={medX * 10} y2="52" stroke="#F59E0B" strokeWidth="3.2" />

          {/* Best donor point (min) */}
          <circle cx={minX * 10} cy="32" r="5" fill="#00D2BE" stroke="#080A0D" strokeWidth="1.8" />
        </svg>
      </div>

      {/* Numeric scale labels */}
      <div className="grid grid-cols-3 sm:grid-cols-5 gap-2 text-[10.5px] font-mono-num pt-0.5 border-t border-[#1E2631]/70">
        <div>
          <span className="text-[#64748B] block">Best (min)</span>
          <strong className="text-[#00D2BE]">{signedSeconds(minVal)}</strong>
        </div>
        <div>
          <span className="text-[#64748B] block">P25</span>
          <strong className="text-[#CBD5E1]">{signedSeconds(p25)}</strong>
        </div>
        <div>
          <span className="text-[#64748B] block">Median (P50)</span>
          <strong className="text-[#F59E0B]">{signedSeconds(median)}</strong>
        </div>
        <div>
          <span className="text-[#64748B] block">P75</span>
          <strong className="text-[#CBD5E1]">{signedSeconds(p75)}</strong>
        </div>
        <div>
          <span className="text-[#64748B] block">Slowest (max)</span>
          <strong className="text-[#CBD5E1]">{signedSeconds(maxVal)}</strong>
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
              <span
                className={`apex-tier-pill ${
                  unc.sign_robust
                    ? "text-[#10B981] border-[#10B981]/40 bg-[#10B981]/10"
                    : "text-[#F59E0B] border-[#F59E0B]/40 bg-[#F59E0B]/10"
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
        <button type="submit" className="apex-action apex-action-primary" disabled={loading}>
          {loading ? "Matching laps…" : "Compare approaches"}
        </button>
      </form>

      {error && (
        <p className="apex-evidence-note text-[#F87171]" role="alert">
          Could not load the telemetry comparison.
        </p>
      )}
      {result && !result.supported && (
        <div className="px-5 pb-4">
          <div className="apex-well p-3 border-[#F59E0B]/30 text-xs text-[#CBD5E1]" role="status">
            <span className="font-mono-num uppercase text-[10px] text-[#F59E0B] block mb-0.5">
              Abstained · {result.abstention?.code || "insufficient_evidence"}
            </span>
            {result.abstention?.message ?? "Too little matched evidence for an estimate."}
          </div>
        </div>
      )}

      {result?.supported && comparison && (
        <div className="px-5 pb-4 space-y-3" aria-live="polite">
          {/* Headline KPI Row */}
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 font-mono-num">
            <div className="apex-well p-2.5">
              <div className="apex-label">Observed Lap</div>
              <div className="text-sm font-bold text-[#EDF2F7] mt-0.5">
                {comparison.observed_lap_time_s.toFixed(3)}s
              </div>
              <div className="text-[10px] text-[#64748B]">Lap {result.baseline?.lap_number}</div>
            </div>
            <div className="apex-well p-2.5">
              <div className="apex-label">Best-Donor CF</div>
              <div className="text-sm font-bold text-[#00D2BE] mt-0.5">
                {comparison.counterfactual_lap_time_s.toFixed(3)}s
              </div>
              <div className="text-[10px] text-[#64748B]">Donor L{result.alternate?.donor_lap_number}</div>
            </div>
            <div className="apex-well p-2.5">
              <div className="apex-label">Best Delta</div>
              <div
                className={`text-sm font-bold mt-0.5 ${
                  comparison.delta_s < 0 ? "text-[#00D2BE]" : "text-[#F87171]"
                }`}
              >
                {signedSeconds(comparison.delta_s)}
              </div>
              <div className="text-[10px] text-[#64748B]">
                {match?.matched_donor_count ?? 0} matched donors
              </div>
            </div>
            <div className="apex-well p-2.5">
              <div className="apex-label">Median Donor</div>
              <div className="text-sm font-bold text-[#F59E0B] mt-0.5">
                {unc?.donor_delta_median_s != null && Number.isFinite(unc.donor_delta_median_s)
                  ? signedSeconds(unc.donor_delta_median_s)
                  : "N/A"}
              </div>
              <div className="text-[10px] text-[#64748B]">
                {unc?.n_faster_donors ?? 0} faster / {unc?.n_slower_donors ?? 0} slower
              </div>
            </div>
          </div>

          {/* Winner's-Curse Callout */}
          {unc?.winners_curse_gap_s != null && Number.isFinite(unc.winners_curse_gap_s) && (
            <div className="rounded-md border border-[#F59E0B]/35 bg-[#F59E0B]/[0.06] p-3 flex items-start gap-2.5 text-xs">
              <AlertTriangle className="w-4 h-4 text-[#F59E0B] shrink-0 mt-0.5" />
              <div className="space-y-0.5 min-w-0">
                <div className="font-semibold text-[#FDE68A] font-mono-num">
                  Winner&apos;s-curse gap: {unc.winners_curse_gap_s.toFixed(3)}s{" "}
                  <span className="font-normal text-[#CBD5E1]">
                    ({signedSeconds(donorRange?.[0] ?? comparison.delta_s)} best vs{" "}
                    {signedSeconds(unc.donor_delta_median_s ?? 0)} median)
                  </span>
                </div>
                <p className="text-[11px] text-[#CBD5E1] leading-relaxed">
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
                <span className="apex-label block">Compound Filter</span>
                <span
                  className={`inline-block mt-1 px-1.5 py-0.5 rounded text-[10px] border ${
                    match.compound_filter_applied
                      ? "text-[#10B981] border-[#10B981]/40 bg-[#10B981]/10"
                      : "text-[#F59E0B] border-[#F59E0B]/40 bg-[#F59E0B]/10"
                  }`}
                >
                  {match.compound_filter_applied ? "APPLIED" : "UNFILTERED"}
                </span>
              </div>
              <div className="apex-well p-2">
                <span className="apex-label block">Baseline Compound</span>
                <div className="mt-1">
                  {match.baseline_compound ? (
                    <TyrePill compound={match.baseline_compound} age={match.baseline_tyre_life ?? null} />
                  ) : (
                    <span className="text-[#64748B]">UNKNOWN</span>
                  )}
                </div>
              </div>
              <div className="apex-well p-2">
                <span className="apex-label block">Tyre Age Gap</span>
                <strong className="text-[#EDF2F7] block mt-1">{signedLaps(match.donor_tyre_age_gap_laps)}</strong>
              </div>
              <div className="apex-well p-2">
                <span className="apex-label block">Fuel Lap Gap</span>
                <strong className="text-[#EDF2F7] block mt-1">{signedLaps(match.donor_fuel_lap_gap)}</strong>
              </div>
              <div className="apex-well p-2">
                <span className="apex-label block">Baseline Traffic</span>
                <strong
                  className={`block mt-1 ${
                    match.baseline_in_traffic === true
                      ? "text-[#F59E0B]"
                      : match.baseline_in_traffic === false
                        ? "text-[#10B981]"
                        : "text-[#64748B]"
                  }`}
                >
                  {trafficLabel(match.baseline_in_traffic)}
                </strong>
              </div>
              <div className="apex-well p-2">
                <span className="apex-label block">Donor Traffic</span>
                <strong
                  className={`block mt-1 ${
                    match.donor_in_traffic === true
                      ? "text-[#F59E0B]"
                      : match.donor_in_traffic === false
                        ? "text-[#10B981]"
                        : "text-[#64748B]"
                  }`}
                >
                  {trafficLabel(match.donor_in_traffic)}
                </strong>
              </div>
              <div className="apex-well p-2 col-span-2">
                <span className="apex-label block">Pool Cut-Point Jitter Range</span>
                <strong className="text-[#CBD5E1] block mt-1">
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
              <summary className="cursor-pointer font-mono-num text-[11px] text-[#8EE2D8] hover:underline select-none">
                Inspect {result.donor_pool.length} matched donor laps
              </summary>
              <div className="mt-2 max-h-48 overflow-auto apex-scrollbar apex-well">
                <table className="w-full text-[11px] font-mono-num border-collapse">
                  <thead className="sticky top-0 bg-[#080A0D] text-[10px] text-[#64748B] uppercase border-b border-[#1E2631]">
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
                  <tbody className="divide-y divide-[#1E2631]/60">
                    {result.donor_pool.map((row) => (
                      <tr
                        key={row.lap_number}
                        className={row.selected ? "bg-[#00D2BE]/10" : "hover:bg-[#141920]"}
                      >
                        <td className="px-2.5 py-1 text-[#EDF2F7]">
                          L{row.lap_number}
                          {row.selected && <span className="ml-1 text-[9px] text-[#00D2BE]">BEST</span>}
                        </td>
                        <td
                          className={`px-2 py-1 text-right font-semibold ${
                            row.delta_s < 0 ? "text-[#00D2BE]" : "text-[#F87171]"
                          }`}
                        >
                          {signedSeconds(row.delta_s)}
                        </td>
                        <td className="px-2 py-1">
                          {row.compound ? <TyrePill compound={row.compound} /> : <span className="text-[#64748B]">—</span>}
                        </td>
                        <td className="px-2 py-1 text-right text-[#94A3B8]">{signedLaps(row.tyre_age_gap_laps)}</td>
                        <td className="px-2 py-1 text-right text-[#94A3B8]">{signedLaps(row.fuel_lap_gap)}</td>
                        <td className="px-2 py-1 text-center text-[#94A3B8]">{trafficLabel(row.in_traffic)}</td>
                        <td className="px-2.5 py-1 text-right text-[#94A3B8]">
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

      <details className="apex-evidence-note border-t border-[#1E2631]/70">
        <summary className="cursor-pointer select-none">Method and limits</summary>
        <p className="mt-1.5">
          Matches entry and exit speeds at the ends of a bounded ~240 m window. It is a sensitivity envelope, not a
          sampling confidence interval. A faster segment does not establish what caused the difference or whether a
          driver could repeat it.
        </p>
        {result?.fixed_assumptions?.length ? (
          <ul className="list-disc pl-5 mt-1 space-y-0.5 text-[11px] text-[#94A3B8]">
            {result.fixed_assumptions.map((value) => (
              <li key={value}>{value}</li>
            ))}
          </ul>
        ) : null}
      </details>
    </section>
  );
}
