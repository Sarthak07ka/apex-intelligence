import React, { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Map as MapIcon, Play, Sliders } from "lucide-react";
import { StatusBadge } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";

export const HistoricalAtlas: React.FC = () => {
  const { races, setSeason, setRoundNumber } = useApex();
  const [seasonFilter, setSeasonFilter] = useState<string>("ALL");
  const [tierFilter, setTierFilter] = useState<string>("ALL");
  const [search, setSearch] = useState("");
  const nav = useNavigate();

  const seasons = useMemo(
    () => Array.from(new Set(races.map((r) => r.season))).sort((a, b) => b - a),
    [races]
  );

  const filtered = useMemo(() => {
    const q = search.toLowerCase().trim();
    return races.filter((r) => {
      if (seasonFilter !== "ALL" && r.season !== Number(seasonFilter)) return false;
      if (tierFilter !== "ALL" && r.readiness_tier !== tierFilter) return false;
      if (q && !`${r.race_name} ${r.circuit_name} ${r.country} ${r.winner || ""}`.toLowerCase().includes(q)) {
        return false;
      }
      return true;
    });
  }, [races, seasonFilter, tierFilter, search]);

  return (
    <div className="space-y-4">
      <div className="apex-panel p-4 flex flex-col md:flex-row md:items-center justify-between gap-3">
        <div>
          <span className="apex-label">2022–2026 GRAND PRIX CALENDAR & READINESS ATLAS</span>
          <h1 className="text-base font-semibold text-[#EDF2F7]">Historical Intelligence Atlas ({filtered.length} Grands Prix)</h1>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <input
            aria-label="Filter race, circuit, or winner"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Filter race, circuit, winner..."
            className="bg-[#080A0D] border border-[#1E2631] rounded px-2.5 py-1 text-xs text-[#EDF2F7] outline-none focus:border-[#00D2BE]"
          />
          <select
            aria-label="Filter by season"
            value={seasonFilter}
            onChange={(e) => setSeasonFilter(e.target.value)}
            className="bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 text-xs font-mono-num"
          >
            <option value="ALL">All Seasons</option>
            {seasons.map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
          <select
            aria-label="Filter by coverage tier"
            value={tierFilter}
            onChange={(e) => setTierFilter(e.target.value)}
            className="bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 text-xs font-mono-num"
          >
            <option value="ALL">All Tiers</option>
            <option value="FULLY_SUPPORTED">Fully Supported (Telemetry)</option>
            <option value="PARTIALLY_SUPPORTED">Partially Supported (Laps)</option>
            <option value="METADATA_ONLY">Results & Grid Only</option>
          </select>
        </div>
      </div>

      <div className="apex-panel overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-[#080A0D] text-[#64748B] font-mono-num text-[10px] uppercase">
              <tr>
                <th className="text-left px-3 py-2">Season / Rnd</th>
                <th className="text-left px-3 py-2">Grand Prix</th>
                <th className="text-left px-3 py-2">Circuit</th>
                <th className="text-left px-3 py-2">Date</th>
                <th className="text-left px-3 py-2">Winner</th>
                <th className="text-right px-3 py-2">Encounters</th>
                <th className="text-right px-3 py-2">Passes</th>
                <th className="text-right px-3 py-2">Incidents</th>
                <th className="text-left px-3 py-2">Coverage Tier</th>
                <th className="text-right px-3 py-2">Open</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#1E2631]/70">
              {filtered.map((r) => (
                <tr key={`${r.season}-${r.round_number}`} className="hover:bg-[#141920]/60">
                  <td className="px-3 py-2 font-mono-num text-[#94A3B8]">
                    {r.season} R{String(r.round_number).padStart(2, "0")}
                  </td>
                  <td className="px-3 py-2 font-medium text-[#EDF2F7]">{r.race_name}</td>
                  <td className="px-3 py-2 text-[#94A3B8]">{r.circuit_name}</td>
                  <td className="px-3 py-2 font-mono-num text-[#64748B]">{r.race_date}</td>
                  <td className="px-3 py-2 font-mono-num font-semibold text-[#00D2BE]">{r.winner || "--"}</td>
                  <td className="px-3 py-2 text-right font-mono-num">{r.encounters || 0}</td>
                  <td className="px-3 py-2 text-right font-mono-num text-[#10B981]">{r.genuine_overtakes || 0}</td>
                  <td className="px-3 py-2 text-right font-mono-num text-[#F59E0B]">{r.incidents || 0}</td>
                  <td className="px-3 py-2">
                    <StatusBadge status={r.readiness_tier} />
                  </td>
                  <td className="px-3 py-2 text-right space-x-1 whitespace-nowrap">
                    <button
                      type="button"
                      aria-label={`Open ${r.race_name} in Circuit Lab`}
                      onClick={() => {
                        setSeason(r.season);
                        setRoundNumber(r.round_number);
                        nav("/circuits");
                      }}
                      className="p-1 rounded bg-[#141920] border border-[#1E2631] hover:border-[#00D2BE]"
                      title="Circuit Lab"
                    >
                      <MapIcon className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      aria-label={`Open ${r.race_name} in Race Replay`}
                      onClick={() => {
                        setSeason(r.season);
                        setRoundNumber(r.round_number);
                        nav("/replay");
                      }}
                      className="p-1 rounded bg-[#141920] border border-[#1E2631] hover:border-[#00D2BE]"
                      title="Race Replay"
                    >
                      <Play className="w-3 h-3" />
                    </button>
                    <button
                      type="button"
                      aria-label={`Open ${r.race_name} in Strategy Simulator`}
                      onClick={() => {
                        setSeason(r.season);
                        setRoundNumber(r.round_number);
                        nav("/strategy");
                      }}
                      className="p-1 rounded bg-[#141920] border border-[#1E2631] hover:border-[#00D2BE]"
                      title="Strategy Simulator"
                    >
                      <Sliders className="w-3 h-3" />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
