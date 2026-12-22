import React, { useCallback, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ArrowRight, Cpu, Crosshair, Database, Map as MapIcon, Play, Radio, Sliders } from "lucide-react";
import { apiGet } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import type { ModelRecord, ResearchFinding } from "../types/apex";

export const CommandCentre: React.FC = () => {
  const { setSeason, setRoundNumber, setMode, racesError, refreshRaces } = useApex();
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

  if (loading) {
    return <div className="apex-panel p-8 text-xs font-mono-num text-[#94A3B8]">Initializing APEX Workstation Telemetry...</div>;
  }
  if (err || !data) {
    return (
      <div className="apex-panel p-6 border-[#EF4444]/40 text-xs text-[#F87171] space-y-2">
        <div>Backend unavailable or error: {err}. Verify FastAPI server is running on port 8000.</div>
        <button
          onClick={() => {
            if (racesError) refreshRaces();
            loadOverview();
          }}
          className="px-3 py-1 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[#EDF2F7]"
        >
          Retry
        </button>
      </div>
    );
  }

  const scope = data.historical_scope || {};
  const counts = data.analytical_counts || {};
  const opModels: ModelRecord[] = data.operational_models || [];
  const research: ResearchFinding[] = data.featured_research || [];
  const recentRaces: any[] = data.recent_processed_races || [];

  return (
    <div className="space-y-5">
      {/* Hero Banner */}
      <div className="apex-panel p-5 flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2 mb-1.5">
            <span className="w-2 h-2 rounded-full bg-[#00D2BE]" />
            <span className="apex-label text-[#00D2BE]">APEX MOTORSPORT INTELLIGENCE WORKSTATION</span>
          </div>
          <h1 className="text-xl font-semibold tracking-tight text-[#EDF2F7]">
            Historical, Predictive & Live Formula 1 Decision Support ({scope.min_season || 2022}–{scope.max_season || 2026})
          </h1>
          <p className="text-xs text-[#94A3B8] mt-1 max-w-2xl">
            Every probability, overtake autopsy, and counterfactual simulation is backed by verified FastF1 telemetry,
            Jolpica historical classifications, and strictly zero-leakage validated models.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <button
            onClick={() => {
              setMode("LIVE");
              nav("/live");
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#EF4444]/15 border border-[#EF4444]/40 text-[#F87171] hover:bg-[#EF4444]/25 text-xs font-medium"
          >
            <Radio className="w-3.5 h-3.5" /> Live Pit Wall & Emulator
          </button>
          <button
            onClick={() => {
              setMode("SIMLAB");
              nav("/strategy");
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#00D2BE]/15 border border-[#00D2BE]/40 text-[#00D2BE] hover:bg-[#00D2BE]/25 text-xs font-medium"
          >
            <Sliders className="w-3.5 h-3.5" /> Strategy & Pit Wall
          </button>
          <button
            onClick={() => nav("/predictive")}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-[#141920] border border-[#2C3746] text-[#EDF2F7] hover:border-[#00D2BE] text-xs font-medium"
          >
            <Cpu className="w-3.5 h-3.5 text-[#00D2BE]" /> Backtesting Lab
          </button>
        </div>
      </div>

      {/* Measured Coverage Strip */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-3">
        {[
          { label: "COMPLETED GPs", value: scope.completed_races ?? 0, sub: `${scope.total_races ?? 0} scheduled` },
          { label: "TELEMETRY RACES", value: counts.telemetry_races ?? 0, sub: `${counts.lap_supported_races ?? 0} lap-processed` },
          { label: "LAPS INDEXED", value: (counts.laps_stored ?? 0).toLocaleString(), sub: "DuckDB + Parquet" },
          { label: "ENCOUNTERS", value: counts.competitive_encounters ?? 0, sub: "Discrete <2.2s battles" },
          { label: "GENUINE OVERTAKES", value: counts.genuine_overtakes ?? 0, sub: `${counts.total_position_exchanges ?? 0} total swaps` },
          { label: "INCIDENTS", value: counts.incidents_classified ?? 0, sub: `${counts.circuits_registered ?? 0} circuits` },
        ].map((kpi) => (
          <div key={kpi.label} className="apex-panel p-3.5">
            <div className="apex-label">{kpi.label}</div>
            <div className="text-xl font-mono-num font-bold text-[#EDF2F7] mt-1">{kpi.value}</div>
            <div className="text-[11px] text-[#64748B] mt-0.5">{kpi.sub}</div>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        {/* Telemetry-Processed Races Workbench */}
        <div className="xl:col-span-2 apex-panel overflow-hidden">
          <div className="px-4 py-2.5 border-b border-[#1E2631] flex items-center justify-between">
            <div>
              <span className="apex-label">PROCESSED HISTORICAL SESSIONS</span>
              <h2 className="text-sm font-semibold text-[#EDF2F7]">Select Race for Full Reconstruction & Autopsy</h2>
            </div>
            <button onClick={() => nav("/atlas")} className="text-xs text-[#00D2BE] hover:underline flex items-center gap-1">
              Full 2022–2026 Atlas <ArrowRight className="w-3 h-3" />
            </button>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-xs">
              <thead className="bg-[#080A0D] text-[#64748B] font-mono-num text-[10px] uppercase">
                <tr>
                  <th className="text-left px-3 py-2">Season / Rnd</th>
                  <th className="text-left px-3 py-2">Grand Prix</th>
                  <th className="text-right px-3 py-2">Laps</th>
                  <th className="text-left px-3 py-2">Readiness</th>
                  <th className="text-right px-3 py-2">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[#1E2631]/70">
                {recentRaces.map((r) => (
                  <tr key={`${r.season}-${r.round_number}`} className="hover:bg-[#141920]/60">
                    <td className="px-3 py-2 font-mono-num text-[#94A3B8]">
                      {r.season} R{String(r.round_number).padStart(2, "0")}
                    </td>
                    <td className="px-3 py-2 font-medium text-[#EDF2F7]">{r.race_name}</td>
                    <td className="px-3 py-2 text-right font-mono-num text-[#94A3B8]">{r.lap_rows}</td>
                    <td className="px-3 py-2">
                      <StatusBadge status={r.has_telemetry ? "FULLY_SUPPORTED" : "PARTIALLY_SUPPORTED"} />
                    </td>
                    <td className="px-3 py-2 text-right space-x-1.5 whitespace-nowrap">
                      <button
                        onClick={() => {
                          setSeason(r.season);
                          setRoundNumber(r.round_number);
                          nav("/replay");
                        }}
                        className="px-2 py-0.5 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[11px] inline-flex items-center gap-1"
                      >
                        <Play className="w-2.5 h-2.5 text-[#00D2BE]" /> Replay
                      </button>
                      <button
                        onClick={() => {
                          setSeason(r.season);
                          setRoundNumber(r.round_number);
                          nav("/autopsy");
                        }}
                        className="px-2 py-0.5 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[11px] inline-flex items-center gap-1"
                      >
                        <Crosshair className="w-2.5 h-2.5 text-[#F59E0B]" /> Autopsy
                      </button>
                    </td>
                  </tr>
                ))}
                {recentRaces.length === 0 && (
                  <tr>
                    <td colSpan={5} className="px-4 py-6 text-center text-[#94A3B8]">
                      Historical acquisition or analytical processing is running. Check Observatory for worker progress.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </div>

        {/* Operational Models & Research Highlights */}
        <div className="space-y-4">
          <div className="apex-panel p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="apex-label">OPERATIONAL PREDICTIVE SUITE</span>
              <button onClick={() => nav("/tournament")} className="text-[11px] text-[#00D2BE] hover:underline">
                Tournament ({data.total_models})
              </button>
            </div>
            <div className="space-y-2">
              {opModels.map((m) => (
                <div key={m.model_id} className="apex-well p-2.5">
                  <div className="flex items-center justify-between">
                    <span className="font-mono-num text-xs font-semibold text-[#EDF2F7]">{m.model_id}</span>
                    <StatusBadge status={m.stage} />
                  </div>
                  <div className="text-[11px] text-[#94A3B8] mt-1 flex items-center justify-between font-mono-num">
                    <span>Target: {m.target}</span>
                    <span>
                      {m.metrics?.roc_auc != null
                        ? `AUC ${m.metrics.roc_auc} · Brier ${m.metrics.brier_score ?? "--"}`
                        : m.metrics?.mae_ms != null
                          ? `MAE ${m.metrics.mae_ms} ms`
                          : "Metrics pending"}
                    </span>
                  </div>
                </div>
              ))}
              {opModels.length === 0 && (
                <div className="text-xs text-[#94A3B8]">No operational models trained yet.</div>
              )}
            </div>
          </div>

          <div className="apex-panel p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="apex-label">REPRODUCIBLE RESEARCH</span>
              <button onClick={() => nav("/research")} className="text-[11px] text-[#00D2BE] hover:underline">
                Library
              </button>
            </div>
            <div className="space-y-2">
              {research.map((f) => (
                <div
                  key={f.finding_id}
                  onClick={() => nav("/research")}
                  className="apex-well p-2.5 cursor-pointer hover:border-[#2C3746] transition-colors"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-mono-num text-[10px] text-[#00D2BE]">{f.finding_id}</span>
                    <StatusBadge status={f.validation_status} />
                  </div>
                  <div className="text-xs font-medium text-[#EDF2F7] mt-1">{f.title}</div>
                  <div className="text-[11px] text-[#94A3B8] mt-0.5 line-clamp-2">{f.executive_summary}</div>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
};
