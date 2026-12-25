import React, { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { apiGet } from "../api/client";
import { StatusBadge } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import type { ModelRecord } from "../types/apex";

export const PredictiveBacktestLab: React.FC<{ defaultView?: "backtest" | "tournament" }> = ({ defaultView = "backtest" }) => {
  const { season, roundNumber } = useApex();
  const nav = useNavigate();
  const [view, setView] = useState<"backtest" | "tournament">(defaultView);
  const [lap, setLap] = useState(18);
  const [bt, setBt] = useState<any>(null);
  const [models, setModels] = useState<ModelRecord[]>([]);
  const [selectedModelId, setSelectedModelId] = useState<string | null>(null);
  const [prospective, setProspective] = useState<any>(null);
  const [codexHoldout, setCodexHoldout] = useState<any>(null);
  const [hashChain, setHashChain] = useState<any>(null);
  const [btError, setBtError] = useState<string | null>(null);
  const [tournamentError, setTournamentError] = useState<string | null>(null);
  const [btRetry, setBtRetry] = useState(0);
  const [tournamentRetry, setTournamentRetry] = useState(0);
  const skipNextFetchKeyRef = useRef<string | null>(null);

  useEffect(() => {
    setView(defaultView);
  }, [defaultView]);

  useEffect(() => {
    const ctrl = new AbortController();
    const errs: string[] = [];
    const recordErr = (label: string) => (e: any) => {
      if (e?.name === "AbortError" || ctrl.signal.aborted) return;
      errs.push(`${label}: ${e?.message || "request failed"}`);
      setTournamentError(errs.join(" · "));
    };
    setTournamentError(null);
    apiGet("/predictive/models", ctrl.signal)
      .then((r) => {
        if (ctrl.signal.aborted) return;
        const list: ModelRecord[] = r.models || [];
        setModels(list);
        const op =
          list.find((m) => m.stage === "OPERATIONAL" && m.metrics?.calibration_curve && m.metrics?.feature_importances && Object.keys(m.metrics.feature_importances).length > 0) ||
          list.find((m) => m.stage === "OPERATIONAL" && m.metrics?.calibration_curve);
        if (op) setSelectedModelId(op.model_id);
        else if (list.length > 0) setSelectedModelId(list[0].model_id);
      })
      .catch(recordErr("Models"));
    apiGet("/predictive/prospective", ctrl.signal)
      .then((r) => {
        if (!ctrl.signal.aborted) setProspective(r);
      })
      .catch(recordErr("Prospective ledger"));
    apiGet("/predictive/codex-audit-holdout", ctrl.signal)
      .then((r) => {
        if (!ctrl.signal.aborted) setCodexHoldout(r);
      })
      .catch(recordErr("Audit holdout"));
    apiGet("/predictive/hash-chain", ctrl.signal)
      .then((r) => {
        if (!ctrl.signal.aborted) setHashChain(r);
      })
      .catch(recordErr("Hash chain"));
    return () => ctrl.abort();
  }, [tournamentRetry]);

  useEffect(() => {
    if (season == null || roundNumber == null || view !== "backtest") {
      if (season == null || roundNumber == null) setBt(null);
      return;
    }
    const reqKey = `${season}:${roundNumber}:${lap}`;
    if (skipNextFetchKeyRef.current === reqKey) {
      skipNextFetchKeyRef.current = null;
      return;
    }
    const ctrl = new AbortController();
    setBt(null);
    setBtError(null);
    apiGet(`/predictive/backtest?season=${season}&round_number=${roundNumber}&lap_number=${lap}`, ctrl.signal)
      .then((res) => {
        if (ctrl.signal.aborted) return;
        setBt(res);
        const maxLapNum = res?.max_lap != null && Number.isFinite(Number(res.max_lap)) ? Number(res.max_lap) : null;
        const maxValid = maxLapNum != null ? Math.max(3, Math.floor(maxLapNum) - 1) : null;
        const resLapNum = res?.lap_number != null && Number.isFinite(Number(res.lap_number)) ? Math.round(Number(res.lap_number)) : null;
        const targetLap =
          resLapNum != null
            ? Math.max(3, maxValid != null ? Math.min(maxValid, resLapNum) : resLapNum)
            : maxValid != null
              ? Math.max(3, Math.min(maxValid, lap))
              : lap;
        if (targetLap !== lap) {
          skipNextFetchKeyRef.current = `${season}:${roundNumber}:${targetLap}`;
          setLap(targetLap);
        }
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setBt(null);
          setBtError(e?.message || "Failed to load backtest snapshot");
        }
      });
    return () => ctrl.abort();
  }, [season, roundNumber, lap, view, btRetry]);

  const switchView = (next: "backtest" | "tournament") => {
    setView(next);
    nav(next === "tournament" ? "/tournament" : "/predictive");
  };

  return (
    <div className="space-y-4">
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label">ZERO-LEAKAGE FORECASTING, CALIBRATION & CHRONOLOGICAL BACKTESTING</span>
          <h1 className="text-base font-semibold text-[#EDF2F7]">
            {view === "backtest"
              ? `Historical Backtesting Laboratory ${season != null && roundNumber != null ? `(${season} R${String(roundNumber).padStart(2, "0")})` : "(No race selected)"}`
              : "Prediction Tournament & Model Release Gates"}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 bg-[#080A0D] p-1 rounded border border-[#1E2631]">
          <button
            type="button"
            onClick={() => switchView("backtest")}
            className={`px-3 py-1 rounded text-xs font-medium ${view === "backtest" ? "bg-[#00D2BE]/15 text-[#00D2BE]" : "text-[#94A3B8]"}`}
          >
            Backtesting Lab
          </button>
          <button
            type="button"
            onClick={() => switchView("tournament")}
            className={`px-3 py-1 rounded text-xs font-medium ${view === "tournament" ? "bg-[#00D2BE]/15 text-[#00D2BE]" : "text-[#94A3B8]"}`}
          >
            Tournament & Calibration
          </button>
        </div>
      </div>

      {view === "backtest" ? (
        <div className="space-y-4">
          {btError && (
            <div role="alert" className="apex-panel p-3 border-[#EF4444]/40 flex flex-wrap items-center justify-between gap-2 text-xs text-[#F87171]">
              <span>{btError}</span>
              <button
                type="button"
                onClick={() => setBtRetry((n) => n + 1)}
                className="px-2.5 py-1 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[#EDF2F7]"
              >
                Retry
              </button>
            </div>
          )}
          {/* Lap Stepper */}
          <div className="apex-panel p-3.5 flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2">
              <button
                type="button"
                aria-label="Previous lap"
                onClick={() => setLap((l) => Math.max(3, l - 1))}
                className="p-1.5 rounded bg-[#141920] border border-[#1E2631] hover:border-[#00D2BE]"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="font-mono-num text-sm font-bold text-[#00D2BE]">POINT-IN-TIME SNAPSHOT: LAP {lap}</span>
              <button
                type="button"
                aria-label="Next lap"
                onClick={() => setLap((l) => Math.min(Math.max(3, (bt?.max_lap || 65) - 1), l + 1))}
                className="p-1.5 rounded bg-[#141920] border border-[#1E2631] hover:border-[#00D2BE]"
              >
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
            <input
              type="range"
              aria-label="Select backtest lap"
              min={3}
              max={Math.max(4, (bt?.max_lap || 55) - 1)}
              value={Math.max(3, Math.min(Math.max(4, (bt?.max_lap || 55) - 1), lap))}
              onChange={(e) => setLap(Number(e.target.value))}
              className="w-full sm:w-64 accent-[#00D2BE]"
            />
            {bt?.track_neutralised && <StatusBadge status="RESEARCH_ONLY" label="NEUTRALISED TRACK — ABSTAINING" />}
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            {/* Overtake Forecasts vs Actual Outcomes */}
            <div className="apex-panel overflow-hidden">
              <div className="px-4 py-2.5 border-b border-[#1E2631] flex items-center justify-between">
                <span className="apex-label">3-LAP OVERTAKE FORECASTS VS ACTUAL OUTCOME</span>
                <StatusBadge status="PREDICTED" />
              </div>
              <table className="w-full text-xs font-mono-num">
                <thead className="bg-[#080A0D] text-[10px] text-[#64748B] uppercase">
                  <tr>
                    <th className="px-3 py-2 text-left">Pair</th>
                    <th className="px-3 py-2 text-right">Gap / Closing</th>
                    <th className="px-3 py-2 text-right">Pred P(Pass)</th>
                    <th className="px-3 py-2 text-right">Observed</th>
                    <th className="px-3 py-2 text-right">Brier Err</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1E2631]/60">
                  {(bt?.overtake_forecasts || []).map((f: any, i: number) => (
                    <tr key={i} className="hover:bg-[#141920]/60">
                      <td className="px-3 py-2 font-semibold">
                        <span className="text-[#00D2BE]">{f.attacker}</span> &gt; {f.defender}
                      </td>
                      <td className="px-3 py-2 text-right text-[#94A3B8]">
                        {f.interval_s != null ? `${f.interval_s.toFixed(2)}s` : "--"} (
                        {f.closing_rate_s != null
                          ? `${f.closing_rate_s >= 0 ? "+" : ""}${f.closing_rate_s.toFixed(2)}`
                          : "--"}
                        )
                      </td>
                      <td className="px-3 py-2 text-right text-[#38BDF8]" title={f.abstention_reason || undefined}>
                        {f.abstained ? "ABSTAIN" : f.predicted_prob != null ? `${(f.predicted_prob * 100).toFixed(1)}%` : "--"}
                      </td>
                      <td className="px-3 py-2 text-right">
                        <span className={f.actual_overtake_3laps ? "text-[#10B981] font-bold" : "text-[#64748B]"}>
                          {f.actual_overtake_3laps ? "PASS" : "NO PASS"}
                        </span>
                      </td>
                      <td className="px-3 py-2 text-right text-[#94A3B8]">
                        {f.brier_score != null ? f.brier_score.toFixed(3) : "--"}
                      </td>
                    </tr>
                  ))}
                  {(bt?.overtake_forecasts || []).length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-4 py-6 text-center text-[#94A3B8]">
                        No eligible green-flag &lt;3.5s battles at Lap {lap}. Step forward or back to inspect battles.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            {/* Dynamic Top-10 Outcome Probabilities */}
            <div className="apex-panel overflow-hidden">
              <div className="px-4 py-2.5 border-b border-[#1E2631] flex items-center justify-between">
                <span className="apex-label">IN-RACE TOP-10 POINTS PROBABILITY VS ACTUAL FINISH</span>
                <span className="text-[10px] font-mono-num text-[#64748B]">Lap {lap} state</span>
              </div>
              <div className="max-h-[380px] overflow-y-auto apex-scrollbar">
                <table className="w-full text-xs font-mono-num">
                  <thead className="bg-[#080A0D] text-[10px] text-[#64748B] uppercase">
                    <tr>
                      <th className="px-3 py-2 text-left">Cur P</th>
                      <th className="px-3 py-2 text-left">Driver</th>
                      <th className="px-3 py-2 text-right">P(Top 10)</th>
                      <th className="px-3 py-2 text-right">Actual Fin</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#1E2631]/60">
                    {(bt?.outcome_forecasts || []).map((o: any) => (
                      <tr key={o.driver_code} className="hover:bg-[#141920]/60">
                        <td className="px-3 py-1.5 text-[#94A3B8]">P{o.current_position}</td>
                        <td className="px-3 py-1.5 font-semibold text-[#EDF2F7]">{o.driver_code}</td>
                        <td className="px-3 py-1.5 text-right text-[#00D2BE]">{(o.top10_prob * 100).toFixed(1)}%</td>
                        <td className={`px-3 py-1.5 text-right ${o.actual_top10 ? "text-[#10B981]" : "text-[#64748B]"}`}>
                          P{o.actual_final_pos}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {tournamentError && (
            <div role="alert" className="apex-panel p-3 border-[#EF4444]/40 flex flex-wrap items-center justify-between gap-2 text-xs text-[#F87171]">
              <span>{tournamentError}</span>
              <button
                type="button"
                onClick={() => setTournamentRetry((n) => n + 1)}
                className="px-2.5 py-1 rounded bg-[#141920] border border-[#2C3746] hover:border-[#00D2BE] text-[#EDF2F7]"
              >
                Retry
              </button>
            </div>
          )}
          {/* Tournament Table */}
          <div className="apex-panel overflow-hidden">
            <div className="px-4 py-2.5 border-b border-[#1E2631] flex items-center justify-between">
              <span className="apex-label">CHRONOLOGICAL HOLDOUT TOURNAMENT LEADERBOARD</span>
              <span className="text-[11px] font-mono-num text-[#10B981]">Strict Race-Grouped Split + Causality Audit</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs font-mono-num">
                <thead className="bg-[#080A0D] text-[10px] text-[#64748B] uppercase">
                  <tr>
                    <th className="px-3 py-2 text-left">Model ID</th>
                    <th className="px-3 py-2 text-left">Target</th>
                    <th className="px-3 py-2 text-left">Family</th>
                    <th className="px-3 py-2 text-left">Stage</th>
                    <th className="px-3 py-2 text-right">ROC-AUC / MAE</th>
                    <th className="px-3 py-2 text-right">Brier / RMSE</th>
                    <th className="px-3 py-2 text-right">ECE / PI80</th>
                    <th className="px-3 py-2 text-right">Latency</th>
                    <th className="px-3 py-2 text-center">Leakage</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#1E2631]/60">
                  {models.map((m) => (
                    <tr
                      key={m.model_id}
                      tabIndex={0}
                      aria-selected={selectedModelId === m.model_id}
                      onClick={() => setSelectedModelId(m.model_id)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter" || e.key === " ") {
                          e.preventDefault();
                          setSelectedModelId(m.model_id);
                        }
                      }}
                      className={`cursor-pointer hover:bg-[#141920]/60 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[#00D2BE] ${
                        selectedModelId === m.model_id ? "bg-[#00D2BE]/10" : ""
                      }`}
                    >
                      <td className="px-3 py-2 font-semibold text-[#EDF2F7]">{m.model_id}</td>
                      <td className="px-3 py-2 text-[#94A3B8]">{m.target}</td>
                      <td className="px-3 py-2 text-[#94A3B8]">{m.model_family}</td>
                      <td className="px-3 py-2"><StatusBadge status={m.stage} /></td>
                      <td className="px-3 py-2 text-right text-[#00D2BE]">
                        {m.metrics?.roc_auc != null ? m.metrics.roc_auc.toFixed(4) : m.metrics?.mae_ms != null ? `${m.metrics.mae_ms} ms` : "--"}
                      </td>
                      <td className="px-3 py-2 text-right">
                        {m.metrics?.brier_score != null ? m.metrics.brier_score.toFixed(4) : m.metrics?.rmse_ms != null ? `${m.metrics.rmse_ms} ms` : "--"}
                      </td>
                      <td className="px-3 py-2 text-right text-[#94A3B8]">
                        {m.metrics?.ece != null ? m.metrics.ece.toFixed(4) : `${((m.metrics?.pi80_coverage || 0) * 100).toFixed(1)}%`}
                      </td>
                      <td className="px-3 py-2 text-right text-[#64748B]">
                        {m.metrics?.latency_ms != null ? `${m.metrics.latency_ms} ms` : "--"}
                      </td>
                      <td className="px-3 py-2 text-center">
                        <StatusBadge status={m.leakage_audit_passed ? "VALIDATED" : "UNAVAILABLE"} label={m.leakage_audit_passed ? "PASS" : "FAIL"} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Calibration Curve & Feature Importance Inspector */}
          {(() => {
            const sel = models.find((m) => m.model_id === selectedModelId);
            const curve: any[] = sel?.metrics?.calibration_curve || [];
            const imps: Record<string, number> = sel?.metrics?.feature_importances || {};
            if (!sel) return null;
            return (
              <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
                <div className="apex-panel p-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="apex-label">PROBABILITY CALIBRATION RELIABILITY DIAGRAM ({sel.model_id})</span>
                    <span className="font-mono-num text-[11px] text-[#00D2BE]">ECE: {sel.metrics?.ece ?? "--"}</span>
                  </div>
                  {curve.length > 0 ? (
                    <svg viewBox="0 0 360 200" className="w-full h-auto apex-well p-1">
                      <line x1="36" y1="175" x2="340" y2="15" stroke="#475569" strokeDasharray="4 4" strokeWidth="1" />
                      <polyline
                        fill="none"
                        stroke="#00D2BE"
                        strokeWidth="2"
                        points={curve.map((pt) => `${36 + pt.mean_pred * 304},${175 - pt.empirical_freq * 160}`).join(" ")}
                      />
                      {curve.map((pt, i) => (
                        <circle
                          key={i}
                          cx={36 + pt.mean_pred * 304}
                          cy={175 - pt.empirical_freq * 160}
                          r={Math.min(7, Math.max(3, Math.sqrt(pt.count) * 0.45))}
                          fill="#00D2BE"
                        />
                      ))}
                      <text x="180" y="194" textAnchor="middle" fontSize="9" fill="#64748B" fontFamily="JetBrains Mono">Predicted Probability</text>
                      <text x="12" y="95" textAnchor="middle" fontSize="9" fill="#64748B" fontFamily="JetBrains Mono" transform="rotate(-90 12 95)">Empirical Freq</text>
                    </svg>
                  ) : (
                    <div className="apex-well p-6 text-xs text-[#64748B] text-center">Regression target — see MAE & 80% PI Coverage metrics.</div>
                  )}
                </div>

                <div className="apex-panel p-4 space-y-2">
                  <div className="apex-label">PERMUTATION FEATURE ATTRIBUTIONS ({sel.model_id})</div>
                  {Object.keys(imps).length > 0 ? (
                    <div className="space-y-1.5">
                      {Object.entries(imps)
                        .sort((a, b) => b[1] - a[1])
                        .slice(0, 8)
                        .map(([feat, val]) => (
                          <div key={feat} className="flex items-center gap-2 text-xs font-mono-num">
                            <span className="w-40 truncate text-[#94A3B8]">{feat}</span>
                            <div className="flex-1 h-2 bg-[#080A0D] rounded overflow-hidden">
                              <div className="h-full bg-[#10B981]" style={{ width: `${Math.min(100, val * 100 * 2.5)}%` }} />
                            </div>
                            <span className="w-12 text-right">{(val * 100).toFixed(1)}%</span>
                          </div>
                        ))}
                    </div>
                  ) : (
                    <div className="apex-well p-6 text-xs text-[#64748B]">{sel.notes}</div>
                  )}
                </div>
              </div>
            );
          })()}

          {/* Prospective Live Forecast Ledger Summary */}
          {prospective && (
            <div className="apex-panel p-4">
              <div className="apex-label mb-2">IMMUTABLE PROSPECTIVE FORECAST LEDGER (EMULATOR & LIVE)</div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono-num">
                <div className="apex-well p-2.5"><div className="apex-label">LOGGED FORECASTS</div><div className="text-lg font-bold mt-0.5">{prospective.total_logged}</div></div>
                <div className="apex-well p-2.5"><div className="apex-label">OUTCOMES SCORED</div><div className="text-lg font-bold text-[#10B981] mt-0.5">{prospective.scored_count}</div></div>
                <div className="apex-well p-2.5"><div className="apex-label">PROSPECTIVE BRIER</div><div className="text-lg font-bold text-[#00D2BE] mt-0.5">{prospective.mean_brier_score ?? "--"}</div></div>
                <div className="apex-well p-2.5"><div className="apex-label">ACCURACY</div><div className="text-lg font-bold mt-0.5">{prospective.threshold_accuracy != null ? `${(prospective.threshold_accuracy * 100).toFixed(1)}%` : "--"}</div></div>
              </div>
            </div>
          )}

          {/* Untouched External Codex Audit Holdout & Cryptographic Hash Chain */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {codexHoldout?.quarantined_races && (
              <div className="apex-panel p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="apex-label">QUARANTINED EXTERNAL CODEX AUDIT HOLDOUT</span>
                  <StatusBadge status="VALIDATED" label={`${codexHoldout.quarantined_races.length} RACES LOCKED`} />
                </div>
                <div className="font-mono-num text-[#94A3B8]">
                  Races: <span className="text-[#EDF2F7]">{codexHoldout.quarantined_races.join(", ")}</span>
                </div>
                <div className="font-mono-num text-[11px] text-[#64748B]">
                  Untouched Rows: {codexHoldout.row_counts?.overtake_rows} ovt · {codexHoldout.row_counts?.laptime_rows} lap · {codexHoldout.row_counts?.outcome_rows} out
                </div>
                <div className="font-mono-num text-[10px] text-[#64748B] truncate">
                  SHA256(ovt): {codexHoldout.sha256_fingerprints?.overtake}
                </div>
              </div>
            )}
            {hashChain && (
              <div className="apex-panel p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <span className="apex-label">HASH-CHAINED PROSPECTIVE AUDIT LEDGER</span>
                  <StatusBadge status={hashChain.valid ? "VALIDATED" : "UNAVAILABLE"} label={hashChain.valid ? "CHAIN INTACT" : "BROKEN"} />
                </div>
                <div className="font-mono-num text-[#94A3B8]">
                  Chained Forecast Records Verified: <strong className="text-[#00D2BE]">{hashChain.verified_count ?? 0}</strong>
                </div>
                <div className="font-mono-num text-[10px] text-[#64748B] truncate">
                  Head Digest: {hashChain.head_hash || "GENESIS"}
                </div>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
};
