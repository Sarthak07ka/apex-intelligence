import React, { useEffect, useState } from "react";
import { apiGet } from "../api/client";
import { AnimatedNumber } from "../components/AnimatedNumber";
import { InfoTooltip, MetricLabel } from "../components/InfoTooltip";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import { getCompoundColor, getTeamColor } from "../utils/teamColors";

export const TyreIntelligence: React.FC = () => {
  const { season, roundNumber, selectedCircuitId } = useApex();
  const [stints, setStints] = useState<any[]>([]);
  const [benchmarks, setBenchmarks] = useState<any[]>([]);
  const [forecast, setForecast] = useState<any>(null);
  const [fCompound, setFCompound] = useState("MEDIUM");
  const [fAge, setFAge] = useState(12);
  const [fBaseMs, setFBaseMs] = useState(91500);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    setError(null);
    if (season != null && roundNumber != null) {
      apiGet(`/tyres/race/${season}/${roundNumber}`, ctrl.signal)
        .then((r) => setStints(r.stints || []))
        .catch((e) => {
          if (e?.name !== "AbortError") {
            setStints([]);
            setError(e?.message || "Failed to load race tyre stints");
          }
        });
    } else {
      setStints([]);
    }
    const benchUrl = selectedCircuitId
      ? `/tyres/benchmarks?circuit_id=${encodeURIComponent(selectedCircuitId)}`
      : "/tyres/benchmarks";
    apiGet(benchUrl, ctrl.signal)
      .then((r) => setBenchmarks(r.benchmarks || []))
      .catch((e) => {
        if (e?.name !== "AbortError") setBenchmarks([]);
      });
    return () => ctrl.abort();
  }, [season, roundNumber, selectedCircuitId]);

  useEffect(() => {
    const ctrl = new AbortController();
    const age = Math.max(0, Math.min(70, Number.isFinite(fAge) ? fAge : 10));
    const baseMs = Math.max(50000, Math.min(180000, Number.isFinite(fBaseMs) ? fBaseMs : 91500));
    const q = new URLSearchParams({
      compound: fCompound,
      current_tyre_age: String(age),
      base_lap_ms: String(baseMs),
      horizon_laps: "16",
    });
    if (selectedCircuitId) q.set("circuit_id", selectedCircuitId);
    apiGet(`/tyres/forecast?${q.toString()}`, ctrl.signal)
      .then(setForecast)
      .catch((e) => {
        if (e?.name !== "AbortError") setForecast(null);
      });
    return () => ctrl.abort();
  }, [fCompound, fAge, fBaseMs, selectedCircuitId]);

  const maxLap = Math.max(55, ...stints.map((s) => s.lap_end || 0));
  const driversList = Array.from(new Set(stints.map((s) => s.driver_code)));
  const activeCompoundColor = getCompoundColor(fCompound);

  return (
    <div className="space-y-4">
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3 apex-enter">
        <div>
          <span className="apex-label">FUEL-ADJUSTED DEGRADATION & STINT CLIFF MODELLING</span>
          <h1 className="text-base font-semibold text-[#FAFAFA]">
            Tyre Intelligence{" "}
            {season != null && roundNumber != null ? `(${season} R${String(roundNumber).padStart(2, "0")})` : "(No race selected)"}
          </h1>
        </div>
        <div className="flex flex-wrap gap-2">
          {benchmarks.map((b) => (
            <InfoTooltip
              key={b.compound}
              title={`${b.compound} Degradation Benchmark`}
              content={`Median fuel-corrected pace loss per lap on ${b.compound} tyres across ${b.sample_stints} historical stints at this circuit.`}
              side="bottom"
            >
              <div className="apex-well px-2.5 py-1 text-[11px] font-mono-num flex items-center gap-2 cursor-help">
                <TyrePill compound={b.compound} />
                <span>+{b.deg_p50_ms_per_lap} ms/L</span>
                <span className="text-[#71717A]">(n={b.sample_stints})</span>
              </div>
            </InfoTooltip>
          ))}
        </div>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#FF3333]/40 text-xs text-[#FF3333]">{error}</div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Stint Timeline Chart */}
        <div className="xl:col-span-7 apex-panel p-4 space-y-2 apex-enter apex-enter-2">
          <div className="flex items-center justify-between mb-1">
            <MetricLabel
              label="OBSERVED RACE STINT TIMELINES"
              title="Observed Stint Sequence"
              tip="Each horizontal band shows a driver's actual tyre compounds (Red=Soft, Yellow=Medium, White=Hard, Green=Inter, Blue=Wet) and laps completed per stint."
            />
            <StatusBadge status="OBSERVED" />
          </div>
          <div className="space-y-1.5 max-h-[440px] overflow-y-auto apex-scrollbar pr-1">
            {driversList.length === 0 && (
              <div className="apex-well p-6 text-center text-xs text-[#A1A1AA]">
                No tyre stint observations available for this selection.
              </div>
            )}
            {driversList.map((drv, idx) => {
              const drvStints = stints.filter((s) => s.driver_code === drv);
              const teamColor = getTeamColor(drvStints[0]?.constructor_id, drv);
              return (
                <div key={drv} className="flex items-center gap-2 text-xs">
                  <span
                    className="w-11 pl-1.5 font-mono-num font-semibold text-[#FAFAFA] shrink-0"
                    style={{ borderLeft: `3px solid ${teamColor}` }}
                  >
                    {drv}
                  </span>
                  <div className="flex-1 h-5 bg-[#09090B] rounded relative overflow-hidden flex border border-[#26262E]">
                    {drvStints.map((st) => {
                      const left = ((st.lap_start - 1) / maxLap) * 100;
                      const width = (st.stint_length / maxLap) * 100;
                      const col = getCompoundColor(st.compound);
                      return (
                        <div
                          key={st.stint}
                          title={`${st.compound} L${st.lap_start}-${st.lap_end} (${st.stint_length}L, adj deg ${st.deg_fuel_adjusted_ms_per_lap ?? "--"} ms/L)`}
                          className="h-full flex items-center justify-center text-[9px] font-mono-num font-bold text-[#09090B] border-r border-[#09090B] apex-bar-sweep"
                          style={{
                            position: "absolute",
                            left: `${left}%`,
                            width: `${width}%`,
                            backgroundColor: col,
                            opacity: 0.9,
                            animationDelay: `${Math.min(idx * 22, 320)}ms`,
                          }}
                        >
                          {st.stint_length >= 5 && st.compound ? `${st.compound[0]}${st.stint_length}` : ""}
                        </div>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        </div>

        {/* Uncertainty-Aware Stint Forecaster */}
        <div className="xl:col-span-5 apex-panel p-4 space-y-3 apex-enter apex-enter-3">
          <div className="flex items-center justify-between">
            <MetricLabel
              label="STINT PACE FORECASTER (80% INTERVAL)"
              title="80% Stint Degradation Cone"
              tip="Projects expected lap-time degradation over the next 16 laps with an 80% uncertainty envelope derived from empirical circuit-compound stints."
            />
            <StatusBadge status="PREDICTED" />
          </div>
          <div className="grid grid-cols-3 gap-2 text-xs">
            <div>
              <label className="apex-label block mb-1">Compound</label>
              <select value={fCompound} onChange={(e) => setFCompound(e.target.value)} className="w-full bg-[#09090B] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none">
                <option value="SOFT">SOFT</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="HARD">HARD</option>
              </select>
            </div>
            <div>
              <label className="apex-label block mb-1">Tyre Age (L)</label>
              <input type="number" min={0} max={55} value={fAge} onChange={(e) => setFAge(Number(e.target.value))} className="w-full bg-[#09090B] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none" />
            </div>
            <div>
              <label className="apex-label block mb-1">Base Pace (ms)</label>
              <input type="number" min={50000} max={180000} step={500} value={fBaseMs} onChange={(e) => setFBaseMs(Number(e.target.value))} className="w-full bg-[#09090B] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none" />
            </div>
          </div>

          {forecast && (
            <>
              <div className="grid grid-cols-2 gap-2 text-xs font-mono-num">
                <div className="apex-well p-2.5">
                  <MetricLabel
                    label="FUEL-ADJ DEG P50"
                    title="Median Fuel-Adjusted Degradation"
                    tip="Estimated pace loss per lap after removing the ~60 ms/lap gain from burning off fuel load."
                  />
                  <div className="text-sm font-bold text-[#00D67D] mt-0.5">
                    +<AnimatedNumber value={Number(forecast.deg_fuel_adjusted_p50_ms)} decimals={1} suffix=" ms/L" />
                  </div>
                </div>
                <div className="apex-well p-2.5">
                  <MetricLabel
                    label="COMPETITIVE LAPS LEFT"
                    title="Estimated Stint Life Remaining"
                    tip="Laps remaining before projected cumulative tyre degradation crosses the pit-loss cliff threshold."
                  />
                  <div className="text-sm font-bold text-[#F5C518] mt-0.5">
                    <AnimatedNumber value={Number(forecast.remaining_competitive_laps_est)} decimals={0} suffix=" laps" />
                  </div>
                </div>
              </div>
              <svg viewBox="0 0 420 175" className="w-full h-auto apex-well p-1">
                {(() => {
                  const traj: any[] = (forecast.trajectory || []).filter(
                    (t: any) =>
                      Number.isFinite(t?.ci_low_ms) &&
                      Number.isFinite(t?.ci_high_ms) &&
                      Number.isFinite(t?.predicted_ms)
                  );
                  if (traj.length === 0) return null;
                  const minY = Math.min(...traj.map((t) => t.ci_low_ms));
                  const maxY = Math.max(...traj.map((t) => t.ci_high_ms));
                  const xOf = (i: number) => 36 + (i / Math.max(1, traj.length - 1)) * 368;
                  const yOf = (v: number) => 146 - ((v - minY) / (maxY - minY || 1)) * 120;
                  const bandPts = [
                    ...traj.map((t, i) => `${xOf(i)},${yOf(t.ci_high_ms)}`),
                    ...traj.slice().reverse().map((t, ri) => `${xOf(traj.length - 1 - ri)},${yOf(t.ci_low_ms)}`),
                  ].join(" ");
                  const linePts = traj.map((t, i) => `${xOf(i)},${yOf(t.predicted_ms)}`).join(" ");
                  return (
                    <>
                      <polygon points={bandPts} fill={activeCompoundColor} fillOpacity="0.16" />
                      <polyline
                        key={`${fCompound}-${fAge}-${fBaseMs}-${selectedCircuitId}`}
                        className="apex-trace-draw"
                        pathLength={1}
                        fill="none"
                        stroke={activeCompoundColor}
                        strokeWidth="2.2"
                        points={linePts}
                      />
                      <text x="6" y="28" fontSize="9" fill="#71717A" fontFamily="JetBrains Mono">{(maxY / 1000).toFixed(1)}s</text>
                      <text x="6" y="148" fontSize="9" fill="#71717A" fontFamily="JetBrains Mono">{(minY / 1000).toFixed(1)}s</text>
                      <text x="36" y="166" fontSize="8.5" fill="#71717A" fontFamily="JetBrains Mono">+{traj[0].offset_lap ?? traj[0].lap_offset ?? 1}L</text>
                      <text x="404" y="166" textAnchor="end" fontSize="8.5" fill="#71717A" fontFamily="JetBrains Mono">+{traj[traj.length - 1].offset_lap ?? traj[traj.length - 1].lap_offset ?? traj.length}L</text>
                    </>
                  );
                })()}
              </svg>
              <div className="text-[11px] text-[#71717A] font-mono-num">
                Provenance: {forecast.provenance} ({forecast.empirical_stints_used} historical stints)
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
