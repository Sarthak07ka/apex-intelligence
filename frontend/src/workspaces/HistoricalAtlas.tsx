import React, { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Map as MapIcon, Play, Search, Sliders } from "lucide-react";
import { AnimatedNumber } from "../components/AnimatedNumber";
import { InfoTooltip } from "../components/InfoTooltip";
import { useApex } from "../state/ApexContext";
import type { RaceSummary } from "../types/apex";

const PAGE_SIZE = 18;
const COVERAGE_LABELS: Record<RaceSummary["readiness_tier"], string> = {
  FULLY_SUPPORTED: "Full telemetry",
  PARTIALLY_SUPPORTED: "Lap timing",
  METADATA_ONLY: "Race records",
};

const COVERAGE_TIPS: Record<RaceSummary["readiness_tier"], string> = {
  FULLY_SUPPORTED:
    "Complete archive: official results, lap-by-lap timing, and high-frequency car telemetry traces.",
  PARTIALLY_SUPPORTED:
    "Official results and lap-by-lap timing are indexed; high-frequency car telemetry is not yet loaded.",
  METADATA_ONLY:
    "Schedule, circuit details, and final classification are stored without lap-by-lap timing or telemetry.",
};

export const HistoricalAtlas: React.FC = () => {
  const { races, racesLoading, racesError, refreshRaces, selectRace } = useApex();
  const [seasonFilter, setSeasonFilter] = useState("ALL");
  const [tierFilter, setTierFilter] = useState("ALL");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(0);
  const nav = useNavigate();

  const seasons = useMemo(
    () => Array.from(new Set(races.map((race) => race.season))).sort((a, b) => b - a),
    [races]
  );
  const filtered = useMemo(() => {
    const query = search.toLowerCase().trim();
    return races.filter(
      (race) =>
        (seasonFilter === "ALL" || race.season === Number(seasonFilter)) &&
        (tierFilter === "ALL" || race.readiness_tier === tierFilter) &&
        (!query ||
          `${race.race_name} ${race.circuit_name} ${race.country} ${race.winner ?? ""}`
            .toLowerCase()
            .includes(query))
    );
  }, [races, seasonFilter, tierFilter, search]);

  const seasonCoverage = useMemo(
    () =>
      seasons.map((season) => {
        const events = races.filter((race) => race.season === season);
        return {
          season,
          races: events.length,
          laps: events.filter((race) => race.lap_rows > 0).length,
          telemetry: events.filter((race) => race.has_telemetry).length,
        };
      }),
    [races, seasons]
  );

  const pages = Math.max(1, Math.ceil(filtered.length / PAGE_SIZE));
  const visiblePage = Math.min(page, pages - 1);

  const openRace = (race: RaceSummary, path: string) => {
    selectRace(race.season, race.round_number, race.circuit_id);
    nav(path);
  };

  return (
    <div className="apex-atlas apex-overview mx-auto w-full max-w-[1440px] space-y-5 pb-8">
      <header className="apex-atlas-heading apex-enter">
        <h1>Race Library</h1>
        <p>Find a Grand Prix and see which results, lap timing, and telemetry are available.</p>
      </header>

      {seasonCoverage.length > 0 && (
        <section className="apex-season-strip apex-enter apex-enter-2" aria-label="Data coverage by season">
          {seasonCoverage.map(({ season, races: total, laps, telemetry }, idx) => {
            const lapPct = total > 0 ? (laps / total) * 100 : 0;
            const telPct = total > 0 ? (telemetry / total) * 100 : 0;
            return (
              <button
                key={season}
                type="button"
                className="apex-panel apex-season-tile apex-card-lift"
                aria-pressed={seasonFilter === String(season)}
                onClick={() => {
                  setSeasonFilter(seasonFilter === String(season) ? "ALL" : String(season));
                  setPage(0);
                }}
              >
                <span>
                  <strong className="font-mono-num">{season}</strong>
                  <span className="font-mono-num">
                    <AnimatedNumber value={total} durationMs={700} /> races
                  </span>
                </span>
                <span className="apex-season-meter" aria-hidden="true">
                  <span
                    className="apex-bar-sweep"
                    style={{ width: `${lapPct}%`, animationDelay: `${idx * 65}ms` }}
                  />
                  <span
                    className="apex-bar-sweep"
                    style={{ width: `${telPct}%`, animationDelay: `${idx * 65 + 110}ms` }}
                  />
                </span>
                <span className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5 font-mono-num text-[11px]">
                  <span className="inline-flex items-center gap-1">
                    <span className="h-1.5 w-1.5 rounded-full bg-[#F5C518]" aria-hidden="true" />
                    <AnimatedNumber value={laps} durationMs={750} /> laps
                  </span>
                  <span aria-hidden="true">·</span>
                  <span className="inline-flex items-center gap-1 text-[#00D67D]">
                    <span className="h-1.5 w-1.5 rounded-full bg-[#00D67D]" aria-hidden="true" />
                    <AnimatedNumber value={telemetry} durationMs={850} /> tel
                  </span>
                </span>
              </button>
            );
          })}
        </section>
      )}

      <div className="apex-panel apex-atlas-filters apex-enter apex-enter-3">
        <label className="apex-atlas-search">
          <Search size={16} aria-hidden="true" />
          <input
            aria-label="Filter race, circuit, or winner"
            value={search}
            placeholder="Find a race, circuit, or winner"
            onChange={(event) => {
              setSearch(event.target.value);
              setPage(0);
            }}
          />
        </label>
        <select
          aria-label="Filter by season"
          value={seasonFilter}
          onChange={(event) => {
            setSeasonFilter(event.target.value);
            setPage(0);
          }}
        >
          <option value="ALL">All seasons</option>
          {seasons.map((season) => (
            <option key={season}>{season}</option>
          ))}
        </select>
        <select
          aria-label="Filter by coverage tier"
          value={tierFilter}
          onChange={(event) => {
            setTierFilter(event.target.value);
            setPage(0);
          }}
        >
          <option value="ALL">All coverage</option>
          {Object.entries(COVERAGE_LABELS).map(([tier, label]) => (
            <option key={tier} value={tier}>
              {label}
            </option>
          ))}
        </select>
      </div>

      {/* Coverage tier legend with plain-English tooltips */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-0.5 text-[11px] text-[#A1A1AA]">
        {racesError ? (
          <div className="apex-panel apex-status-row w-full" role="alert">
            <p>The race archive could not be loaded.</p>
            <button className="apex-action apex-action-secondary" onClick={refreshRaces}>
              Retry
            </button>
          </div>
        ) : (
          <p className="apex-loading font-mono-num" role="status">
            {racesLoading ? (
              "Loading the archive…"
            ) : (
              <>
                <AnimatedNumber value={filtered.length} durationMs={520} />{" "}
                {filtered.length === 1 ? "race" : "races"}
              </>
            )}
          </p>
        )}

        <div className="flex flex-wrap items-center gap-3">
          {(["FULLY_SUPPORTED", "PARTIALLY_SUPPORTED", "METADATA_ONLY"] as const).map((tier) => (
            <InfoTooltip
              key={tier}
              title={COVERAGE_LABELS[tier]}
              content={COVERAGE_TIPS[tier]}
              side="top"
            >
              <span className="inline-flex items-center gap-1.5 cursor-help hover:text-[#FAFAFA] transition-colors">
                <span
                  aria-hidden="true"
                  className={`h-1.5 w-1.5 rounded-full ${
                    tier === "FULLY_SUPPORTED"
                      ? "bg-[#00D67D]"
                      : tier === "PARTIALLY_SUPPORTED"
                      ? "bg-[#F5C518]"
                      : "bg-[#71717A]"
                  }`}
                />
                {COVERAGE_LABELS[tier]}
              </span>
            </InfoTooltip>
          ))}
        </div>
      </div>

      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3 apex-enter apex-enter-4">
        {filtered
          .slice(visiblePage * PAGE_SIZE, (visiblePage + 1) * PAGE_SIZE)
          .map((race) => {
            const tierLabel = COVERAGE_LABELS[race.readiness_tier] || "Race records";
            const tierTip = COVERAGE_TIPS[race.readiness_tier] || COVERAGE_TIPS.METADATA_ONLY;
            const dotColor =
              race.readiness_tier === "FULLY_SUPPORTED"
                ? "bg-[#00D67D]"
                : race.readiness_tier === "PARTIALLY_SUPPORTED"
                ? "bg-[#F5C518]"
                : "bg-[#71717A]";
            return (
              <article
                key={`${race.season}-${race.round_number}`}
                className="apex-panel apex-race-card apex-card-lift"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="apex-round">
                    {race.season} · R{String(race.round_number).padStart(2, "0")}
                  </span>
                  <InfoTooltip title={tierLabel} content={tierTip} side="top">
                    <span
                      className={`inline-flex items-center gap-1.5 cursor-help ${
                        race.has_telemetry
                          ? "apex-coverage-ready"
                          : race.lap_rows > 0
                          ? "text-[0.8rem] font-mono-num text-[#F5C518]"
                          : "apex-coverage-label"
                      }`}
                    >
                      <span className={`h-1.5 w-1.5 rounded-full ${dotColor}`} aria-hidden="true" />
                      {tierLabel}
                    </span>
                  </InfoTooltip>
                </div>
                <div className="my-3">
                  <h2>{race.race_name}</h2>
                  <p>{[race.circuit_name, race.race_date].filter(Boolean).join(" · ")}</p>
                </div>
                {race.winner && (
                  <p>
                    Winner <strong>{race.winner}</strong>
                  </p>
                )}
                <div className="apex-race-card-actions">
                  <button
                    type="button"
                    className="apex-action apex-action-secondary"
                    onClick={() => openRace(race, "/circuits")}
                    aria-label={`Open ${race.race_name} in Circuit Lab`}
                  >
                    <MapIcon size={14} /> Circuit
                  </button>
                  {race.lap_rows > 0 && (
                    <>
                      <button
                        type="button"
                        className="apex-action apex-action-primary"
                        onClick={() => openRace(race, "/replay")}
                        aria-label={`Open ${race.race_name} in Race Replay`}
                      >
                        <Play size={14} /> Replay
                      </button>
                      <button
                        type="button"
                        className="apex-action apex-action-secondary"
                        onClick={() => openRace(race, "/strategy")}
                        aria-label={`Open ${race.race_name} in Strategy Simulator`}
                      >
                        <Sliders size={14} /> Strategy
                      </button>
                    </>
                  )}
                </div>
              </article>
            );
          })}
      </div>

      {filtered.length === 0 && !racesLoading && !racesError && (
        <p className="apex-home-empty">
          {races.length ? "No races match these filters." : "No race records have been imported yet."}
        </p>
      )}
      {pages > 1 && (
        <nav aria-label="Race archive pages" className="apex-atlas-pagination">
          <button
            className="apex-action apex-action-secondary"
            disabled={visiblePage === 0}
            onClick={() => setPage(visiblePage - 1)}
          >
            Previous
          </button>
          <span className="font-mono-num">
            Page {visiblePage + 1} of {pages}
          </span>
          <button
            className="apex-action apex-action-secondary"
            disabled={visiblePage + 1 === pages}
            onClick={() => setPage(visiblePage + 1)}
          >
            Next
          </button>
        </nav>
      )}
    </div>
  );
};
