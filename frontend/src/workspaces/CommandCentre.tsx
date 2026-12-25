import React, { useCallback, useEffect, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Activity, ArrowRight, BookOpen, ChartNoAxesCombined, Flag, Play, Radio, Sliders } from "lucide-react";
import { apiGet } from "../api/client";
import silverstone from "../assets/silverstone.jpg";
import { useApex } from "../state/ApexContext";
import type { RaceSummary, ResearchFinding } from "../types/apex";

export const CommandCentre: React.FC = () => {
  const { activeRace, selectRace, racesError, refreshRaces } = useApex();
  const [data, setData] = useState<any>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);
  const overviewCtrlRef = useRef<AbortController | null>(null);
  const nav = useNavigate();

  const loadOverview = useCallback(() => {
    overviewCtrlRef.current?.abort();
    const ctrl = new AbortController();
    overviewCtrlRef.current = ctrl;
    setLoading(true);
    setErr(null);
    apiGet("/overview", ctrl.signal)
      .then((res) => {
        if (ctrl.signal.aborted) return;
        setData(res);
        setErr(null);
      })
      .catch((e) => {
        if (e.name !== "AbortError") setErr(e.message || "Failed to load overview");
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
  }, []);

  useEffect(() => {
    loadOverview();
    return () => overviewCtrlRef.current?.abort();
  }, [loadOverview]);

  const counts = data?.analytical_counts;
  const scope = data?.historical_scope;
  const races: RaceSummary[] = data?.recent_processed_races ?? [];
  const research: ResearchFinding[] = data?.featured_research ?? [];
  const replayRace = activeRace?.lap_rows ? activeRace : races.find((race) => race.lap_rows > 0);

  const replay = (race: RaceSummary) => {
    selectRace(race.season, race.round_number, race.circuit_id);
    nav("/replay");
  };

  return (
    <div className="apex-overview mx-auto w-full max-w-[1440px] space-y-6 pb-8">
      <section className="apex-hero apex-enter">
        <div className="apex-hero-image" aria-hidden="true">
          <img src={silverstone} alt="" fetchPriority="high" />
        </div>
        <div className="apex-hero-content">
          <div className="apex-hero-eyebrow"><Flag size={14} /> Formula 1 workspace</div>
          <h1>Race intelligence<span>.</span></h1>
          <p>Replay Grands Prix, compare drivers, and test what could have happened on the pit wall.</p>
          <div className="flex flex-wrap gap-2.5">
            {replayRace ? (
              <button className="apex-action apex-action-primary" onClick={() => replay(replayRace)}>
                <Play size={16} /> {replayRace === activeRace ? "Replay selected race" : "Open race replay"}
              </button>
            ) : (
              <Link className="apex-action apex-action-primary" to="/atlas">
                <Flag size={16} /> Explore races
              </Link>
            )}
            <Link className="apex-action apex-action-secondary" to="/live">
              <Radio size={16} /> Live Pit Wall
            </Link>
          </div>
          {replayRace && (
            <div className="apex-hero-race">
              <span>{replayRace.season} · R{String(replayRace.round_number).padStart(2, "0")}</span>
              <strong>{replayRace.race_name}</strong>
            </div>
          )}
        </div>
        <a className="apex-hero-credit" href="https://commons.wikimedia.org/wiki/File:2024_British_Grand_Prix,_Hamilton_(2).jpg" target="_blank" rel="noreferrer">
          Silverstone 2024 · Jen Ross
        </a>
      </section>

      {(err || racesError) && (
        <div className="apex-panel apex-status-row" role="alert">
          <p>{err ? "Race overview is temporarily unavailable." : "The race calendar could not be loaded."}</p>
          <button className="apex-action apex-action-secondary" onClick={() => {
            if (racesError) refreshRaces();
            loadOverview();
          }}>Retry</button>
        </div>
      )}

      {loading && <p className="apex-loading" role="status">Loading race data…</p>}

      {data && (
        <section className="apex-coverage apex-enter apex-enter-next" aria-label="Archive coverage">
          {[
            { label: "Completed races", value: scope?.completed_races },
            { label: "Laps indexed", value: counts?.laps_stored },
            { label: "Telemetry races", value: counts?.telemetry_races },
            { label: "On-track overtakes", value: counts?.genuine_overtakes },
          ].map(({ label, value }) => (
            <div key={label}>
              <strong className="font-mono-num tabular">{(value ?? 0).toLocaleString()}</strong>
              <span>{label}</span>
            </div>
          ))}
        </section>
      )}

      <div className="grid gap-6 xl:grid-cols-[1.55fr_1fr] apex-enter apex-enter-last">
        <section className="apex-panel apex-home-section" aria-labelledby="recent-races">
          <div className="apex-home-section-heading">
            <h2 id="recent-races">Recent races</h2>
            <Link to="/atlas" className="apex-text-link">Race library <ArrowRight size={14} /></Link>
          </div>
          {races.length > 0 ? (
            <ul className="apex-race-list">
              {races.slice(0, 5).map((race) => (
                <li key={`${race.season}-${race.round_number}`}>
                  <span className="apex-round">R{String(race.round_number).padStart(2, "0")}</span>
                  <div>
                    <strong>{race.race_name}</strong>
                    <span>{race.season} · {race.lap_rows.toLocaleString()} lap records</span>
                  </div>
                  <button className="apex-action apex-action-secondary" onClick={() => replay(race)} aria-label={`Replay ${race.race_name}`}>
                    <Play size={14} /> Replay
                  </button>
                </li>
              ))}
            </ul>
          ) : (
            <p className="apex-home-empty">{loading ? "Loading the archive…" : "No processed races yet. Check data coverage to see what has been imported."}</p>
          )}
          <Link to="/observatory" className="apex-text-link apex-coverage-link">Data coverage <ArrowRight size={14} /></Link>
        </section>

        <section className="apex-panel apex-home-section" aria-labelledby="race-tools">
          <div className="apex-home-section-heading"><h2 id="race-tools">Race tools</h2></div>
          <div className="apex-tool-list">
            {[
              { to: "/strategy", icon: Sliders, title: "Strategy simulator", detail: "Compare pit stops and tyre choices" },
              { to: "/telemetry", icon: Activity, title: "Telemetry comparison", detail: "Compare speed and braking traces" },
              { to: "/predictive", icon: ChartNoAxesCombined, title: "Prediction backtests", detail: "See how models performed on past races" },
              { to: "/research", icon: BookOpen, title: "Research library", detail: research[0]?.title || "Explore findings and query the archive" },
            ].map(({ to, icon: Icon, title, detail }) => (
              <Link key={to} to={to} className="apex-tool">
                <span className="apex-tool-icon"><Icon size={17} /></span>
                <span className="min-w-0"><strong>{title}</strong><span className="truncate">{detail}</span></span>
                <ArrowRight size={15} className="apex-tool-arrow" />
              </Link>
            ))}
          </div>
        </section>
      </div>
    </div>
  );
};
