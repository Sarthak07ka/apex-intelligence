import React, { useEffect, useState } from "react";
import { apiGet } from "../api/client";
import { COMPOUND_COLORS, StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";

export const TyreIntelligence: React.FC = () => {
  const { season, roundNumber, selectedCircuitId } = useApex();
  const [stints, setStints] = useState<any[]>([]);
  const [benchmarks, setBenchmarks] = useState<any[]>([]);
  const [forecast, setForecast] = useState<any>(null);
  const [fCompound, setFCompound] = useState("MEDIUM");
  const [fAge, setFAge] = useState(12);
  const [fBaseMs, setFBaseMs] = useState(91500);

  useEffect(() => {
    if (!season) return;
    apiGet(`/tyres/race/${season}/${roundNumber}`)
      .then((r) => setStints(r.stints || []))
      .catch(() => {});
    apiGet(`/tyres/benchmarks?circuit_id=${selectedCircuitId}`)
      .then((r) => setBenchmarks(r.benchmarks || []))
      .catch(() => {});
  }, [season, roundNumber, selectedCircuitId]);

  useEffect(() => {
    apiGet(`/tyres/forecast?compound=${fCompound}&current_tyre_age=${fAge}&base_lap_ms=${fBaseMs}&horizon_laps=16&circuit_id=${selectedCircuitId}`)
      .then(setForecast)
      .catch(() => {});
  }, [fCompound, fAge, fBaseMs, selectedCircuitId]);

  const maxLap = Math.max(55, ...stints.map((s) => s.lap_end || 0));
  const driversList = Array.from(new Set(stints.map((s) => s.driver_code)));

  return (
    <div className="space-y-4">
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label">FUEL-ADJUSTED DEGRADATION & STINT CLIFF MODELLING</span>
          <h1 className="text-base font-semibold text-[#EDF2F7]">Tyre Intelligence ({season} R{String(roundNumber).padStart(2, "0")})</h1>
        </div>
        <div className="flex flex-wrap gap-2">
          {benchmarks.map((b) => (
            <div key={b.compound} className="apex-well px-2.5 py-1 text-[11px] font-mono-num flex items-center gap-2">
              <TyrePill compound={b.compound} />
              <span>+{b.deg_p50_ms_per_lap} ms/L</span>
              <span className="text-[#64748B]">(n={b.sample_stints})</span>
            </div>
          ))}
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Stint Timeline Chart */}
        <div className="xl:col-span-7 apex-panel p-4 space-y-2">
          <div className="flex items-center justify-between mb-1">
            <span className="apex-label">OBSERVED RACE STINT TIMELINES</span>
            <StatusBadge status="OBSERVED" />
          </div>
          <div className="space-y-1.5 max-h-[420px] overflow-y-auto apex-scrollbar pr-1">
            {driversList.map((drv) => {
              const drvStints = stints.filter((s) => s.driver_code === drv);
              return (
                <div key={drv} className="flex items-center gap-2 text-xs">
                  <span className="w-10 font-mono-num font-semibold text-[#EDF2F7] shrink-0">{drv}</span>
                  <div className="flex-1 h-5 bg-[#080A0D] rounded relative overflow-hidden flex border border-[#1E2631]">
                    {drvStints.map((st) => {
                      const left = ((st.lap_start - 1) / maxLap) * 100;
                      const width = (st.stint_length / maxLap) * 100;
                      const col = COMPOUND_COLORS[st.compound] || COMPOUND_COLORS.UNKNOWN;
                      return (
                        <div
                          key={st.stint}
                          title={`${st.compound} L${st.lap_start}-${st.lap_end} (${st.stint_length}L, adj deg ${st.deg_fuel_adjusted_ms_per_lap ?? "--"} ms/L)`}
                          className="h-full flex items-center justify-center text-[9px] font-mono-num font-bold text-[#080A0D] border-r border-[#080A0D]"
                          style={{
                            position: "absolute",
                            left: `${left}%`,
                            width: `${width}%`,
                            backgroundColor: col,
                            opacity: 0.88,
                          }}
                        >
                          {st.stint_length >= 5 ? `${st.compound[0]}${st.stint_length}` : ""}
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
        <div className="xl:col-span-5 apex-panel p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="apex-label">STINT PACE FORECASTER (80% INTERVAL)</span>
            <StatusBadge status="PREDICTED" />
          </div>
          <div className="grid grid-cols-3 gap-2 text-xs">
            <div>
              <label className="apex-label block mb-1">Compound</label>
              <select value={fCompound} onChange={(e) => setFCompound(e.target.value)} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num">
                <option value="SOFT">SOFT</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="HARD">HARD</option>
              </select>
            </div>
            <div>
              <label className="apex-label block mb-1">Tyre Age (L)</label>
              <input type="number" min={0} max={55} value={fAge} onChange={(e) => setFAge(Number(e.target.value))} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num" />
            </div>
            <div>
              <label className="apex-label block mb-1">Base Pace (ms)</label>
              <input type="number" step={500} value={fBaseMs} onChange={(e) => setFBaseMs(Number(e.target.value))} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num" />
            </div>
          </div>

          {forecast && (
            <>
              <div className="grid grid-cols-2 gap-2 text-xs font-mono-num">
                <div className="apex-well p-2">
                  <div className="apex-label">FUEL-ADJ DEG P50</div>
                  <div className="text-sm font-bold text-[#00D2BE] mt-0.5">+{forecast.deg_fuel_adjusted_p50_ms} ms/L</div>
                </div>
                <div className="apex-well p-2">
                  <div className="apex-label">COMPETITIVE LAPS LEFT</div>
                  <div className="text-sm font-bold text-[#F59E0B] mt-0.5">{forecast.remaining_competitive_laps_est} laps</div>
                </div>
              </div>
              <svg viewBox="0 0 420 175" className="w-full h-auto apex-well p-1">
                {(() => {
                  const traj: any[] = forecast.trajectory || [];
                  if (traj.length === 0) return null;
                  const minY = Math.min(...traj.map((t) => t.ci_low_ms));
                  const maxY = Math.max(...traj.map((t) => t.ci_high_ms));
                  const xOf = (i: number) => 36 + (i / Math.max(1, traj.length - 1)) * 368;
                  const yOf = (v: number) => 150 - ((v - minY) / (maxY - minY || 1)) * 125;
                  const bandPts = [
                    ...traj.map((t, i) => `${xOf(i)},${yOf(t.ci_high_ms)}`),
                    ...traj.slice().reverse().map((t, ri) => `${xOf(traj.length - 1 - ri)},${yOf(t.ci_low_ms)}`),
                  ].join(" ");
                  const linePts = traj.map((t, i) => `${xOf(i)},${yOf(t.predicted_ms)}`).join(" ");
                  return (
                    <>
                      <polygon points={bandPts} fill="#00D2BE" fillOpacity="0.16" />
                      <polyline fill="none" stroke="#00D2BE" strokeWidth="2" points={linePts} />
                      <text x="8" y="25" fontSize="9" fill="#64748B" fontFamily="JetBrains Mono">{(maxY / 1000).toFixed(1)}s</text>
                      <text x="8" y="152" fontSize="9" fill="#64748B" fontFamily="JetBrains Mono">{(minY / 1000).toFixed(1)}s</text>
                    </>
                  );
                })()}
              </svg>
              <div className="text-[11px] text-[#64748B] font-mono-num">
                Provenance: {forecast.provenance} ({forecast.empirical_stints_used} historical stints)
              </div>
            </>
          )}
        </div>
      </div>
    </div>
  );
};
