import React, { useEffect, useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiGet } from "../api/client";
import { DriverRadar } from "../components/DriverRadar";
import { InfoTooltip, MetricLabel } from "../components/InfoTooltip";
import { useApex } from "../state/ApexContext";
import type { DriverProfile } from "../types/apex";
import { getTeamColor } from "../utils/teamColors";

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
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3 apex-enter">
        <div>
          <span className="apex-label">
            {activeTab === "constructors"
              ? "CONSTRUCTOR WEAKNESS PATTERNS & RELIABILITY STRESS"
              : "MULTIDIMENSIONAL DRIVER DNA & TEAMMATE RESIDUALS"}
          </span>
          <h1 className="text-base font-semibold text-[#FAFAFA]">
            {activeTab === "constructors"
              ? `Constructor Weakness Explorer (${season || "All Seasons"})`
              : `Driver Performance DNA & Constructor Explorer (${season || "All Seasons"})`}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 bg-[#09090B] p-1 rounded border border-[#26262E]">
          <button
            type="button"
            onClick={() => switchTab("drivers")}
            aria-pressed={activeTab === "drivers"}
            className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
              activeTab === "drivers"
                ? "bg-[#E10600] text-white"
                : "text-[#A1A1AA] hover:text-[#FAFAFA]"
            }`}
          >
            Drivers ({drivers.length})
          </button>
          <button
            type="button"
            onClick={() => switchTab("constructors")}
            aria-pressed={activeTab === "constructors"}
            className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
              activeTab === "constructors"
                ? "bg-[#E10600] text-white"
                : "text-[#A1A1AA] hover:text-[#FAFAFA]"
            }`}
          >
            Constructors ({constructors.length})
          </button>
        </div>
      </div>

      {error && (
        <div role="alert" className="apex-panel p-3 border-[#FF3333]/40 flex flex-wrap items-center justify-between gap-2 text-xs text-[#FF3333]">
          <span>{error}</span>
          <button
            type="button"
            onClick={() => setRetrySeq((n) => n + 1)}
            className="px-2.5 py-1 rounded bg-[#141418] border border-[#26262E] hover:border-[#E10600] text-[#FAFAFA]"
          >
            Retry
          </button>
        </div>
      )}

      {activeTab === "drivers" && (
        <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
          {/* Driver DNA Radar & Selector */}
          <div className="xl:col-span-5 apex-panel p-4 space-y-3 apex-enter apex-enter-next">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <MetricLabel
                label="DRIVER DNA FINGERPRINT (UP TO 3)"
                title="Driver DNA Fingerprint"
                tip="8-axis normalized telemetry fingerprint colored by constructor livery. Only drivers with processed high-frequency telemetry render on the radar."
              />
              <InfoTooltip
                title="Uncertainty Radius"
                content="Radial sample dispersion (1 / sqrt(n)) across recorded laps. More telemetry laps shrink the estimation uncertainty."
              >
                <span className="text-[11px] font-mono-num text-[#71717A] cursor-help underline decoration-dotted decoration-[#71717A]/60 underline-offset-2">
                  ± uncertainty radius
                </span>
              </InfoTooltip>
            </div>

            {compared.length === 0 ? (
              <div className="apex-well p-6 text-center text-xs text-[#A1A1AA]">
                Select up to 3 drivers below to compare telemetry DNA scores.
              </div>
            ) : comparedWithDna.length === 0 ? (
              <div className="apex-well p-5 text-center space-y-1.5">
                <div className="font-mono-num text-xs font-semibold text-[#F5C518]">N/A · Requires telemetry</div>
                <div className="text-[11px] text-[#A1A1AA]">
                  Detailed DNA metrics are unavailable for{" "}
                  {compared.map((d) => `${d.driver_code}${season == null ? ` '${String(d.season ?? "").slice(-2)}` : ""}`).join(", ")}.
                  Select a telemetry-processed season to plot driver radar fingerprints.
                </div>
              </div>
            ) : (
              <>
                <DriverRadar drivers={comparedWithDna} />
                {comparedWithDna.length < compared.length && (
                  <div className="text-[11px] text-[#F5C518] font-mono-num text-center">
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
              <div className="border-t border-[#26262E] pt-2.5 space-y-1.5">
                <MetricLabel
                  label="DNA CHANNEL AVAILABILITY"
                  tip="Exact numeric values backing the radar axes. Telemetry-only channels explicitly report N/A until high-rate telemetry is ingested."
                />
                <div className="overflow-x-auto">
                  <table className="w-full text-[11px] font-mono-num">
                    <thead className="text-[10px] text-[#71717A] uppercase">
                      <tr>
                        <th className="py-1 pr-2 text-left">Metric</th>
                        {compared.map((d, i) => (
                          <th
                            key={`${driverSelectionKey(d)}-${i}`}
                            className="py-1 px-1 text-right font-semibold"
                            style={{ color: getTeamColor(d.constructor_id, d.driver_code) }}
                          >
                            {d.driver_code}
                            {season == null && d.season != null ? ` '${String(d.season).slice(-2)}` : ""}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[#26262E]/70">
                      {DNA_FIELDS.map((field) => (
                        <tr key={field.key}>
                          <td className="py-1 pr-2 text-[#A1A1AA]">{field.label}</td>
                          {compared.map((d, i) => {
                            const val = d[field.key];
                            const avail = isFiniteNum(val);
                            return (
                              <td
                                key={`${driverSelectionKey(d)}-${field.key}-${i}`}
                                title={avail ? undefined : "Requires telemetry"}
                                className={`py-1 px-1 text-right ${avail ? "text-[#FAFAFA]" : "text-[#71717A]"}`}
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

            <div className="pt-2 border-t border-[#26262E] space-y-2">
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
                  className="min-w-0 flex-1 bg-[#09090B] border border-[#26262E] rounded px-2 py-1 text-[11px] font-mono-num text-[#FAFAFA] outline-none focus:border-[#E10600]"
                />
                <span className="text-[10px] font-mono-num text-[#71717A] shrink-0">
                  Showing {visiblePillDrivers.length} of {filteredDrivers.length}
                </span>
              </div>
              <div className="flex flex-wrap gap-1.5">
                {visiblePillDrivers.map((d, idx) => {
                  const selKey = driverSelectionKey(d);
                  const active = selectedDriverKeys.includes(selKey);
                  const stripe = getTeamColor(d.constructor_id, d.driver_code);
                  return (
                    <button
                      key={`${selKey}-${idx}`}
                      type="button"
                      aria-pressed={active}
                      onClick={() => toggleDriver(selKey)}
                      style={{ borderLeft: `3px solid ${stripe}` }}
                      className={`px-2 py-0.5 rounded text-[11px] font-mono-num border transition-colors ${
                        active
                          ? "bg-[#E10600]/15 border-[#E10600]/60 text-[#FAFAFA]"
                          : "bg-[#141418] border-[#26262E] text-[#A1A1AA] hover:border-[#3F3F46]"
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
                    className="px-2 py-0.5 rounded text-[11px] font-mono-num border border-[#26262E] bg-[#09090B] text-[#E10600] hover:border-[#E10600]"
                  >
                    {showAllPills ? "Show less" : `+${filteredDrivers.length - PILL_PREVIEW_LIMIT} more`}
                  </button>
                )}
              </div>
            </div>
          </div>

          {/* Driver Metrics Table */}
          <div className="xl:col-span-7 apex-panel overflow-hidden apex-enter apex-enter-next">
            <div className="px-4 py-2.5 border-b border-[#26262E] flex items-center justify-between">
              <MetricLabel
                label={`EVIDENCE-WEIGHTED DRIVER PROFILES (N=${drivers.length})`}
                title="Evidence-Weighted Driver Profiles"
                tip="Click up to 3 drivers to pin them to the DNA Fingerprint Radar. Metrics marked N/A require telemetry ingestion for that season."
              />
            </div>
            <div className="max-h-[480px] overflow-auto apex-scrollbar">
              <table className="w-full text-xs">
                <thead className="sticky top-0 z-10 bg-[#09090B] text-[10px] font-mono-num text-[#71717A] uppercase border-b border-[#26262E]">
                  <tr>
                    <th className="px-3 py-2 text-left">Driver</th>
                    <th className="px-3 py-2 text-left">Constructor</th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Race Z" tip="Normalized race pace z-score vs field/teammate baseline (+ = faster pace)." />
                    </th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Quali Z" tip="Normalized single-lap qualifying z-score relative to grid peers." />
                    </th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Consist" tip="Lap-time repeatability score (requires telemetry-processed green-flag laps)." />
                    </th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Conv Rate" tip="Fraction of close attacking encounters converted into completed on-track overtakes." />
                    </th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Defence" tip="Fraction of defended track-position encounters successfully held." />
                    </th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Laps (±Unc)" tip="Representative sample lap count and ± standard-error uncertainty radius." />
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#26262E] font-mono-num">
                  {drivers.map((d, idx) => {
                    const selKey = driverSelectionKey(d);
                    const active = selectedDriverKeys.includes(selKey);
                    const stripe = getTeamColor(d.constructor_id, d.driver_code);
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
                        className={`cursor-pointer hover:bg-[#1A1A20] focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[#E10600] ${
                          active ? "bg-[#E10600]/10" : ""
                        }`}
                      >
                        <td
                          className="px-3 py-2 font-semibold text-[#FAFAFA] whitespace-nowrap"
                          style={{ borderLeft: `3px solid ${stripe}` }}
                        >
                          {d.driver_code}
                          {season == null && d.season != null ? ` '${String(d.season).slice(-2)}` : ""}
                        </td>
                        <td className="px-3 py-2 text-[#A1A1AA]">{d.constructor_id}</td>
                        <td
                          title={raceZ == null ? "Requires telemetry" : undefined}
                          className={`px-3 py-2 text-right ${
                            raceZ == null ? "text-[#71717A]" : raceZ >= 0 ? "text-[#00D67D]" : "text-[#F5C518]"
                          }`}
                        >
                          {raceZ != null ? `${raceZ >= 0 ? "+" : ""}${raceZ.toFixed(2)}` : "N/A"}
                        </td>
                        <td className="px-3 py-2 text-right text-[#D4D4D8]">
                          {qualiZ != null ? `${qualiZ >= 0 ? "+" : ""}${qualiZ.toFixed(2)}` : "N/A"}
                        </td>
                        <td title={consist == null ? "Requires telemetry" : undefined} className="px-3 py-2 text-right text-[#D4D4D8]">
                          {consist != null ? `${(consist * 100).toFixed(0)}%` : "N/A"}
                        </td>
                        <td className="px-3 py-2 text-right text-[#D4D4D8]">{conv != null ? `${(conv * 100).toFixed(0)}%` : "N/A"}</td>
                        <td className="px-3 py-2 text-right text-[#D4D4D8]">{def != null ? `${(def * 100).toFixed(0)}%` : "N/A"}</td>
                        <td className="px-3 py-2 text-right text-[#71717A]">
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
        <div className="apex-panel p-4 space-y-3 apex-enter apex-enter-next">
          <div>
            <MetricLabel
              label="CONSTRUCTOR WEAKNESS EXPLORER"
              tip="Surfaces recurring constructor execution gaps (pit stop loss, reliability, qualifying-to-race fade) alongside explicit alternative hypotheses."
            />
            <h2 className="text-sm font-semibold text-[#FAFAFA] mt-0.5">
              Statistically Flagged Constructor Patterns & Alternative Explanations
            </h2>
          </div>
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {constructors.map((c, idx) => {
              const stripe = getTeamColor(c.constructor_id);
              return (
                <div
                  key={`${c.constructor_id}-${idx}`}
                  style={{ borderLeft: `3px solid ${stripe}` }}
                  className="apex-well p-3.5 space-y-2 apex-card-lift"
                >
                  <div className="flex flex-wrap items-center justify-between gap-1">
                    <span className="font-semibold text-sm text-[#FAFAFA]">{c.constructor_name}</span>
                    <span className="font-mono-num text-xs text-[#2D9CDB]">{c.total_points} pts · {c.race_entries} starts</span>
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2 text-[11px] font-mono-num text-[#A1A1AA]">
                    <div>Avg Grid: <strong className="text-[#FAFAFA]">P{c.avg_grid ?? "--"}</strong></div>
                    <div>Avg Fin: <strong className="text-[#FAFAFA]">P{c.avg_finish ?? "--"}</strong></div>
                    <div>DNF: <strong className="text-[#F5C518]">{(c.dnf_rate * 100).toFixed(1)}%</strong></div>
                    <div>Pit Med: <strong className="text-[#FAFAFA]">{c.median_pit_lane_s ? `${c.median_pit_lane_s}s` : "--"}</strong></div>
                  </div>
                  {c.identified_weaknesses.length > 0 ? (
                    <div className="space-y-1.5 pt-1">
                      {c.identified_weaknesses.map((w: any, wi: number) => (
                        <div key={wi} className="bg-[#09090B] border border-[#F5C518]/30 rounded p-2 text-[11px]">
                          <div className="font-mono-num text-[#F5C518] font-semibold">{w.area} (n={w.sample_size})</div>
                          <div className="text-[#FAFAFA] mt-0.5">{w.metric}</div>
                          <div className="text-[#71717A] mt-0.5">Alt. explanation: {w.alternative_explanation}</div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="text-[11px] text-[#00D67D]">No statistically flagged recurring weakness above threshold.</div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Reliability & PU Component Allocation Intelligence */}
      {activeTab === "constructors" && reliability.length > 0 && (
        <div className="apex-panel overflow-hidden apex-enter apex-enter-last">
          <div className="px-4 py-2.5 border-b border-[#26262E] flex flex-wrap items-center justify-between gap-2">
            <MetricLabel
              label="RELIABILITY & POWER-UNIT COMPONENT ALLOCATION STRESS"
              tip="Separates mechanical power-unit/gearbox retirements from collision or driver-incident DNFs over car starts."
            />
            <span className="text-[11px] font-mono-num text-[#71717A]">Mechanical vs Collision DNF Separation</span>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs font-mono-num">
              <thead className="bg-[#09090B] text-[10px] text-[#71717A] uppercase border-b border-[#26262E]">
                <tr>
                  <th className="px-3 py-2 text-left">Constructor</th>
                  <th className="px-3 py-2 text-right">Starts</th>
                  <th className="px-3 py-2 text-right">
                    <MetricLabel label="Finish Rate" tip="Proportion of classified car starts reaching the chequered flag." />
                  </th>
                  <th className="px-3 py-2 text-right">
                    <MetricLabel label="Mech DNFs" tip="Retirements classified as mechanical, PU, hydraulic, or electrical failures." />
                  </th>
                  <th className="px-3 py-2 text-right">
                    <MetricLabel label="Mech Rate" tip="Mechanical DNF rate normalized per car start." />
                  </th>
                  <th className="px-3 py-2 text-right">
                    <MetricLabel label="PU Stress Index" tip="Relative power-unit attrition multiple against fleet median (>1.0x indicates elevated failure exposure)." />
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#26262E]">
                {reliability.slice(0, 12).map((r: any, idx: number) => {
                  const stripe = getTeamColor(r.constructor_id);
                  return (
                    <tr key={`${r.season || "all"}-${r.constructor_id}-${idx}`} className="hover:bg-[#1A1A20]">
                      <td
                        className="px-3 py-1.5 font-semibold text-[#FAFAFA]"
                        style={{ borderLeft: `3px solid ${stripe}` }}
                      >
                        {r.constructor_name}
                      </td>
                      <td className="px-3 py-1.5 text-right text-[#D4D4D8]">{r.car_starts}</td>
                      <td className="px-3 py-1.5 text-right text-[#00D67D]">{(r.finish_rate * 100).toFixed(1)}%</td>
                      <td className="px-3 py-1.5 text-right text-[#F5C518]">{r.mechanical_dnfs}</td>
                      <td className="px-3 py-1.5 text-right text-[#D4D4D8]">{(r.mechanical_dnf_rate * 100).toFixed(1)}%</td>
                      <td className="px-3 py-1.5 text-right text-[#E10600] font-semibold">{r.estimated_pu_stress_index}x</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
};
