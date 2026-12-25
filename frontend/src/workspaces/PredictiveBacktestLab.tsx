import React, { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { apiGet } from "../api/client";
import { AnimatedNumber } from "../components/AnimatedNumber";
import { InfoTooltip, MetricLabel } from "../components/InfoTooltip";
import { StatusBadge } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import type { ModelRecord } from "../types/apex";
import { getTeamColor } from "../utils/teamColors";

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
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3 apex-enter">
        <div>
          <MetricLabel
            label="ZERO-LEAKAGE FORECASTING, CALIBRATION & CHRONOLOGICAL BACKTESTING"
            title="Predictive Validation Engine"
            tip="Strict point-in-time backtesting using only information available at the selected lap, paired with chronological holdout model audits."
          />
          <h1 className="text-base font-semibold text-[#FAFAFA] mt-0.5">
            {view === "backtest"
              ? `Historical Backtesting Laboratory ${season != null && roundNumber != null ? `(${season} R${String(roundNumber).padStart(2, "0")})` : "(No race selected)"}`
              : "Prediction Tournament & Model Release Gates"}
          </h1>
        </div>
        <div className="flex flex-wrap items-center gap-1.5 bg-[#09090B] p-1 rounded border border-[#26262E]">
          <button
            type="button"
            onClick={() => switchView("backtest")}
            aria-pressed={view === "backtest"}
            className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
              view === "backtest" ? "bg-[#E10600] text-white" : "text-[#A1A1AA] hover:text-[#FAFAFA]"
            }`}
          >
            Backtesting Lab
          </button>
          <button
            type="button"
            onClick={() => switchView("tournament")}
            aria-pressed={view === "tournament"}
            className={`px-3 py-1 rounded text-xs font-medium transition-colors ${
              view === "tournament" ? "bg-[#E10600] text-white" : "text-[#A1A1AA] hover:text-[#FAFAFA]"
            }`}
          >
            Tournament & Calibration
          </button>
        </div>
      </div>

      {view === "backtest" ? (
        <div className="space-y-4">
          {btError && (
            <div role="alert" className="apex-panel p-3 border-[#FF3333]/40 flex flex-wrap items-center justify-between gap-2 text-xs text-[#FF3333]">
              <span>{btError}</span>
              <button
                type="button"
                onClick={() => setBtRetry((n) => n + 1)}
                className="px-2.5 py-1 rounded bg-[#141418] border border-[#26262E] hover:border-[#E10600] text-[#FAFAFA]"
              >
                Retry
              </button>
            </div>
          )}
          {/* Lap Stepper */}
          <div className="apex-panel p-3.5 flex flex-wrap items-center justify-between gap-3 apex-enter apex-enter-next">
            <div className="flex items-center gap-2">
              <button
                type="button"
                aria-label="Previous lap"
                onClick={() => setLap((l) => Math.max(3, l - 1))}
                className="p-1.5 rounded bg-[#141418] border border-[#26262E] hover:border-[#E10600] transition-colors"
              >
                <ChevronLeft className="w-4 h-4" />
              </button>
              <span className="font-mono-num text-sm font-bold text-[#FAFAFA]">
                POINT-IN-TIME SNAPSHOT: <span className="text-[#E10600]">LAP {lap}</span>
              </span>
              <button
                type="button"
                aria-label="Next lap"
                onClick={() => setLap((l) => Math.min(Math.max(3, (bt?.max_lap || 65) - 1), l + 1))}
                className="p-1.5 rounded bg-[#141418] border border-[#26262E] hover:border-[#E10600] transition-colors"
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
              className="w-full sm:w-64 accent-[#E10600]"
            />
            {bt?.track_neutralised && <StatusBadge status="RESEARCH_ONLY" label="NEUTRALISED TRACK — ABSTAINING" />}
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
            {/* Overtake Forecasts vs Actual Outcomes */}
            <div className="apex-panel overflow-hidden apex-enter apex-enter-next">
              <div className="px-4 py-2.5 border-b border-[#26262E] flex items-center justify-between">
                <MetricLabel
                  label="3-LAP OVERTAKE FORECASTS VS ACTUAL OUTCOME"
                  tip="Evaluates in-race <3.5s battles strictly using prior-lap features, scoring predicted pass probabilities against actual outcomes 3 laps later."
                />
                <StatusBadge status="PREDICTED" />
              </div>
              <table className="w-full text-xs font-mono-num">
                <thead className="bg-[#09090B] text-[10px] text-[#71717A] uppercase border-b border-[#26262E]">
                  <tr>
                    <th className="px-3 py-2 text-left">Pair</th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Gap / Closing" tip="Live interval (s) and recent pace convergence rate (s/lap, positive = closing in)." />
                    </th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Pred P(Pass)" tip="Calibrated model probability of a pass within the next 3 green-flag laps (abstains during neutralizations)." />
                    </th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Observed" tip="Whether the attacking car completed a pass within 3 laps." />
                    </th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Brier Err" tip="Squared probability error (P - outcome)^2. Closer to 0.000 means tighter calibration." />
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#26262E]">
                  {(bt?.overtake_forecasts || []).map((f: any, i: number) => {
                    const stripe = getTeamColor(null, f.attacker);
                    return (
                      <tr key={i} className="hover:bg-[#1A1A20]/70">
                        <td
                          className="px-3 py-2 font-semibold whitespace-nowrap"
                          style={{ borderLeft: `3px solid ${stripe}` }}
                        >
                          <span className="text-[#00D67D]">{f.attacker}</span>{" "}
                          <span className="text-[#71717A]">&gt;</span>{" "}
                          <span className="text-[#FAFAFA]">{f.defender}</span>
                        </td>
                        <td className="px-3 py-2 text-right text-[#A1A1AA]">
                          {f.interval_s != null ? `${f.interval_s.toFixed(2)}s` : "--"} (
                          {f.closing_rate_s != null
                            ? `${f.closing_rate_s >= 0 ? "+" : ""}${f.closing_rate_s.toFixed(2)}`
                            : "--"}
                          )
                        </td>
                        <td className="px-3 py-2 text-right text-[#2D9CDB]" title={f.abstention_reason || undefined}>
                          {f.abstained ? "ABSTAIN" : f.predicted_prob != null ? `${(f.predicted_prob * 100).toFixed(1)}%` : "--"}
                        </td>
                        <td className="px-3 py-2 text-right">
                          <span className={f.actual_overtake_3laps ? "text-[#00D67D] font-bold" : "text-[#71717A]"}>
                            {f.actual_overtake_3laps ? "PASS" : "NO PASS"}
                          </span>
                        </td>
                        <td className="px-3 py-2 text-right text-[#A1A1AA]">
                          {f.brier_score != null ? f.brier_score.toFixed(3) : "--"}
                        </td>
                      </tr>
                    );
                  })}
                  {(bt?.overtake_forecasts || []).length === 0 && (
                    <tr>
                      <td colSpan={5} className="px-4 py-6 text-center text-[#A1A1AA]">
                        No eligible green-flag &lt;3.5s battles at Lap {lap}. Step forward or back to inspect battles.
                      </td>
                    </tr>
                  )}
                </tbody>
              </table>
            </div>

            {/* Dynamic Top-10 Outcome Probabilities */}
            <div className="apex-panel overflow-hidden apex-enter apex-enter-next">
              <div className="px-4 py-2.5 border-b border-[#26262E] flex items-center justify-between">
                <MetricLabel
                  label="IN-RACE TOP-10 POINTS PROBABILITY VS ACTUAL FINISH"
                  tip="Real-time points finish likelihood given current track position, stint age, and remaining laps."
                />
                <span className="text-[10px] font-mono-num text-[#71717A]">Lap {lap} state</span>
              </div>
              <div className="max-h-[380px] overflow-y-auto apex-scrollbar">
                <table className="w-full text-xs font-mono-num">
                  <thead className="sticky top-0 z-10 bg-[#09090B] text-[10px] text-[#71717A] uppercase border-b border-[#26262E]">
                    <tr>
                      <th className="px-3 py-2 text-left">Cur P</th>
                      <th className="px-3 py-2 text-left">Driver</th>
                      <th className="px-3 py-2 text-right">
                        <MetricLabel label="P(Top 10)" tip="Forecasted probability of finishing P1–P10 in the points." />
                      </th>
                      <th className="px-3 py-2 text-right">
                        <MetricLabel label="Actual Fin" tip="Official final race classification achieved at chequered flag." />
                      </th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[#26262E]">
                    {(bt?.outcome_forecasts || []).map((o: any) => {
                      const stripe = getTeamColor(null, o.driver_code);
                      const pct = Math.max(0, Math.min(100, Number(o.top10_prob || 0) * 100));
                      return (
                        <tr key={o.driver_code} className="hover:bg-[#1A1A20]/70">
                          <td className="px-3 py-1.5 text-[#A1A1AA]">P{o.current_position}</td>
                          <td
                            className="px-3 py-1.5 font-semibold text-[#FAFAFA]"
                            style={{ borderLeft: `3px solid ${stripe}` }}
                          >
                            {o.driver_code}
                          </td>
                          <td className="px-3 py-1.5">
                            <div className="flex items-center justify-end gap-2">
                              <div className="w-16 h-1.5 bg-[#26262E] rounded overflow-hidden hidden sm:block">
                                <div
                                  className="h-full origin-left apex-bar-sweep"
                                  style={{
                                    width: `${pct.toFixed(1)}%`,
                                    backgroundColor: pct >= 55 ? "#00D67D" : pct >= 25 ? "#2D9CDB" : "#71717A",
                                  }}
                                />
                              </div>
                              <span className="text-right text-[#2D9CDB] w-12">{pct.toFixed(1)}%</span>
                            </div>
                          </td>
                          <td className={`px-3 py-1.5 text-right font-semibold ${o.actual_top10 ? "text-[#00D67D]" : "text-[#71717A]"}`}>
                            P{o.actual_final_pos}
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </div>
      ) : (
        <div className="space-y-4">
          {tournamentError && (
            <div role="alert" className="apex-panel p-3 border-[#FF3333]/40 flex flex-wrap items-center justify-between gap-2 text-xs text-[#FF3333]">
              <span>{tournamentError}</span>
              <button
                type="button"
                onClick={() => setTournamentRetry((n) => n + 1)}
                className="px-2.5 py-1 rounded bg-[#141418] border border-[#26262E] hover:border-[#E10600] text-[#FAFAFA]"
              >
                Retry
              </button>
            </div>
          )}
          {/* Tournament Table */}
          <div className="apex-panel overflow-hidden apex-enter apex-enter-next">
            <div className="px-4 py-2.5 border-b border-[#26262E] flex items-center justify-between">
              <MetricLabel
                label="CHRONOLOGICAL HOLDOUT TOURNAMENT LEADERBOARD"
                tip="Trained and scored strictly in race-grouped chronological order with automated causality leakage verification."
              />
              <span className="text-[11px] font-mono-num text-[#00D67D]">Strict Race-Grouped Split + Causality Audit</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs font-mono-num">
                <thead className="bg-[#09090B] text-[10px] text-[#71717A] uppercase border-b border-[#26262E]">
                  <tr>
                    <th className="px-3 py-2 text-left">Model ID</th>
                    <th className="px-3 py-2 text-left">Target</th>
                    <th className="px-3 py-2 text-left">Family</th>
                    <th className="px-3 py-2 text-left">Stage</th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="ROC-AUC / MAE" tip="Classification discrimination (higher better) or regression Mean Absolute Error in ms (lower better)." />
                    </th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="Brier / RMSE" tip="Probabilistic Brier score or Root Mean Squared Error (lower better)." />
                    </th>
                    <th className="px-3 py-2 text-right">
                      <MetricLabel label="ECE / PI80" tip="Expected Calibration Error (lower better) or 80% Prediction Interval empirical coverage." />
                    </th>
                    <th className="px-3 py-2 text-right">Latency</th>
                    <th className="px-3 py-2 text-center">
                      <MetricLabel label="Leakage" tip="Automated test proving zero future-race, post-finish, or target-leaking features enter the model." />
                    </th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[#26262E]">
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
                      className={`cursor-pointer hover:bg-[#1A1A20]/70 focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-inset focus-visible:ring-[#E10600] ${
                        selectedModelId === m.model_id ? "bg-[#E10600]/10 border-l-2 border-l-[#E10600]" : ""
                      }`}
                    >
                      <td className="px-3 py-2 font-semibold text-[#FAFAFA]">{m.model_id}</td>
                      <td className="px-3 py-2 text-[#A1A1AA]">{m.target}</td>
                      <td className="px-3 py-2 text-[#A1A1AA]">{m.model_family}</td>
                      <td className="px-3 py-2"><StatusBadge status={m.stage} /></td>
                      <td className="px-3 py-2 text-right text-[#C084FC]">
                        {m.metrics?.roc_auc != null ? m.metrics.roc_auc.toFixed(4) : m.metrics?.mae_ms != null ? `${m.metrics.mae_ms} ms` : "--"}
                      </td>
                      <td className="px-3 py-2 text-right text-[#FAFAFA]">
                        {m.metrics?.brier_score != null ? m.metrics.brier_score.toFixed(4) : m.metrics?.rmse_ms != null ? `${m.metrics.rmse_ms} ms` : "--"}
                      </td>
                      <td className="px-3 py-2 text-right text-[#A1A1AA]">
                        {m.metrics?.ece != null ? m.metrics.ece.toFixed(4) : `${((m.metrics?.pi80_coverage || 0) * 100).toFixed(1)}%`}
                      </td>
                      <td className="px-3 py-2 text-right text-[#71717A]">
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
                <div className="apex-panel p-4 space-y-2 apex-enter apex-enter-3">
                  <div className="flex items-center justify-between">
                    <MetricLabel
                      label={`PROBABILITY CALIBRATION RELIABILITY DIAGRAM (${sel.model_id})`}
                      tip="Compares forecasted probabilities against observed empirical frequencies; closer to the dashed diagonal means honest probability calibration."
                    />
                    <span className="font-mono-num text-[11px] text-[#2D9CDB]">ECE: {sel.metrics?.ece ?? "--"}</span>
                  </div>
                  {curve.length > 0 ? (
                    <svg viewBox="0 0 360 200" className="w-full h-auto apex-well p-1">
                      <line x1="36" y1="175" x2="340" y2="15" stroke="#52525B" strokeDasharray="4 4" strokeWidth="1" />
                      <polyline
                        key={`cal-${sel.model_id}`}
                        fill="none"
                        stroke="#2D9CDB"
                        strokeWidth="2.2"
                        className="apex-trace-draw"
                        points={curve.map((pt) => `${36 + pt.mean_pred * 304},${175 - pt.empirical_freq * 160}`).join(" ")}
                      />
                      {curve.map((pt, i) => (
                        <circle
                          key={i}
                          cx={36 + pt.mean_pred * 304}
                          cy={175 - pt.empirical_freq * 160}
                          r={Math.min(7, Math.max(3, Math.sqrt(pt.count) * 0.45))}
                          fill="#E10600"
                          stroke="#FAFAFA"
                          strokeWidth="1"
                        />
                      ))}
                      <text x="180" y="194" textAnchor="middle" fontSize="9" fill="#71717A" fontFamily="JetBrains Mono">Predicted Probability</text>
                      <text x="12" y="95" textAnchor="middle" fontSize="9" fill="#71717A" fontFamily="JetBrains Mono" transform="rotate(-90 12 95)">Empirical Freq</text>
                    </svg>
                  ) : (
                    <div className="apex-well p-6 text-xs text-[#71717A] text-center">Regression target — see MAE & 80% PI Coverage metrics.</div>
                  )}
                </div>

                <div className="apex-panel p-4 space-y-2 apex-enter apex-enter-3">
                  <MetricLabel
                    label={`PERMUTATION FEATURE ATTRIBUTIONS (${sel.model_id})`}
                    tip="Drop in holdout predictive accuracy when each feature column is randomly shuffled — isolates true predictive drivers."
                  />
                  {Object.keys(imps).length > 0 ? (
                    <div className="space-y-1.5">
                      {Object.entries(imps)
                        .sort((a, b) => b[1] - a[1])
                        .slice(0, 8)
                        .map(([feat, val]) => (
                          <div key={feat} className="flex items-center gap-2 text-xs font-mono-num">
                            <span className="w-40 truncate text-[#A1A1AA]">{feat}</span>
                            <div className="flex-1 h-2 bg-[#09090B] border border-[#26262E] rounded overflow-hidden">
                              <div
                                className="h-full bg-[#00D67D] origin-left apex-bar-sweep"
                                style={{ width: `${Math.min(100, val * 100 * 2.5)}%` }}
                              />
                            </div>
                            <span className="w-12 text-right text-[#FAFAFA]">{(val * 100).toFixed(1)}%</span>
                          </div>
                        ))}
                    </div>
                  ) : (
                    <div className="apex-well p-6 text-xs text-[#71717A]">{sel.notes}</div>
                  )}
                </div>
              </div>
            );
          })()}

          {/* Prospective Live Forecast Ledger Summary */}
          {prospective && (
            <div className="apex-panel p-4 apex-enter apex-enter-4">
              <div className="mb-2">
                <MetricLabel
                  label="IMMUTABLE PROSPECTIVE FORECAST LEDGER (EMULATOR & LIVE)"
                  tip="Append-only record of live/emulated predictions logged before race outcomes were known."
                />
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-xs font-mono-num">
                <div className="apex-well p-2.5">
                  <div className="apex-label">LOGGED FORECASTS</div>
                  <div className="text-lg font-bold text-[#FAFAFA] mt-0.5">
                    <AnimatedNumber value={prospective.total_logged} />
                  </div>
                </div>
                <div className="apex-well p-2.5">
                  <div className="apex-label">OUTCOMES SCORED</div>
                  <div className="text-lg font-bold text-[#00D67D] mt-0.5">
                    <AnimatedNumber value={prospective.scored_count} />
                  </div>
                </div>
                <div className="apex-well p-2.5">
                  <div className="apex-label">PROSPECTIVE BRIER</div>
                  <div className="text-lg font-bold text-[#2D9CDB] mt-0.5">{prospective.mean_brier_score ?? "--"}</div>
                </div>
                <div className="apex-well p-2.5">
                  <div className="apex-label">ACCURACY</div>
                  <div className="text-lg font-bold text-[#FAFAFA] mt-0.5">
                    {prospective.threshold_accuracy != null ? `${(prospective.threshold_accuracy * 100).toFixed(1)}%` : "--"}
                  </div>
                </div>
              </div>
            </div>
          )}

          {/* Untouched External Codex Audit Holdout & Cryptographic Hash Chain */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 apex-enter apex-enter-last">
            {codexHoldout?.quarantined_races && (
              <div className="apex-panel p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <MetricLabel
                    label="QUARANTINED EXTERNAL CODEX AUDIT HOLDOUT"
                    tip="External races sealed from training/tuning with cryptographic SHA-256 dataset fingerprints."
                  />
                  <StatusBadge status="VALIDATED" label={`${codexHoldout.quarantined_races.length} RACES LOCKED`} />
                </div>
                <div className="font-mono-num text-[#A1A1AA]">
                  Races: <span className="text-[#FAFAFA]">{codexHoldout.quarantined_races.join(", ")}</span>
                </div>
                <div className="font-mono-num text-[11px] text-[#71717A]">
                  Untouched Rows: {codexHoldout.row_counts?.overtake_rows} ovt · {codexHoldout.row_counts?.laptime_rows} lap · {codexHoldout.row_counts?.outcome_rows} out
                </div>
                <div className="font-mono-num text-[10px] text-[#71717A] truncate">
                  SHA256(ovt): {codexHoldout.sha256_fingerprints?.overtake}
                </div>
              </div>
            )}
            {hashChain && (
              <div className="apex-panel p-4 space-y-2 text-xs">
                <div className="flex items-center justify-between">
                  <MetricLabel
                    label="HASH-CHAINED PROSPECTIVE AUDIT LEDGER"
                    tip="Cryptographic SHA-256 chain linking every forecast entry to prove tamper-free chronological ordering."
                  />
                  <StatusBadge status={hashChain.valid ? "VALIDATED" : "UNAVAILABLE"} label={hashChain.valid ? "CHAIN INTACT" : "BROKEN"} />
                </div>
                <div className="font-mono-num text-[#A1A1AA]">
                  Chained Forecast Records Verified: <strong className="text-[#00D67D]">{hashChain.verified_count ?? 0}</strong>
                </div>
                <div className="font-mono-num text-[10px] text-[#71717A] truncate">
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
