import React, { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiGet } from "../api/client";
import { DriverRadar } from "../components/DriverRadar";
import { useApex } from "../state/ApexContext";
import type { DriverProfile } from "../types/apex";

const PILL_PREVIEW_LIMIT = 22;

const DNA_FIELDS: Array<{ key: keyof DriverProfile; label: string; kind: "pct" | "z" }> = [
  { key: "race_pace_z", label: "Race Pace Z", kind: "z" },
  { key: "consistency_score", label: "Consistency", kind: "pct" },
  { key: "braking_score", label: "Braking", kind: "pct" },
  { key: "high_speed_corner_score", label: "High-Speed", kind: "pct" },
  { key: "low_speed_corner_score", label: "Low-Speed", kind: "pct" },
  { key: "traction_exit_score", label: "Traction/Exit", kind: "pct" },
  { key: "traffic_management_score", label: "Traffic Mgmt", kind: "pct" },
  { key: "tyre_management_score", label: "Tyre Mgmt", kind: "pct" },
];

const TELEMETRY_DNA_KEYS: Array<keyof DriverProfile> = [
  "braking_score",
  "high_speed_corner_score",
  "low_speed_corner_score",
  "traction_exit_score",
  "traffic_management_score",
  "tyre_management_score",
];

function isFiniteNum(v: unknown): v is number {
  return typeof v === "number" && Number.isFinite(v);
}

function driverSelectionKey(d: DriverProfile): string {
  return `${d.season ?? "all"}-${d.driver_code}-${d.constructor_id ?? "unk"}`;
}

function hasTelemetryDna(d: DriverProfile): boolean {
  return TELEMETRY_DNA_KEYS.some((k) => isFiniteNum(d[k]));
}

function formatDnaValue(v: unknown, kind: "pct" | "z"): string {
  if (!isFiniteNum(v)) return "N/A";
  if (kind === "z") return `${v >= 0 ? "+" : ""}${v.toFixed(2)}`;
  return `${(v * 100).toFixed(0)}%`;
}

export const DriverConstructorLab: React.FC<{ initialTab?: "drivers" | "constructors" }> = ({
  initialTab = "drivers",
}) => {
  const { season } = useApex();
  const nav = useNavigate();
  const [activeTab, setActiveTab] = useState<"drivers" | "constructors">(initialTab);
  const [drivers, setDrivers] = useState<DriverProfile[]>([]);
  const [constructors, setConstructors] = useState<any[]>([]);
  const [reliability, setReliability] = useState<any[]>([]);
  const [selectedDriverKeys, setSelectedDriverKeys] = useState<string[]>([]);
  const [driverFilter, setDriverFilter] = useState("");
  const [showAllPills, setShowAllPills] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [retrySeq, setRetrySeq] = useState(0);

  useEffect(() => {
    setActiveTab(initialTab);
  }, [initialTab]);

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
        if (ctrl.signal.aborted) return;
        const list: DriverProfile[] = dRes.drivers || [];
        setDrivers(list);
        setSelectedDriverKeys(list.slice(0, 2).map(driverSelectionKey));
        setConstructors(cRes.constructors || []);
        setReliability(rRes.constructors || []);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setDrivers([]);
          setSelectedDriverKeys([]);
          setConstructors([]);
          setReliability([]);
          setError(e?.message || "Failed to load driver and constructor analytics");
        }
      });
    return () => ctrl.abort();
  }, [season, retrySeq]);

  const compared = useMemo(
    () => drivers.filter((d) => selectedDriverKeys.includes(driverSelectionKey(d))),
    [drivers, selectedDriverKeys]
  );

  const comparedWithDna = useMemo(() => compared.filter(hasTelemetryDna), [compared]);

  const filteredDrivers = useMemo(() => {
    const q = driverFilter.trim().toLowerCase();
    if (!q) return drivers;
    return drivers.filter((d) =>
      `${d.driver_code} ${d.driver_name || ""} ${d.constructor_id || ""} ${d.season ?? ""}`.toLowerCase().includes(q)
    );
  }, [drivers, driverFilter]);

  const visiblePillDrivers = showAllPills ? filteredDrivers : filteredDrivers.slice(0, PILL_PREVIEW_LIMIT);

  const toggleDriver = (key: string) => {
    setSelectedDriverKeys((prev) =>
      prev.includes(key)
        ? prev.filter((k) => k !== key)
        : prev.length < 3
          ? [...prev, key]
          : [prev[1], prev[2], key]
    );
  };

  const switchTab = (next: "drivers" | "constructors") => {
    setActiveTab(next);
    nav(next === "constructors" ? "/constructors" : "/drivers");
  };

  return (
    <div className="space-y-5">
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label">
            {activeTab === "constructors"
              ? "CONSTRUCTOR WEAKNESS PATTERNS & RELIABILITY STRESS"
              : "MULTIDIMENSIONAL DRIVER DNA & TEAMMATE RESIDUALS"}
          </span>
          <h1 className="text-base font-semibold text-[#EDF2F7]">
            {activeTab === "constructors"
              ? `Constructor Weakness Explorer (${season || "All Seasons"})`
              : `Driver Performance DNA & Constructor Explorer (${season || "All Seasons"})`}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 bg-[#080A0D] p-1 rounded border border-[#1E2631]">
          <button
            type="button"
            onClick={() => switchTab("drivers")}
            aria-pressed={activeTab === "drivers"}
            className={`px-3 py-1 rounded text-xs font-medium ${
              activeTab === "drivers" ? "bg-[#00D2BE]/15 text-[#00D2BE]" : "text-[#94A3B8] hover:text-[#EDF2F7]"
            }`}
          >
            Drivers ({drivers.length})
          </button>
          <button
            type="button"
            onClick={() => switchTab("constructors")}
            aria-pressed={activeTab === "constructors"}
            className={`px-3 py-1 rounded text-xs font-medium ${
              activeTab === "constructors" ? "bg-[#00D2BE]/15 text-[#00D2BE]" : "text-[#94A3B8] hover:text-[#EDF2F7]"
            }`}
          >
            Constructors ({constructors.length})
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="apex-panel p-3 border-[#EF4444]/40 flex flex-wrap items-center justify-between gap-2 text-xs text-[#F87171]">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setRetrySeq((n) => n + 1)}
            className="px-2.5 py-1 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[#EDF2F7]"
          >
            Retry
          </button>
        </div>
      )}

      {activeTab === "drivers" && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          {/* Driver DNA Radar & Selector */}
          <div className="xl:col-span-5 apex-panel p-4 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="apex-label">DRIVER DNA FINGERPRINT (UP TO 3)</span>
              <span className="text-[11px] font-mono-num text-[#64748B]">± uncertainty radius</span>
            </div>

            {compared.length === 0 ? (
              <div className="apex-well p-6 text-center text-xs text-[#94A3B8]">
                Select up to 3 drivers below to compare telemetry DNA scores.
              </div>
            ) : comparedWithDna.length === 0 ? (
              <div className="apex-well p-5 text-center space-y-1.5">
                <div className="font-mono-num text-xs font-semibold text-[#F59E0B]">N/A · Requires telemetry</div>
                <div className="text-[11px] text-[#94A3B8]">
                  Detailed DNA metrics are unavailable for{" "}
                  {compared.map((d) => `${d.driver_code}${season == null ? ` '${String(d.season ?? "").slice(-2)}` : ""}`).join(", ")}.
                  Select a telemetry-processed season to plot driver radar fingerprints.
                </div>
              </div>
            ) : (
              <>
                <DriverRadar drivers={comparedWithDna} />
                {comparedWithDna.length < compared.length && (
                  <div className="text-[11px] text-[#F59E0B] font-mono-num text-center">
                    Omitted drivers without telemetry DNA:{" "}
                    {compared
                      .filter((d) => !hasTelemetryDna(d))
                      .map((d) => d.driver_code)
                      .join(", ")}{" "}
                    (N/A · Requires telemetry)
                  </div>
                )}
              </>
            )}

            {compared.length > 0 && (
              <div className="border-t border-[#1E2631] pt-2.5 space-y-1.5">
                <div className="apex-label">DNA CHANNEL AVAILABILITY</div>
                <div className="overflow-x-auto">
                  <table className="w-full text-[11px] font-mono-num">
                    <thead className="text-[10px] text-[#64748B] uppercase">
                      <tr>
                        <th className="py-1 pr-2 text-left">Metric</th>
                        {compared.map((d, i) => (
                          <th key={`${driverSelectionKey(d)}-${i}`} className="py-1 px-1 text-right text-[#00D2BE]">
                            {d.driver_code}
                            {season == null && d.season != null ? ` '${String(d.season).slice(-2)}` : ""}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#1E2631]/40">
                      {DNA_FIELDS.map((field) => (
                        <tr key={field.key}>
                          <td className="py-1 pr-2 text-[#94A3B8]">{field.label}</td>
                          {compared.map((d, i) => {
                            const val = d[field.key];
                            const avail = isFiniteNum(val);
                            return (
                              <td
                                key={`${driverSelectionKey(d)}-${field.key}-${i}`}
                                title={avail ? undefined : "Requires telemetry"}
                                className={`py-1 px-1 text-right ${avail ? "text-[#EDF2F7]" : "text-[#64748B]"}`}
                              >
                                {avail ? formatDnaValue(val, field.kind) : "N/A"}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            <div className="pt-2 border-t border-[#1E2631] space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <input
                  type="text"
                  value={driverFilter}
                  onChange={(e) => {
                    setDriverFilter(e.target.value);
                    setShowAllPills(false);
                  }}
                  aria-label="Filter drivers"
                  placeholder="Filter driver code, team, season..."
                  className="min-w-0 flex-1 bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 text-[11px] font-mono-num text-[#EDF2F7] outline-none focus:border-[#00D2BE]"
                />
                <span className="text-[10px] font-mono-num text-[#64748B] shrink-0">
                  Showing {visiblePillDrivers.length} of {filteredDrivers.length}
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {visiblePillDrivers.map((d, idx) => {
                  const selKey = driverSelectionKey(d);
                  const active = selectedDriverKeys.includes(selKey);
                  return (
                    <button
                      key={`${selKey}-${idx}`}
                      type="button"
                      aria-pressed={active}
                      onClick={() => toggleDriver(selKey)}
                      className={`px-2 py-0.5 rounded text-[11px] font-mono-num border ${
                        active ? "bg-[#00D2BE]/15 border-[#00D2BE]/50 text-[#00D2BE]" : "bg-[#141920] border-[#1E2631] text-[#94A3B8]"
                      }`}
                    >
                      {d.driver_code}
                      {season == null && d.season != null ? ` '${String(d.season).slice(-2)}` : ""}
                    </button>
                  );
                })}
                {filteredDrivers.length > PILL_PREVIEW_LIMIT && (
                  <button
                    type="button"
                    onClick={() => setShowAllPills((v) => !v)}
                    className="px-2 py-0.5 rounded text-[11px] font-mono-num border border-[#2C3746] bg-[#080A0D] text-[#00D2BE] hover:border-[#00D2BE]"
                  >
                    {showAllPills ? "Show less" : `+${filteredDrivers.length - PILL_PREVIEW_LIMIT} more`}
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Driver Metrics Table */}
          <div className="xl:col-span-7 apex-panel overflow-hidden">
            <div className="px-4 py-2.5 border-b border-[#1E2631]">
              <span className="apex-label">EVIDENCE-WEIGHTED DRIVER PROFILES (N={drivers.length})</span>
            </div>
            <div className="max-h-[480px] overflow-auto apex-scrollbar">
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
                  {drivers.map((d, idx) => {
                    const selKey = driverSelectionKey(d);
                    const active = selectedDriverKeys.includes(selKey);
                    const raceZ = isFiniteNum(d.race_pace_z) ? d.race_pace_z : null;
                    const qualiZ = isFiniteNum(d.qualifying_pace_z) ? d.qualifying_pace_z : null;
                    const consist = isFiniteNum(d.consistency_score) ? d.consistency_score : null;
                    const conv = isFiniteNum(d.opportunity_conversion_rate) ? d.opportunity_conversion_rate : null;
                    const def = isFiniteNum(d.defensive_retention_rate) ? d.defensive_retention_rate : null;
                    const unc = isFiniteNum(d.uncertainty_radius) ? d.uncertainty_radius : null;
                    return (
                      <tr
                        key={`${selKey}-${idx}`}
                        tabIndex={0}
                        aria-selected={active}
                        onClick={() => toggleDriver(selKey)}
                        onKeyDown={(e) => {
                          if (e.key === "Enter" || e.key === " ") {
                            e.preventDefault();
                            toggleDriver(selKey);
                          }
                        }}
                        className={`cursor-pointer hover:bg-[#141920] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[#00D2BE] ${
                          active ? "bg-[#00D2BE]/10" : ""
                        }`}
                      >
                        <td className="px-3 py-2 font-semibold text-[#00D2BE] whitespace-nowrap">
                          {d.driver_code}
                          {season == null && d.season != null ? ` '${String(d.season).slice(-2)}` : ""}
                        </td>
                        <td className="px-3 py-2 text-[#94A3B8]">{d.constructor_id}</td>
                        <td
                          title={raceZ == null ? "Requires telemetry" : undefined}
                          className={`px-3 py-2 text-right ${
                            raceZ == null ? "text-[#64748B]" : raceZ >= 0 ? "text-[#10B981]" : "text-[#F59E0B]"
                          }`}
                        >
                          {raceZ != null ? `${raceZ >= 0 ? "+" : ""}${raceZ.toFixed(2)}` : "N/A"}
                        </td>
                        <td className="px-3 py-2 text-right">
                          {qualiZ != null ? `${qualiZ >= 0 ? "+" : ""}${qualiZ.toFixed(2)}` : "N/A"}
                        </td>
                        <td title={consist == null ? "Requires telemetry" : undefined} className="px-3 py-2 text-right">
                          {consist != null ? `${(consist * 100).toFixed(0)}%` : "N/A"}
                        </td>
                        <td className="px-3 py-2 text-right">{conv != null ? `${(conv * 100).toFixed(0)}%` : "N/A"}</td>
                        <td className="px-3 py-2 text-right">{def != null ? `${(def * 100).toFixed(0)}%` : "N/A"}</td>
                        <td className="px-3 py-2 text-right text-[#64748B]">
                          {d.sample_laps ?? 0} (±{unc != null ? unc.toFixed(2) : "N/A"})
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* Constructor Weakness Explorer */}
      {activeTab === "constructors" && (
        <div className="apex-panel p-4 space-y-3">
          <div>
            <span className="apex-label">CONSTRUCTOR WEAKNESS EXPLORER</span>
            <h2 className="text-sm font-semibold text-[#EDF2F7]">Statistically Flagged Constructor Patterns & Alternative Explanations</h2>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {constructors.map((c, idx) => (
              <div key={`${c.constructor_id}-${idx}`} className="apex-well p-3.5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-1">
                  <span className="font-semibold text-sm text-[#EDF2F7]">{c.constructor_name}</span>
                  <span className="font-mono-num text-xs text-[#00D2BE]">{c.total_points} pts · {c.race_entries} starts</span>
                </div>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] font-mono-num text-[#94A3B8]">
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
      )}

      {/* Reliability & PU Component Allocation Intelligence */}
      {activeTab === "constructors" && reliability.length > 0 && (
        <div className="apex-panel overflow-hidden">
          <div className="px-4 py-2.5 border-b border-[#1E2631] flex flex-wrap items-center justify-between gap-2">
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
                {reliability.slice(0, 12).map((r: any, idx: number) => (
                  <tr key={`${r.season || "all"}-${r.constructor_id}-${idx}`} className="hover:bg-[#141920]">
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
