import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiGet } from "../api/client";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";

export const EncountersIncidents: React.FC<{ defaultTab?: "encounters" | "incidents" }> = ({ defaultTab = "encounters" }) => {
  const { season, roundNumber } = useApex();
  const nav = useNavigate();
  const [tab, setTab] = useState<"encounters" | "incidents">(defaultTab);
  const [encounters, setEncounters] = useState<any[]>([]);
  const [incidents, setIncidents] = useState<any[]>([]);
  const [exposure, setExposure] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setTab(defaultTab);
  }, [defaultTab]);

  useEffect(() => {
    const ctrl = new AbortController();
    setLoading(true);
    setError(null);
    if (tab === "encounters") {
      setIncidents([]);
      setExposure(null);
      if (season == null || roundNumber == null) {
        setEncounters([]);
        setLoading(false);
        return () => ctrl.abort();
      }
      const q = new URLSearchParams({ limit: "120" });
      q.set("season", String(season));
      q.set("round_number", String(roundNumber));
      apiGet(`/encounters?${q.toString()}`, ctrl.signal)
        .then((r) => setEncounters(r.encounters || []))
        .catch((e) => {
          if (e?.name !== "AbortError") {
            setEncounters([]);
            setError(e?.message || "Failed to load encounters");
          }
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setLoading(false);
        });
    } else {
      setEncounters([]);
      setIncidents([]);
      setExposure(null);
      const q = new URLSearchParams({ limit: "150" });
      if (season != null) q.set("season", String(season));
      apiGet(`/incidents?${q.toString()}`, ctrl.signal)
        .then((r) => {
          setIncidents(r.incidents || []);
          setExposure(r.exposure_summary || null);
        })
        .catch((e) => {
          if (e?.name !== "AbortError") {
            setIncidents([]);
            setError(e?.message || "Failed to load incidents");
          }
        })
        .finally(() => {
          if (!ctrl.signal.aborted) setLoading(false);
        });
    }
    return () => ctrl.abort();
  }, [tab, season, roundNumber]);

  return (
    <div className="space-y-4">
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label">PROXIMITY BATTLES & EXPOSURE-ADJUSTED INCIDENTS</span>
          <h1 className="text-base font-semibold text-[#EDF2F7]">
            {tab === "encounters" ? "Competitive Encounter & Defensive Intelligence" : "Incident Intelligence & Exposure"}
          </h1>
        </div>
        <div className="flex items-center gap-1.5 bg-[#080A0D] p-1 rounded border border-[#1E2631]">
          <button
            onClick={() => {
              setTab("encounters");
              nav("/encounters", { replace: true });
            }}
            className={`px-3 py-1 rounded text-xs font-medium ${tab === "encounters" ? "bg-[#00D2BE]/15 text-[#00D2BE]" : "text-[#94A3B8]"}`}
          >
            Competitive Encounters
          </button>
          <button
            onClick={() => {
              setTab("incidents");
              nav("/incidents", { replace: true });
            }}
            className={`px-3 py-1 rounded text-xs font-medium ${tab === "incidents" ? "bg-[#EF4444]/15 text-[#F87171]" : "text-[#94A3B8]"}`}
          >
            Incident Exposure
          </button>
        </div>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#EF4444]/40 text-xs text-[#F87171]">{error}</div>
      )}
      {loading && (
        <div className="apex-panel p-3 text-xs font-mono-num text-[#94A3B8]">Loading {tab}...</div>
      )}

      {tab === "encounters" ? (
        <div className="apex-panel overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-[#080A0D] text-[10px] font-mono-num text-[#64748B] uppercase">
                <tr>
                  <th className="px-3 py-2 text-left">Attacker vs Defender</th>
                  <th className="px-3 py-2 text-right">Laps</th>
                  <th className="px-3 py-2 text-right">Min Gap</th>
                  <th className="px-3 py-2 text-right">Closing</th>
                  <th className="px-3 py-2 text-left">Tyres</th>
                  <th className="px-3 py-2 text-right">Age Δ</th>
                  <th className="px-3 py-2 text-left">Corners</th>
                  <th className="px-3 py-2 text-left">Outcome</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E2631]/60 font-mono-num">
                {encounters.map((e) => (
                  <tr key={e.encounter_id} className="hover:bg-[#141920]/60">
                    <td className="px-3 py-2">
                      <span className="text-[#00D2BE] font-semibold">{e.attacker}</span>
                      <span className="text-[#64748B] mx-1">vs</span>
                      <span className="text-[#EDF2F7] font-semibold">{e.defender}</span>
                    </td>
                    <td className="px-3 py-2 text-right text-[#94A3B8]">
                      L{e.lap_start}–{e.lap_end}
                    </td>
                    <td className="px-3 py-2 text-right">{e.min_gap_s != null ? `${e.min_gap_s.toFixed(3)}s` : "--"}</td>
                    <td className={`px-3 py-2 text-right ${(e.closing_rate_sps ?? 0) > 0 ? "text-[#10B981]" : "text-[#94A3B8]"}`}>
                      {e.closing_rate_sps != null ? `${e.closing_rate_sps > 0 ? "+" : ""}${e.closing_rate_sps.toFixed(2)}s` : "--"}
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-1">
                        <TyrePill compound={e.attacker_compound} age={e.attacker_tyre_age} />
                        <TyrePill compound={e.defender_compound} age={e.defender_tyre_age} />
                      </div>
                    </td>
                    <td className="px-3 py-2 text-right">
                      {e.tyre_age_delta != null ? `${e.tyre_age_delta >= 0 ? "+" : ""}${e.tyre_age_delta}L` : "--"}
                    </td>
                    <td className="px-3 py-2 text-[#94A3B8]">
                      T{e.origin_corner ?? "?"}→T{e.conversion_corner ?? "?"}
                    </td>
                    <td className="px-3 py-2">
                      <StatusBadge
                        status={e.converted ? "VALIDATED" : e.defended ? "OPERATIONAL" : "RESEARCH_ONLY"}
                        label={e.event_class}
                      />
                    </td>
                  </tr>
                ))}
                {encounters.length === 0 && (
                  <tr>
                    <td colSpan={8} className="px-4 py-6 text-center text-[#94A3B8]">
                      No competitive encounters recorded for this race selection.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {exposure && (
            <div className="space-y-1.5">
              <div className="text-[10px] font-mono-num text-[#64748B] px-1">
                Exposure summary reflects global archive totals across all indexed seasons (table below is filtered by selected season{season != null ? ` ${season}` : ""}).
              </div>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <div className="apex-panel p-3">
                  <div className="apex-label">CLASSIFIED INCIDENTS</div>
                  <div className="text-xl font-mono-num font-bold mt-1">{exposure.total_incidents}</div>
                </div>
                <div className="apex-panel p-3">
                  <div className="apex-label">CORNER PASSAGES DENOMINATOR</div>
                  <div className="text-xl font-mono-num font-bold mt-1">{(exposure.exposure?.total_corner_passages || 0).toLocaleString()}</div>
                </div>
                <div className="apex-panel p-3">
                  <div className="apex-label">PER 1,000 PASSAGES</div>
                  <div className="text-xl font-mono-num font-bold text-[#F59E0B] mt-1">
                    {exposure.exposure?.incidents_per_1000_passages ?? "N/A"}
                  </div>
                </div>
                <div className="apex-panel p-3">
                  <div className="apex-label">PER 100 ENCOUNTERS</div>
                  <div className="text-xl font-mono-num font-bold text-[#EF4444] mt-1">
                    {exposure.exposure?.incidents_per_100_encounters ?? "N/A"}
                  </div>
                </div>
              </div>
            </div>
          )}

          <div className="apex-panel overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-[#080A0D] text-[10px] font-mono-num text-[#64748B] uppercase">
                  <tr>
                    <th className="px-3 py-2 text-left">Race / Lap</th>
                    <th className="px-3 py-2 text-left">Driver</th>
                    <th className="px-3 py-2 text-left">Type</th>
                    <th className="px-3 py-2 text-left">Corner / Weather</th>
                    <th className="px-3 py-2 text-left">Evidence</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1E2631]/60">
                  {incidents.map((inc) => (
                    <tr key={inc.incident_id} className="hover:bg-[#141920]/60">
                      <td className="px-3 py-2 font-mono-num text-[#94A3B8] whitespace-nowrap">
                        {inc.season} R{String(inc.round_number).padStart(2, "0")} L{inc.lap_number ?? "?"}
                      </td>
                      <td className="px-3 py-2 font-mono-num font-semibold text-[#EDF2F7]">{inc.driver_code}</td>
                      <td className="px-3 py-2">
                        <StatusBadge
                          status={inc.triggered_red_flag || inc.severity === "HIGH" ? "UNAVAILABLE" : "INTERPOLATED"}
                          label={inc.incident_type}
                        />
                      </td>
                      <td className="px-3 py-2 font-mono-num text-[#94A3B8]">
                        T{inc.corner_number ?? "?"} · {inc.weather_condition}
                      </td>
                      <td className="px-3 py-2 text-[#CBD5E1]">{inc.evidence_text}</td>
                    </tr>
                  ))}
                  {incidents.length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-4 py-6 text-center text-[#94A3B8]">
                        No classified incidents match this selection.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
