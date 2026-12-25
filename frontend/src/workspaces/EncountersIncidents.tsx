import React, { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiGet } from "../api/client";
import { AnimatedNumber } from "../components/AnimatedNumber";
import { InfoTooltip, MetricLabel } from "../components/InfoTooltip";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import { getTeamColor } from "../utils/teamColors";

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
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3 apex-enter">
        <div>
          <span className="apex-label">PROXIMITY BATTLES & EXPOSURE-ADJUSTED INCIDENTS</span>
          <h1 className="text-base font-semibold text-[#FAFAFA]">
            {tab === "encounters" ? "Competitive Encounter & Defensive Intelligence" : "Incident Intelligence & Exposure"}
          </h1>
        </div>
        <div className="flex items-center gap-1.5 bg-[#09090B] p-1 rounded border border-[#26262E]">
          <button
            onClick={() => {
              setTab("encounters");
              nav("/encounters", { replace: true });
            }}
            className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
              tab === "encounters" ? "bg-[#E10600]/15 border border-[#E10600]/45 text-[#FAFAFA]" : "text-[#A1A1AA] hover:text-[#FAFAFA]"
            }`}
          >
            Competitive Encounters
          </button>
          <button
            onClick={() => {
              setTab("incidents");
              nav("/incidents", { replace: true });
            }}
            className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
              tab === "incidents" ? "bg-[#E10600]/15 border border-[#E10600]/45 text-[#FAFAFA]" : "text-[#A1A1AA] hover:text-[#FAFAFA]"
            }`}
          >
            Incident Exposure
          </button>
        </div>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#FF3333]/40 text-xs text-[#FF3333]">{error}</div>
      )}
      {loading && (
        <div className="apex-panel p-3 text-xs font-mono-num text-[#A1A1AA]">Loading {tab}...</div>
      )}

      {tab === "encounters" ? (
        <div className="apex-panel overflow-hidden apex-enter apex-enter-2">
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-[#09090B] text-[10px] font-mono-num text-[#71717A] uppercase">
                <tr>
                  <th className="px-3 py-2 text-left">Attacker vs Defender</th>
                  <th className="px-3 py-2 text-right">Laps</th>
                  <th className="px-3 py-2 text-right">
                    <InfoTooltip title="Minimum Gap" content="Smallest recorded interval between attacking and defending car during the battle window.">
                      <span>Min Gap</span>
                    </InfoTooltip>
                  </th>
                  <th className="px-3 py-2 text-right">
                    <InfoTooltip title="Closing Pace" content="Net gap reduction over the battle window; positive values indicate the attacker was closing.">
                      <span>Closing</span>
                    </InfoTooltip>
                  </th>
                  <th className="px-3 py-2 text-left">Tyres</th>
                  <th className="px-3 py-2 text-right">
                    <InfoTooltip title="Tyre Age Advantage" content="Defender tyre age minus attacker tyre age; positive means the attacker held fresher rubber.">
                      <span>Age Δ</span>
                    </InfoTooltip>
                  </th>
                  <th className="px-3 py-2 text-left">Corners</th>
                  <th className="px-3 py-2 text-left">
                    <InfoTooltip title="Battle Outcome" content="CONVERTED_PASS (pass completed), SUCCESSFUL_DEFENCE (defender held position), INTERRUPTED_PIT, or RACE_END_OR_DNF (censored).">
                      <span>Outcome</span>
                    </InfoTooltip>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#26262E]/60 font-mono-num">
                {encounters.map((e) => (
                  <tr key={e.encounter_id} className="hover:bg-[#1A1A20]/70 transition-colors">
                    <td className="px-3 py-2">
                      <span
                        className="pl-1.5 font-semibold text-[#FAFAFA]"
                        style={{ borderLeft: `3px solid ${getTeamColor(e.attacker_constructor, e.attacker)}` }}
                      >
                        {e.attacker}
                      </span>
                      <span className="text-[#71717A] mx-1.5">vs</span>
                      <span
                        className="pl-1.5 font-semibold text-[#A1A1AA]"
                        style={{ borderLeft: `3px solid ${getTeamColor(e.defender_constructor, e.defender)}` }}
                      >
                        {e.defender}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right text-[#A1A1AA]">
                      L{e.lap_start}–{e.lap_end}
                    </td>
                    <td className="px-3 py-2 text-right text-[#FAFAFA]">{e.min_gap_s != null ? `${e.min_gap_s.toFixed(3)}s` : "--"}</td>
                    <td className={`px-3 py-2 text-right ${(e.closing_rate_sps ?? 0) > 0 ? "text-[#00D67D]" : "text-[#A1A1AA]"}`}>
                      {e.closing_rate_sps != null ? `${e.closing_rate_sps > 0 ? "+" : ""}${e.closing_rate_sps.toFixed(2)}s` : "--"}
                    </td>
                    <td className="px-3 py-2">
                      <div className="flex items-center gap-1">
                        <TyrePill compound={e.attacker_compound} age={e.attacker_tyre_age} />
                        <TyrePill compound={e.defender_compound} age={e.defender_tyre_age} />
                      </div>
                    </td>
                    <td className="px-3 py-2 text-right text-[#FAFAFA]">
                      {e.tyre_age_delta != null ? `${e.tyre_age_delta >= 0 ? "+" : ""}${e.tyre_age_delta}L` : "--"}
                    </td>
                    <td className="px-3 py-2 text-[#A1A1AA]">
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
                    <td colSpan={8} className="px-4 py-6 text-center text-[#A1A1AA]">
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
            <div className="space-y-1.5 apex-enter apex-enter-2">
              <div className="text-[10px] font-mono-num text-[#71717A] px-1">
                Exposure summary reflects global archive totals across all indexed seasons (table below is filtered by selected season{season != null ? ` ${season}` : ""}).
              </div>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
                <div className="apex-panel apex-card-lift p-3">
                  <div className="apex-label">CLASSIFIED INCIDENTS</div>
                  <div className="text-xl font-mono-num font-bold mt-1 text-[#FAFAFA]">
                    <AnimatedNumber value={Number(exposure.total_incidents)} />
                  </div>
                </div>
                <div className="apex-panel apex-card-lift p-3">
                  <MetricLabel
                    label="CORNER PASSAGES"
                    title="Corner Passages Denominator"
                    tip="Total valid telemetry car-corner traversals across sampled races used to normalize incident frequency."
                  />
                  <div className="text-xl font-mono-num font-bold mt-1 text-[#FAFAFA]">
                    <AnimatedNumber value={Number(exposure.exposure?.total_corner_passages || 0)} />
                  </div>
                </div>
                <div className="apex-panel apex-card-lift p-3">
                  <MetricLabel
                    label="PER 1,000 PASSAGES"
                    title="Corner Incident Rate"
                    tip="Corner-attributed incidents normalized per 1,000 sampled car passages."
                  />
                  <div className="text-xl font-mono-num font-bold text-[#F5C518] mt-1">
                    {exposure.exposure?.incidents_per_1000_passages ?? "N/A"}
                  </div>
                </div>
                <div className="apex-panel apex-card-lift p-3">
                  <MetricLabel
                    label="PER 100 ENCOUNTERS"
                    title="Battle Incident Exposure"
                    tip="Classified race incidents normalized per 100 close proximity battles across the archive."
                  />
                  <div className="text-xl font-mono-num font-bold text-[#FF3333] mt-1">
                    {exposure.exposure?.incidents_per_100_encounters ?? "N/A"}
                  </div>
                </div>
              </div>
            </div>
          )}

          <div className="apex-panel overflow-hidden apex-enter apex-enter-3">
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-[#09090B] text-[10px] font-mono-num text-[#71717A] uppercase">
                  <tr>
                    <th className="px-3 py-2 text-left">Race / Lap</th>
                    <th className="px-3 py-2 text-left">Driver</th>
                    <th className="px-3 py-2 text-left">Type</th>
                    <th className="px-3 py-2 text-left">Corner / Weather</th>
                    <th className="px-3 py-2 text-left">Evidence</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#26262E]/60">
                  {incidents.map((inc) => (
                    <tr key={inc.incident_id} className="hover:bg-[#1A1A20]/70 transition-colors">
                      <td className="px-3 py-2 font-mono-num text-[#A1A1AA] whitespace-nowrap">
                        {inc.season} R{String(inc.round_number).padStart(2, "0")} L{inc.lap_number ?? "?"}
                      </td>
                      <td className="px-3 py-2 font-mono-num font-semibold text-[#FAFAFA]">
                        <span className="pl-1.5" style={{ borderLeft: `3px solid ${getTeamColor(inc.constructor_id, inc.driver_code)}` }}>
                          {inc.driver_code || "RC"}
                        </span>
                      </td>
                      <td className="px-3 py-2">
                        <StatusBadge
                          status={inc.triggered_red_flag || inc.severity === "HIGH" ? "UNAVAILABLE" : "INTERPOLATED"}
                          label={inc.incident_type}
                        />
                      </td>
                      <td className="px-3 py-2 font-mono-num text-[#A1A1AA]">
                        T{inc.corner_number ?? "?"} · {inc.weather_condition}
                      </td>
                      <td className="px-3 py-2 text-[#E4E4E7]">{inc.evidence_text}</td>
                    </tr>
                  ))}
                  {incidents.length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-4 py-6 text-center text-[#A1A1AA]">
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
