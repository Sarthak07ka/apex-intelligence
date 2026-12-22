import React, { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Map as MapIcon, Play, Search, Sliders } from "lucide-react";
import { useApex } from "../state/ApexContext";
import type { RaceSummary } from "../types/apex";

const PAGE_SIZE = 18;
const COVERAGE_LABELS = {
  FULLY_SUPPORTED: "Telemetry",
  PARTIALLY_SUPPORTED: "Lap timing",
  METADATA_ONLY: "Race records",
};

export const HistoricalAtlas: React.FC = () => {
  const { races, racesLoading, racesError, refreshRaces, setSeason, setRoundNumber } = useApex();
  const [seasonFilter, setSeasonFilter] = useState("ALL");
  const [tierFilter, setTierFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const nav = useNavigate();

  const seasons = useMemo(
    () => Array.from(new Set(races.map((race) => race.season))).sort((a, b) => b - a),
    [races],
  );
  const filtered = useMemo(() => {
    const query = search.toLowerCase().trim();
    return races.filter((race) => (
      (seasonFilter === "ALL" || race.season === Number(seasonFilter)) &&
      (tierFilter === "ALL" || race.readiness_tier === tierFilter) &&
      (!query || `${race.race_name} ${race.circuit_name} ${race.country} ${race.winner ?? ""}`.toLowerCase().includes(query))
    ));
  }, [races, seasonFilter, tierFilter, search]);
  const seasonCoverage = useMemo(() => seasons.map((season) => {
    const events = races.filter((race) => race.season === season);
    return {
      season,
      races: events.length,
      laps: events.filter((race) => race.lap_rows > 0).length,
      telemetry: events.filter((race) => race.has_telemetry).length,
    };
  }), [races, seasons]);
  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const visiblePage = Math.min(page, pages - 1);

  const openRace = (race: RaceSummary, path: string) => {
    setSeason(race.season);
    setRoundNumber(race.round_number);
    nav(path);
  };

  return (
    <div className="apex-atlas apex-overview mx-auto w-full max-w-[1440px] space-y-5 pb-8">
      <header className="apex-atlas-heading apex-enter">
        <h1>Historical Intelligence Atlas</h1>
        <p>Find a Grand Prix and see which results, lap timing, and telemetry are available.</p>
      </header>

      {seasonCoverage.length > 0 && (
        <section className="apex-season-strip" aria-label="Data coverage by season">
          {seasonCoverage.map(({ season, races: total, laps, telemetry }) => (
            <button
              key={season}
              type="button"
              className="apex-panel apex-season-tile"
              aria-pressed={seasonFilter === String(season)}
              onClick={() => {
                setSeasonFilter(seasonFilter === String(season) ? "ALL" : String(season));
                setPage(0);
              }}
            >
              <span><strong>{season}</strong><span>{total} races</span></span>
              <span className="apex-season-meter" aria-hidden="true">
                <span style={{ width: `${(laps / total) * 100}%` }} />
                <span style={{ width: `${(telemetry / total) * 100}%` }} />
              </span>
              <span>{laps} with laps · {telemetry} with telemetry</span>
            </button>
          ))}
        </section>
      )}

      <div className="apex-panel apex-atlas-filters">
        <label className="apex-atlas-search">
          <Search size={16} aria-hidden="true" />
          <input aria-label="Filter race, circuit, or winner" value={search} placeholder="Find a race, circuit, or winner"
            onChange={(event) => { setSearch(event.target.value); setPage(0); }} />
        </label>
        <select aria-label="Filter by season" value={seasonFilter}
          onChange={(event) => { setSeasonFilter(event.target.value); setPage(0); }}>
          <option value="ALL">All seasons</option>
          {seasons.map((season) => <option key={season}>{season}</option>)}
        </select>
        <select aria-label="Filter by coverage tier" value={tierFilter}
          onChange={(event) => { setTierFilter(event.target.value); setPage(0); }}>
          <option value="ALL">All coverage</option>
          {Object.entries(COVERAGE_LABELS).map(([tier, label]) => <option key={tier} value={tier}>{label}</option>)}
        </select>
      </div>

      {racesError && (
        <div className="apex-panel apex-status-row" role="alert">
          <p>The race archive could not be loaded.</p>
          <button className="apex-action apex-action-secondary" onClick={refreshRaces}>Retry</button>
        </div>
      )}
      {!racesError && <p className="apex-loading" role="status">{racesLoading ? "Loading the archive…" : `${filtered.length} ${filtered.length === 1 ? "race" : "races"}`}</p>}

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {filtered.slice(visiblePage * PAGE_SIZE, (visiblePage + 1) * PAGE_SIZE).map((race) => (
          <article key={`${race.season}-${race.round_number}`} className="apex-panel apex-race-card">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="apex-round">{race.season} · R{String(race.round_number).padStart(2, "0")}</span>
              <span className={race.has_telemetry ? "apex-coverage-ready" : "apex-coverage-label"}>
                {COVERAGE_LABELS[race.readiness_tier] || "Race records"}
              </span>
            </div>
            <div className="my-3">
              <h2>{race.race_name}</h2>
              <p>{[race.circuit_name, race.race_date].filter(Boolean).join(" · ")}</p>
            </div>
            {race.winner && <p>Winner <strong>{race.winner}</strong></p>}
            <div className="apex-race-card-actions">
              <button type="button" className="apex-action apex-action-secondary" onClick={() => openRace(race, "/circuits")}
                aria-label={`Open ${race.race_name} in Circuit Lab`}><MapIcon size={14} /> Circuit</button>
              {race.lap_rows > 0 && (
                <>
                  <button type="button" className="apex-action apex-action-primary" onClick={() => openRace(race, "/replay")}
                    aria-label={`Open ${race.race_name} in Race Replay`}><Play size={14} /> Replay</button>
                  <button type="button" className="apex-action apex-action-secondary" onClick={() => openRace(race, "/strategy")}
                    aria-label={`Open ${race.race_name} in Strategy Simulator`}><Sliders size={14} /> Strategy</button>
                </>
              )}
            </div>
          </article>
        ))}
      </div>

      {filtered.length === 0 && !racesLoading && !racesError && (
        <p className="apex-home-empty">{races.length ? "No races match these filters." : "No race records have been imported yet."}</p>
      )}
      {pages > 1 && (
        <nav aria-label="Race archive pages" className="apex-atlas-pagination">
          <button className="apex-action apex-action-secondary" disabled={visiblePage === 0} onClick={() => setPage(visiblePage - 1)}>Previous</button>
          <span>Page {visiblePage + 1} of {pages}</span>
          <button className="apex-action apex-action-secondary" disabled={visiblePage + 1 === pages} onClick={() => setPage(visiblePage + 1)}>Next</button>
        </nav>
      )}
    </div>
  );
};
