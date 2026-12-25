import React, { useEffect, useRef, useState } from "react";
import { Play } from "lucide-react";
import { apiGet, apiPost } from "../api/client";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";

export interface ParsedStrategyInputs {
  fromLap: number;
  pitLap1: number;
  pitLap2: number | null;
  pitLoss: number;
  scProb: number;
  degMult: number;
}

export function parseStrategyInputs(drafts: {
  fromLap: string;
  pitLap1: string;
  pitLap2: string;
  pitLoss: string;
  scProb: string;
  degMult: string;
}): { ok: true; value: ParsedStrategyInputs } | { ok: false; error: string } {
  const parseRequiredNum = (raw: string, label: string): number | string => {
    const trimmed = raw.trim();
    if (!trimmed) return `${label} is required.`;
    const n = Number(trimmed);
    if (!Number.isFinite(n)) return `${label} must be a valid number.`;
    return n;
  };
  const fromRaw = parseRequiredNum(drafts.fromLap, "Decision lap");
  if (typeof fromRaw === "string") return { ok: false, error: fromRaw };
  const pit1Raw = parseRequiredNum(drafts.pitLap1, "Stop 1 lap");
  if (typeof pit1Raw === "string") return { ok: false, error: pit1Raw };
  const lossRaw = parseRequiredNum(drafts.pitLoss, "Pit loss");
  if (typeof lossRaw === "string") return { ok: false, error: lossRaw };
  const scRaw = parseRequiredNum(drafts.scProb, "SC probability");
  if (typeof scRaw === "string") return { ok: false, error: scRaw };
  const degRaw = parseRequiredNum(drafts.degMult, "Degradation multiplier");
  if (typeof degRaw === "string") return { ok: false, error: degRaw };

  const fromLap = Math.max(1, Math.min(100, Math.round(fromRaw)));
  const pitLap1 = Math.max(1, Math.min(100, Math.round(pit1Raw)));

  let pitLap2: number | null = null;
  if (drafts.pitLap2.trim() !== "") {
    const p2 = Number(drafts.pitLap2.trim());
    if (!Number.isFinite(p2)) return { ok: false, error: "Stop 2 lap must be a valid number." };
    const rounded2 = Math.round(p2);
    if (rounded2 < 1 || rounded2 > 100) return { ok: false, error: "Stop 2 lap must be between 1 and 100." };
    if (rounded2 !== pitLap1) pitLap2 = rounded2;
  }

  return {
    ok: true,
    value: {
      fromLap,
      pitLap1,
      pitLap2,
      pitLoss: Math.max(10, Math.min(45, lossRaw)),
      scProb: Math.max(0, Math.min(0.25, scRaw)),
      degMult: Math.max(0.3, Math.min(3.0, degRaw)),
    },
  };
}

export const StrategyPitWall: React.FC = () => {
  const { season, roundNumber, selectedDriver, setSelectedDriver } = useApex();
  const [drivers, setDrivers] = useState<string[]>([]);
  const [driver, setDriver] = useState(selectedDriver || "VER");
  const [fromLapDraft, setFromLapDraft] = useState("18");
  const [pitLap1Draft, setPitLap1Draft] = useState("22");
  const [comp1, setComp1] = useState("HARD");
  const [pitLap2Draft, setPitLap2Draft] = useState<string>("");
  const [comp2, setComp2] = useState("MEDIUM");
  const [pitLossDraft, setPitLossDraft] = useState("21.5");
  const [scProbDraft, setScProbDraft] = useState("0.018");
  const [degMultDraft, setDegMultDraft] = useState("1.0");

  const [simResult, setSimResult] = useState<any>(null);
  const [pitWall, setPitWall] = useState<any>(null);
  const [pareto, setPareto] = useState<any>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const simCtrlRef = useRef<AbortController | null>(null);
  const contextCtrlRef = useRef<AbortController | null>(null);
  const rosterReadyForRef = useRef<string | null>(null);

  const parsedFromLap = (() => {
    const t = fromLapDraft.trim();
    if (!t) return null;
    const n = Number(t);
    if (!Number.isFinite(n)) return null;
    return Math.max(1, Math.min(90, Math.round(n)));
  })();

  useEffect(() => {
    simCtrlRef.current?.abort();
    contextCtrlRef.current?.abort();
    setSimResult(null);
    setPitWall(null);
    setPareto(null);
    setLoading(false);
    if (season == null || roundNumber == null) {
      rosterReadyForRef.current = null;
      setDrivers([]);
      setError(null);
      return;
    }
    const ctrl = new AbortController();
    const raceKey = `${season}:${roundNumber}`;
    rosterReadyForRef.current = null;
    setError(null);
    apiGet(`/races/${season}/${roundNumber}`, ctrl.signal)
      .then((res) => {
        if (ctrl.signal.aborted) return;
        const list = (res.race_results || []).map((r: any) => r.driver_code).filter(Boolean);
        setDrivers(list);
        rosterReadyForRef.current = raceKey;
        if (list.length > 0 && !list.includes(driver)) {
          setDriver(list[0]);
          setSelectedDriver(list[0]);
        }
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setDrivers([]);
          setError(e?.message || "Failed to load race roster");
        }
      });
    return () => {
      ctrl.abort();
      simCtrlRef.current?.abort();
      contextCtrlRef.current?.abort();
    };
  }, [season, roundNumber]);

  const runSimulation = (overrideStops?: Array<{ pit_lap: number; next_compound: string }>) => {
    if (season == null || roundNumber == null || !driver) return;
    const parsed = parseStrategyInputs({
      fromLap: fromLapDraft,
      pitLap1: overrideStops?.[0] ? String(overrideStops[0].pit_lap) : pitLap1Draft,
      pitLap2: overrideStops
        ? overrideStops[1]
          ? String(overrideStops[1].pit_lap)
          : ""
        : pitLap2Draft,
      pitLoss: pitLossDraft,
      scProb: scProbDraft,
      degMult: degMultDraft,
    });
    if (!parsed.ok) {
      setError(parsed.error);
      return;
    }
    const v = parsed.value;
    const nextComp1 = overrideStops?.[0]?.next_compound || comp1;
    const nextComp2 = overrideStops?.[1]?.next_compound || comp2;
    const stops: Array<{ pit_lap: number; next_compound: string }> = [
      { pit_lap: v.pitLap1, next_compound: nextComp1 },
    ];
    if (v.pitLap2 !== null) {
      stops.push({ pit_lap: v.pitLap2, next_compound: nextComp2 });
    }

    simCtrlRef.current?.abort();
    const ctrl = new AbortController();
    simCtrlRef.current = ctrl;
    setLoading(true);
    setError(null);

    apiPost(
      "/strategy/simulate",
      {
        season,
        round_number: roundNumber,
        driver_code: driver,
        pit_stops: stops,
        from_lap: v.fromLap,
        pit_loss_s: v.pitLoss,
        sc_probability_per_lap: v.scProb,
        deg_multiplier: v.degMult,
        n_monte_carlo: 200,
      },
      ctrl.signal
    )
      .then((sRes) => {
        if (ctrl.signal.aborted) return;
        setSimResult(sRes);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setSimResult(null);
          setError(e?.message || "Strategy simulation failed");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setLoading(false);
      });
  };

  // Fetch briefing and Pareto frontier only when race, driver, or decision lap changes.
  useEffect(() => {
    if (season == null || roundNumber == null || !driver || parsedFromLap === null) return;
    if (drivers.length === 0) return;
    if (rosterReadyForRef.current !== `${season}:${roundNumber}`) return;
    if (!drivers.includes(driver)) return;

    contextCtrlRef.current?.abort();
    const ctrl = new AbortController();
    contextCtrlRef.current = ctrl;
    Promise.all([
      apiGet(
        `/pitwall/briefing?season=${season}&round_number=${roundNumber}&lap_number=${parsedFromLap}&driver_code=${encodeURIComponent(driver)}`,
        ctrl.signal
      ),
      apiGet(
        `/strategy/pareto?season=${season}&round_number=${roundNumber}&driver_code=${encodeURIComponent(driver)}&from_lap=${parsedFromLap}`,
        ctrl.signal
      ),
    ])
      .then(([pwRes, parRes]) => {
        if (ctrl.signal.aborted) return;
        setPitWall(pwRes);
        setPareto(parRes);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setPitWall(null);
          setPareto(null);
          setError(e?.message || "Failed to load pit wall briefing");
        }
      });
    return () => ctrl.abort();
  }, [season, roundNumber, driver, drivers, parsedFromLap]);

  useEffect(() => {
    if (season == null || roundNumber == null || !driver) return;
    if (drivers.length === 0) return;
    if (rosterReadyForRef.current !== `${season}:${roundNumber}`) return;
    if (!drivers.includes(driver)) return;
    runSimulation();
    return () => simCtrlRef.current?.abort();
  }, [season, roundNumber, driver, drivers]);

  return (
    <div className="space-y-4">
      <div className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3">
        <div>
          <span className="apex-label">MONTE CARLO COUNTERFACTUAL ENGINE & VIRTUAL PIT WALL</span>
          <h1 className="text-base font-semibold text-[#EDF2F7]">
            Strategy Studio & Virtual Pit Wall{" "}
            {season != null && roundNumber != null ? `(${season} R${String(roundNumber).padStart(2, "0")})` : "(No race selected)"}
          </h1>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status="SIMULATED" />
          <button
            onClick={() => runSimulation()}
            disabled={loading || season == null || roundNumber == null || drivers.length === 0}
            className="px-3 py-1.5 rounded bg-[#00D2BE]/15 border border-[#00D2BE]/50 text-[#00D2BE] text-xs font-mono-num font-semibold inline-flex items-center gap-1.5 disabled:opacity-50"
          >
            <Play className="w-3.5 h-3.5" /> {loading ? "SIMULATING..." : "RUN MONTE CARLO (200x)"}
          </button>
        </div>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#EF4444]/40 text-xs text-[#F87171]">{error}</div>
      )}

      {/* Parameter Matrix */}
      <div className="apex-panel p-4 grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-9 gap-3 text-xs">
        <div>
          <label className="apex-label block mb-1">Driver</label>
          <select value={driver} onChange={(e) => setDriver(e.target.value)} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num">
            {(drivers.length ? drivers : [driver]).map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
        </div>
        <div>
          <label className="apex-label block mb-1">Decision Lap</label>
          <input type="number" min={1} max={70} step={1} value={fromLapDraft} onChange={(e) => setFromLapDraft(e.target.value)} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num" />
        </div>
        <div>
          <label className="apex-label block mb-1">Stop 1 Lap</label>
          <input type="number" min={1} max={70} step={1} value={pitLap1Draft} onChange={(e) => setPitLap1Draft(e.target.value)} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num" />
        </div>
        <div>
          <label className="apex-label block mb-1">Stop 1 Tyre</label>
          <select value={comp1} onChange={(e) => setComp1(e.target.value)} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num">
            <option value="SOFT">SOFT</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="HARD">HARD</option>
          </select>
        </div>
        <div>
          <label className="apex-label block mb-1">Stop 2 Lap (opt)</label>
          <input type="number" min={1} max={100} step={1} placeholder="1-stop" value={pitLap2Draft} onChange={(e) => setPitLap2Draft(e.target.value)} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num" />
        </div>
        <div>
          <label className="apex-label block mb-1">Stop 2 Tyre</label>
          <select value={comp2} onChange={(e) => setComp2(e.target.value)} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num">
            <option value="SOFT">SOFT</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="HARD">HARD</option>
          </select>
        </div>
        <div>
          <label className="apex-label block mb-1">Pit Loss (s)</label>
          <input type="number" step={0.5} value={pitLossDraft} onChange={(e) => setPitLossDraft(e.target.value)} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num" />
        </div>
        <div>
          <label className="apex-label block mb-1">SC Prob / Lap</label>
          <input type="number" step={0.005} min={0} max={0.25} value={scProbDraft} onChange={(e) => setScProbDraft(e.target.value)} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num" />
        </div>
        <div>
          <label className="apex-label block mb-1">Deg Mult (x)</label>
          <input type="number" step={0.1} min={0.3} max={3.0} value={degMultDraft} onChange={(e) => setDegMultDraft(e.target.value)} className="w-full bg-[#080A0D] border border-[#1E2631] rounded px-2 py-1 font-mono-num" />
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Counterfactual Outcome Distribution */}
        <div className="xl:col-span-6 apex-panel p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="apex-label">COUNTERFACTUAL MONTE CARLO DISTRIBUTION</span>
            {simResult?.supported && (
              <span className="font-mono-num text-xs text-[#00D2BE]">
                E[Pos]: P{simResult.expected_position} (P{simResult.position_p10}–P{simResult.position_p90})
              </span>
            )}
          </div>
          {simResult?.supported ? (
            <>
              <div className="grid grid-cols-3 gap-2 text-xs font-mono-num">
                <div className="apex-well p-2.5">
                  <div className="apex-label">E[RACE TIME]</div>
                  <div className="text-sm font-bold text-[#EDF2F7] mt-0.5">{simResult.expected_total_time_s}s</div>
                  <div className="text-[10px] text-[#64748B]">[{simResult.time_p10_s}–{simResult.time_p90_s}]</div>
                </div>
                <div className="apex-well p-2.5">
                  <div className="apex-label">VS OBSERVED ACTUAL</div>
                  <div className={`text-sm font-bold mt-0.5 ${(simResult.expected_delta_vs_actual_s ?? 0) <= 0 ? "text-[#10B981]" : "text-[#F59E0B]"}`}>
                    {simResult.expected_delta_vs_actual_s != null ? `${simResult.expected_delta_vs_actual_s > 0 ? "+" : ""}${simResult.expected_delta_vs_actual_s}s` : "--"}
                  </div>
                </div>
                <div className="apex-well p-2.5">
                  <div className="apex-label">GAIN / LOSE PROB</div>
                  <div className="text-sm font-bold mt-0.5">
                    <span className="text-[#10B981]">{(simResult.prob_gain_positions * 100).toFixed(0)}%</span> /{" "}
                    <span className="text-[#EF4444]">{(simResult.prob_lose_positions * 100).toFixed(0)}%</span>
                  </div>
                </div>
              </div>

              {/* Position Probability Bars */}
              <div className="apex-well p-3 space-y-1.5">
                <div className="apex-label">FINISHING POSITION PROBABILITY DISTRIBUTION</div>
                {Object.entries(simResult.position_distribution || {}).map(([pos, p]: [string, any]) => (
                  <div key={pos} className="flex items-center gap-2 text-xs font-mono-num">
                    <span className="w-8 text-[#94A3B8]">P{pos}</span>
                    <div className="flex-1 h-2.5 bg-[#080A0D] rounded overflow-hidden">
                      <div className="h-full bg-[#00D2BE]" style={{ width: `${Math.min(100, Number(p) * 100)}%` }} />
                    </div>
                    <span className="w-12 text-right">{(Number(p) * 100).toFixed(1)}%</span>
                  </div>
                ))}
              </div>
              <div className="text-[11px] text-[#94A3B8] italic">{simResult.disclaimer}</div>
            </>
          ) : (
            <div className="text-xs text-[#94A3B8] py-8 text-center">{simResult?.reason || "Select a processed race to simulate."}</div>
          )}
        </div>

        {/* Virtual Pit Wall Decision Briefing */}
        <div className="xl:col-span-6 apex-panel p-4 space-y-3">
          <div className="flex items-center justify-between">
            <span className="apex-label">VIRTUAL PIT WALL BRIEFING @ LAP {parsedFromLap ?? "--"}</span>
            {pitWall?.supported && (
              <div className="flex items-center gap-2">
                <span className="font-mono-num text-xs">P{pitWall.situation.position}</span>
                <TyrePill compound={pitWall.situation.compound} age={pitWall.situation.tyre_age} />
              </div>
            )}
          </div>
          {pitWall?.supported ? (
            <>
              <div className="space-y-1.5">
                <div className="apex-label">RANKED TACTICAL OPTIONS</div>
                {(pitWall.ranked_strategies || []).map((opt: any, idx: number) => (
                  <div key={opt.option_id} className="apex-well p-2.5 flex items-center justify-between text-xs font-mono-num">
                    <div>
                      <span className={`font-semibold ${idx === 0 ? "text-[#10B981]" : "text-[#EDF2F7]"}`}>
                        #{idx + 1} {opt.label}
                      </span>
                      <div className="text-[10px] text-[#64748B]">
                        E[Pos] P{opt.expected_position} · Gain {(opt.prob_gain_positions * 100).toFixed(0)}%
                      </div>
                    </div>
                    <div className="text-right">
                      <div className={opt.delta_to_best_s === 0 ? "text-[#10B981] font-bold" : "text-[#F59E0B]"}>
                        {opt.delta_to_best_s === 0 ? "OPTIMAL" : `+${opt.delta_to_best_s}s`}
                      </div>
                      <div className="text-[10px] text-[#64748B]">[{opt.time_p10_s}–{opt.time_p90_s}]</div>
                    </div>
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-2 gap-2 text-xs">
                <div className="apex-well p-2.5">
                  <div className="apex-label">PIT REJOIN TRAFFIC WINDOW</div>
                  {(pitWall.rejoin_traffic_cars || []).length > 0 ? (
                    pitWall.rejoin_traffic_cars.map((t: any) => (
                      <div key={t.driver_code} className="font-mono-num text-[11px] text-[#F59E0B] mt-1">
                        P{t.position} {t.driver_code} ({t.gap_at_rejoin_s >= 0 ? "+" : ""}{t.gap_at_rejoin_s}s)
                      </div>
                    ))
                  ) : (
                    <div className="text-[11px] text-[#10B981] mt-1">Clean air rejoin window (±3.0s clear).</div>
                  )}
                </div>
                <div className="apex-well p-2.5">
                  <div className="apex-label">LIVE MODEL THREATS / OPPS</div>
                  {[...(pitWall.opportunities || []), ...(pitWall.threats || [])].slice(0, 3).map((f: any, i: number) => (
                    <div key={i} className="font-mono-num text-[11px] mt-1">
                      {f.attacker}&gt;{f.defender}: <strong className="text-[#00D2BE]">{(f.predicted_prob * 100).toFixed(0)}%</strong>
                    </div>
                  ))}
                  {[...(pitWall.opportunities || []), ...(pitWall.threats || [])].length === 0 && (
                    <div className="text-[11px] text-[#64748B] mt-1">No immediate &lt;3.5s battle pair at Lap {parsedFromLap ?? "--"}.</div>
                  )}
                </div>
              </div>
            </>
          ) : (
            <div className="text-xs text-[#94A3B8] py-8 text-center">{pitWall?.reason || "No Pit Wall state at this lap."}</div>
          )}
        </div>
      </div>

      {/* Pareto-Optimal Strategy Frontier (AR(1) Correlated MC) */}
      {pareto?.supported && (pareto.pareto_frontier || []).length > 0 && (
        <div className="apex-panel p-4 space-y-2.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="apex-label">
              PARETO-OPTIMAL STRATEGY FRONTIER (E[TIME] VS P90 RISK · {pareto.candidates_evaluated} CANDIDATES)
            </span>
            <span className="text-[11px] font-mono-num text-[#00D2BE]">
              AR(1) correlated residuals (rho={simResult?.assumptions?.ar1_rho ?? 0.48})
            </span>
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs font-mono-num">
            {pareto.pareto_frontier.slice(0, 4).map((c: any) => (
              <button
                key={c.label}
                onClick={() => {
                  if (c.pit_stops?.[0]) {
                    setPitLap1Draft(String(Math.round(c.pit_stops[0].pit_lap)));
                    setComp1(c.pit_stops[0].next_compound);
                  }
                  if (c.pit_stops?.[1]) {
                    setPitLap2Draft(String(Math.round(c.pit_stops[1].pit_lap)));
                    setComp2(c.pit_stops[1].next_compound);
                  } else {
                    setPitLap2Draft("");
                  }
                  runSimulation(c.pit_stops);
                }}
                className="apex-well p-2.5 text-left hover:border-[#00D2BE]/60 transition-colors"
              >
                <div className="flex items-center justify-between">
                  <span className="font-semibold text-[#10B981]">{c.label}</span>
                  <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#10B981]/15 text-[#10B981]">PARETO</span>
                </div>
                <div className="mt-1 text-[#EDF2F7]">{c.expected_total_time_s}s · E[P{c.expected_position}]</div>
                <div className="text-[10px] text-[#64748B]">
                  P10 {c.time_p10_s}s · P90 {c.time_p90_s}s (+{c.downside_spread_s}s risk)
                </div>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
};
