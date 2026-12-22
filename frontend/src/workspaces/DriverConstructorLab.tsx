import React, { useEffect, useState } from "react";
import { apiGet } from "../api/client";
import { DriverRadar } from "../components/DriverRadar";
import { useApex } from "../state/ApexContext";
import type { DriverProfile } from "../types/apex";

export const DriverConstructorLab: React.FC = () => {
  const { season } = useApex();
  const [drivers, setDrivers] = useState<DriverProfile[]>([]);
  const [constructors, setConstructors] = useState<any[]>([]);
  const [reliability, setReliability] = useState<any[]>([]);
  const [selectedDrivers, setSelectedDrivers] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const ctrl = new AbortController();
    const sParam = season != null ? `?season=${season}` : "";
    setError(null);
    Promise.all([
      apiGet(`/drivers${sParam}`, ctrl.signal),
      apiGet(`/constructors${sParam}`, ctrl.signal),
      apiGet(`/constructors/reliability${sParam}`, ctrl.signal),
    ])
      .then(([dRes, cRes, rRes]) => {
        const list: DriverProfile[] = dRes.drivers || [];
        setDrivers(list);
        setSelectedDrivers(list.slice(0, 2).map((d) => d.driver_code));
        setConstructors(cRes.constructors || []);
        setReliability(rRes.constructors || []);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setDrivers([]);
          setSelectedDrivers([]);
          setConstructors([]);
          setReliability([]);
          setError(e?.message || "Failed to load driver and constructor analytics");
        }
      });
    return () => ctrl.abort();
  }, [season]);

  const compared = drivers.filter((d) => selectedDrivers.includes(d.driver_code));

  const toggleDriver = (code: string) => {
    setSelectedDrivers((prev) =>
      prev.includes(code)
        ? prev.filter((c) => c !== code)
        : prev.length < 3
          ? [...prev, code]
          : [prev[1], prev[2], code]
    );
  };

  return (
    <div className="space-y-5">
      <div className="apex-panel p-4">
        <span className="apex-label">MULTIDIMENSIONAL DRIVER DNA & TEAMMATE RESIDUALS</span>
        <h1 className="text-base font-semibold text-[#EDF2F7]">
          Driver Performance DNA & Constructor Weakness Explorer ({season || "All Seasons"})
        </h1>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#EF4444]/40 text-xs text-[#F87171]">{error}</div>
      )}

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Driver DNA Radar & Selector */}
        <div className="xl:col-span-5 apex-panel p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="apex-label">DRIVER DNA FINGERPRINT (UP TO 3)</span>
            <span className="text-[11px] font-mono-num text-[#64748B]">± uncertainty radius</span>
          </div>
          <DriverRadar drivers={compared} />
          <div className="flex flex-wrap gap-1.5 pt-2 border-t border-[#1E2631]">
            {drivers.slice(0, 22).map((d) => {
              const active = selectedDrivers.includes(d.driver_code);
              return (
                <button
                  key={`${d.season}-${d.driver_code}`}
                  onClick={() => toggleDriver(d.driver_code)}
                  className={`px-2 py-0.5 rounded text-[11px] font-mono-num border ${
                    active ? "bg-[#00D2BE]/15 border-[#00D2BE]/50 text-[#00D2BE]" : "bg-[#141920] border-[#1E2631] text-[#94A3B8]"
                  }`}
                >
                  {d.driver_code}
                </button>
              );
            })}
          </div>
        </div>

        {/* Driver Metrics Table */}
        <div className="xl:col-span-7 apex-panel overflow-hidden">
          <div className="px-4 py-2.5 border-b border-[#1E2631]">
            <span className="apex-label">EVIDENCE-WEIGHTED DRIVER PROFILES (N={drivers.length})</span>
          </div>
          <div className="max-h-[400px] overflow-y-auto apex-scrollbar">
            <table className="w-full text-xs">
              <thead className="bg-[#080A0D] text-[10px] font-mono-num text-[#64748B] uppercase">
                <tr>
                  <th className="px-3 py-2 text-left">Driver</th>
                  <th className="px-3 py-2 text-left">Constructor</th>
                  <th className="px-3 py-2 text-right">Race Z</th>
                  <th className="px-3 py-2 text-right">Quali Z</th>
                  <th className="px-3 py-2 text-right">Consist</th>
                  <th className="px-3 py-2 text-right">Conv Rate</th>
                  <th className="px-3 py-2 text-right">Defence</th>
                  <th className="px-3 py-2 text-right">Laps (±Unc)</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E2631]/60 font-mono-num">
                {drivers.map((d) => (
                  <tr
                    key={`${d.season}-${d.driver_code}`}
                    onClick={() => toggleDriver(d.driver_code)}
                    className="cursor-pointer hover:bg-[#141920]"
                  >
                    <td className="px-3 py-2 font-semibold text-[#00D2BE]">{d.driver_code}</td>
                    <td className="px-3 py-2 text-[#94A3B8]">{d.constructor_id}</td>
                    <td className={`px-3 py-2 text-right ${(d.race_pace_z ?? 0) >= 0 ? "text-[#10B981]" : "text-[#F59E0B]"}`}>
                      {d.race_pace_z != null ? `${d.race_pace_z >= 0 ? "+" : ""}${d.race_pace_z.toFixed(2)}` : "--"}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {d.qualifying_pace_z != null ? `${d.qualifying_pace_z >= 0 ? "+" : ""}${d.qualifying_pace_z.toFixed(2)}` : "--"}
                    </td>
                    <td className="px-3 py-2 text-right">{d.consistency_score != null ? `${(d.consistency_score * 100).toFixed(0)}%` : "--"}</td>
                    <td className="px-3 py-2 text-right">{d.opportunity_conversion_rate != null ? `${(d.opportunity_conversion_rate * 100).toFixed(0)}%` : "--"}</td>
                    <td className="px-3 py-2 text-right">{d.defensive_retention_rate != null ? `${(d.defensive_retention_rate * 100).toFixed(0)}%` : "--"}</td>
                    <td className="px-3 py-2 text-right text-[#64748B]">
                      {d.sample_laps ?? 0} (±{d.uncertainty_radius != null ? d.uncertainty_radius.toFixed(2) : "--"})
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </div>

      {/* Constructor Weakness Explorer */}
      <div className="apex-panel p-4 space-y-3">
        <div>
          <span className="apex-label">CONSTRUCTOR WEAKNESS EXPLORER</span>
          <h2 className="text-sm font-semibold text-[#EDF2F7]">Statistically Flagged Constructor Patterns & Alternative Explanations</h2>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
          {constructors.map((c) => (
            <div key={c.constructor_id} className="apex-well p-3.5 space-y-2">
              <div className="flex items-center justify-between">
                <span className="font-semibold text-sm text-[#EDF2F7]">{c.constructor_name}</span>
                <span className="font-mono-num text-xs text-[#00D2BE]">{c.total_points} pts · {c.race_entries} starts</span>
              </div>
              <div className="grid grid-cols-4 gap-2 text-[11px] font-mono-num text-[#94A3B8]">
                <div>Avg Grid: <strong className="text-[#EDF2F7]">P{c.avg_grid ?? "--"}</strong></div>
                <div>Avg Fin: <strong className="text-[#EDF2F7]">P{c.avg_finish ?? "--"}</strong></div>
                <div>DNF: <strong className="text-[#F59E0B]">{(c.dnf_rate * 100).toFixed(1)}%</strong></div>
                <div>Pit Med: <strong className="text-[#EDF2F7]">{c.median_pit_lane_s ? `${c.median_pit_lane_s}s` : "--"}</strong></div>
              </div>
              {c.identified_weaknesses.length > 0 ? (
                <div className="space-y-1.5 pt-1">
                  {c.identified_weaknesses.map((w: any, wi: number) => (
                    <div key={wi} className="bg-[#0E1217] border border-[#F59E0B]/30 rounded p-2 text-[11px]">
                      <div className="font-mono-num text-[#F59E0B] font-semibold">{w.area} (n={w.sample_size})</div>
                      <div className="text-[#EDF2F7] mt-0.5">{w.metric}</div>
                      <div className="text-[#64748B] mt-0.5">Alt. explanation: {w.alternative_explanation}</div>
                    </div>
                  ))}
                </div>
              ) : (
                <div className="text-[11px] text-[#10B981]">No statistically flagged recurring weakness above threshold.</div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Reliability & PU Component Allocation Intelligence */}
      {reliability.length > 0 && (
        <div className="apex-panel overflow-hidden">
          <div className="px-4 py-2.5 border-b border-[#1E2631] flex items-center justify-between">
            <span className="apex-label">RELIABILITY & POWER-UNIT COMPONENT ALLOCATION STRESS</span>
            <span className="text-[11px] font-mono-num text-[#64748B]">Mechanical vs Collision DNF Separation</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono-num">
              <thead className="bg-[#080A0D] text-[10px] text-[#64748B] uppercase">
                <tr>
                  <th className="px-3 py-2 text-left">Constructor</th>
                  <th className="px-3 py-2 text-right">Starts</th>
                  <th className="px-3 py-2 text-right">Finish Rate</th>
                  <th className="px-3 py-2 text-right">Mech DNFs</th>
                  <th className="px-3 py-2 text-right">Mech Rate</th>
                  <th className="px-3 py-2 text-right">PU Stress Index</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E2631]/60">
                {reliability.slice(0, 12).map((r: any) => (
                  <tr key={`${r.season || "all"}-${r.constructor_id}`} className="hover:bg-[#141920]">
                    <td className="px-3 py-1.5 font-semibold text-[#EDF2F7]">{r.constructor_name}</td>
                    <td className="px-3 py-1.5 text-right">{r.car_starts}</td>
                    <td className="px-3 py-1.5 text-right text-[#10B981]">{(r.finish_rate * 100).toFixed(1)}%</td>
                    <td className="px-3 py-1.5 text-right text-[#F59E0B]">{r.mechanical_dnfs}</td>
                    <td className="px-3 py-1.5 text-right">{(r.mechanical_dnf_rate * 100).toFixed(1)}%</td>
                    <td className="px-3 py-1.5 text-right text-[#00D2BE]">{r.estimated_pu_stress_index}x</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
