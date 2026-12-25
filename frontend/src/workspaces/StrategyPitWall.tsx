import React, { useEffect, useRef, useState } from "react";
import { Play } from "lucide-react";
import { apiGet, apiPost } from "../api/client";
import { AnimatedNumber } from "../components/AnimatedNumber";
import { InfoTooltip, MetricLabel } from "../components/InfoTooltip";
import { StatusBadge, TyrePill } from "../components/StatusBadge";
import { useApex } from "../state/ApexContext";
import { getCompoundColor, getTeamColor } from "../utils/teamColors";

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

function formatLapMs(ms?: number | null): string {
  if (ms == null || !Number.isFinite(ms)) return "--";
  const totalS = ms / 1000;
  const mins = Math.floor(totalS / 60);
  const rem = totalS - mins * 60;
  return mins > 0 ? `${mins}:${rem.toFixed(3).padStart(6, "0")}` : `${rem.toFixed(3)}s`;
}

function formatGap(s?: number | null, isLeader = false): string {
  if (isLeader) return "LEADER";
  if (s == null || !Number.isFinite(s)) return "--";
  return `${s >= 0 ? "+" : ""}${s.toFixed(2)}s`;
}

export const StrategyPitWall: React.FC = () => {
  const { season, roundNumber, selectedDriver, setSelectedDriver } = useApex();
  const [drivers, setDrivers] = useState<string[]>([]);
  const [driverTeams, setDriverTeams] = useState<Record<string, string>>({});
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
  const [briefingLoading, setBriefingLoading] = useState(false);
  const [paretoLoading, setParetoLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [briefingError, setBriefingError] = useState<string | null>(null);
  const [paretoError, setParetoError] = useState<string | null>(null);

  const simCtrlRef = useRef<AbortController | null>(null);
  const briefingCtrlRef = useRef<AbortController | null>(null);
  const paretoCtrlRef = useRef<AbortController | null>(null);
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
    briefingCtrlRef.current?.abort();
    paretoCtrlRef.current?.abort();
    setSimResult(null);
    setPitWall(null);
    setPareto(null);
    setLoading(false);
    setBriefingLoading(false);
    setParetoLoading(false);
    setBriefingError(null);
    setParetoError(null);
    if (season == null || roundNumber == null) {
      rosterReadyForRef.current = null;
      setDrivers([]);
      setDriverTeams({});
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
        const rows: any[] = res.race_results || [];
        const list = rows.map((r: any) => r.driver_code).filter(Boolean);
        const teams: Record<string, string> = {};
        for (const r of rows) {
          if (r.driver_code && r.constructor_id) {
            teams[r.driver_code] = r.constructor_id;
          }
        }
        setDrivers(list);
        setDriverTeams(teams);
        rosterReadyForRef.current = raceKey;
        if (list.length > 0 && !list.includes(driver)) {
          setDriver(list[0]);
          setSelectedDriver(list[0]);
        }
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setDrivers([]);
          setDriverTeams({});
          setError(e?.message || "Failed to load race roster");
        }
      });
    return () => {
      ctrl.abort();
      simCtrlRef.current?.abort();
      briefingCtrlRef.current?.abort();
      paretoCtrlRef.current?.abort();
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

  // Independent Pit Wall briefing fetch so slower Pareto MC never blocks or wipes briefing.
  useEffect(() => {
    if (season == null || roundNumber == null || !driver || parsedFromLap === null) return;
    if (drivers.length === 0) return;
    if (rosterReadyForRef.current !== `${season}:${roundNumber}`) return;
    if (!drivers.includes(driver)) return;

    briefingCtrlRef.current?.abort();
    const ctrl = new AbortController();
    briefingCtrlRef.current = ctrl;
    setBriefingLoading(true);
    setBriefingError(null);

    apiGet(
      `/pitwall/briefing?season=${season}&round_number=${roundNumber}&lap_number=${parsedFromLap}&driver_code=${encodeURIComponent(driver)}`,
      ctrl.signal
    )
      .then((pwRes) => {
        if (ctrl.signal.aborted) return;
        setPitWall(pwRes);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setPitWall(null);
          setBriefingError(e?.message || "Failed to load pit wall briefing");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setBriefingLoading(false);
      });
    return () => ctrl.abort();
  }, [season, roundNumber, driver, drivers, parsedFromLap]);

  // Independent Pareto frontier fetch.
  useEffect(() => {
    if (season == null || roundNumber == null || !driver || parsedFromLap === null) return;
    if (drivers.length === 0) return;
    if (rosterReadyForRef.current !== `${season}:${roundNumber}`) return;
    if (!drivers.includes(driver)) return;

    paretoCtrlRef.current?.abort();
    const ctrl = new AbortController();
    paretoCtrlRef.current = ctrl;
    setParetoLoading(true);
    setParetoError(null);

    apiGet(
      `/strategy/pareto?season=${season}&round_number=${roundNumber}&driver_code=${encodeURIComponent(driver)}&from_lap=${parsedFromLap}`,
      ctrl.signal
    )
      .then((parRes) => {
        if (ctrl.signal.aborted) return;
        setPareto(parRes);
      })
      .catch((e) => {
        if (e?.name !== "AbortError") {
          setPareto(null);
          setParetoError(e?.message || "Failed to compute Pareto frontier");
        }
      })
      .finally(() => {
        if (!ctrl.signal.aborted) setParetoLoading(false);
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

  const activeTeamColor = getTeamColor(driverTeams[driver], driver);
  const sit = pitWall?.situation;
  const allBattles = [...(pitWall?.opportunities || []), ...(pitWall?.threats || [])];

  return (
    <div className="space-y-4 apex-enter">
      {/* Header */}
      <div
        className="apex-panel p-4 flex flex-wrap items-center justify-between gap-3 bg-[#0F0F12] border-[#26262E]"
        style={{ borderLeft: `3px solid ${activeTeamColor}` }}
      >
        <div>
          <span className="apex-label text-[#71717A]">MONTE CARLO COUNTERFACTUAL ENGINE & VIRTUAL PIT WALL</span>
          <h1 className="text-base font-semibold text-[#FAFAFA] flex items-center gap-2">
            Strategy Studio & Virtual Pit Wall
            <span className="font-mono-num text-xs text-[#A1A1AA]">
              {season != null && roundNumber != null ? `${season} R${String(roundNumber).padStart(2, "0")}` : "No race selected"}
            </span>
          </h1>
        </div>
        <div className="flex items-center gap-2">
          <StatusBadge status="SIMULATED" />
          <button
            type="button"
            onClick={() => runSimulation()}
            disabled={loading || season == null || roundNumber == null || drivers.length === 0}
            className="px-3 py-1.5 rounded bg-[#E10600] hover:bg-[#FF1E17] border border-[#E10600] text-[#FAFAFA] text-xs font-mono-num font-semibold inline-flex items-center gap-1.5 transition-colors disabled:opacity-45"
          >
            <Play className="w-3.5 h-3.5" /> {loading ? "SIMULATING..." : "RUN MONTE CARLO (200x)"}
          </button>
        </div>
      </div>

      {error && (
        <div className="apex-panel p-3 border-[#FF3333]/40 bg-[#141418] text-xs text-[#FF3333]">{error}</div>
      )}

      {/* Parameter Matrix */}
      <div className="apex-panel p-4 bg-[#0F0F12] border-[#26262E] grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-9 gap-3 text-xs">
        <div>
          <label className="apex-label block mb-1 text-[#71717A]">Driver</label>
          <select
            value={driver}
            onChange={(e) => {
              setDriver(e.target.value);
              setSelectedDriver(e.target.value);
            }}
            className="w-full bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none"
          >
            {(drivers.length ? drivers : [driver]).map((d) => (
              <option key={d} value={d}>{d}</option>
            ))}
          </select>
        </div>
        <div>
          <div className="mb-1">
            <MetricLabel
              label="Decision Lap"
              title="Decision Lap"
              tip="The race lap from which the counterfactual simulation and Virtual Pit Wall briefing begin. Only data up to this lap is used (zero future leakage)."
            />
          </div>
          <input
            type="number"
            min={1}
            max={70}
            step={1}
            value={fromLapDraft}
            onChange={(e) => setFromLapDraft(e.target.value)}
            className="w-full bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none"
          />
        </div>
        <div>
          <label className="apex-label block mb-1 text-[#71717A]">Stop 1 Lap</label>
          <input
            type="number"
            min={1}
            max={70}
            step={1}
            value={pitLap1Draft}
            onChange={(e) => setPitLap1Draft(e.target.value)}
            className="w-full bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none"
          />
        </div>
        <div>
          <label className="apex-label block mb-1 text-[#71717A]">Stop 1 Tyre</label>
          <select
            value={comp1}
            onChange={(e) => setComp1(e.target.value)}
            className="w-full bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none"
          >
            <option value="SOFT">SOFT</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="HARD">HARD</option>
          </select>
        </div>
        <div>
          <label className="apex-label block mb-1 text-[#71717A]">Stop 2 Lap (opt)</label>
          <input
            type="number"
            min={1}
            max={100}
            step={1}
            placeholder="1-stop"
            value={pitLap2Draft}
            onChange={(e) => setPitLap2Draft(e.target.value)}
            className="w-full bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none"
          />
        </div>
        <div>
          <label className="apex-label block mb-1 text-[#71717A]">Stop 2 Tyre</label>
          <select
            value={comp2}
            onChange={(e) => setComp2(e.target.value)}
            className="w-full bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none"
          >
            <option value="SOFT">SOFT</option>
            <option value="MEDIUM">MEDIUM</option>
            <option value="HARD">HARD</option>
          </select>
        </div>
        <div>
          <div className="mb-1">
            <MetricLabel
              label="Pit Loss (s)"
              title="Pit Lane Time Loss"
              tip="Net seconds lost driving through the pit lane and changing tyres versus staying out at green-flag racing pace. Discounted automatically under Safety Car."
            />
          </div>
          <input
            type="number"
            step={0.5}
            value={pitLossDraft}
            onChange={(e) => setPitLossDraft(e.target.value)}
            className="w-full bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none"
          />
        </div>
        <div>
          <div className="mb-1">
            <MetricLabel
              label="SC Prob / Lap"
              title="Safety Car Probability per Lap"
              tip="Per-lap chance of triggering a Safety Car / VSC regime in each Monte Carlo rollout. Once active, SC persists via a Markov chain (~3.6 laps avg)."
            />
          </div>
          <input
            type="number"
            step={0.005}
            min={0}
            max={0.25}
            value={scProbDraft}
            onChange={(e) => setScProbDraft(e.target.value)}
            className="w-full bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none"
          />
        </div>
        <div>
          <div className="mb-1">
            <MetricLabel
              label="Deg Mult (x)"
              title="Degradation Multiplier"
              tip="Stress-tests tyre wear sensitivity: 1.0x uses empirical circuit degradation, >1.0x simulates hotter track or heavier tyre wear, <1.0x simulates cooler conditions."
            />
          </div>
          <input
            type="number"
            step={0.1}
            min={0.3}
            max={3.0}
            value={degMultDraft}
            onChange={(e) => setDegMultDraft(e.target.value)}
            className="w-full bg-[#1A1A20] border border-[#26262E] focus:border-[#E10600] rounded px-2 py-1 font-mono-num text-[#FAFAFA] outline-none"
          />
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Counterfactual Outcome Distribution */}
        <div className="xl:col-span-6 apex-panel apex-card-lift bg-[#0F0F12] border-[#26262E] p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="apex-label text-[#71717A]">COUNTERFACTUAL MONTE CARLO DISTRIBUTION</span>
            {simResult?.supported && (
              <span className="font-mono-num text-xs text-[#C084FC]">
                E[Pos]: P{simResult.expected_position} (P{simResult.position_p10}–P{simResult.position_p90})
              </span>
            )}
          </div>
          {loading && !simResult ? (
            <div className="text-xs font-mono-num text-[#A1A1AA] py-10 text-center">Running 200 correlated Monte Carlo rollouts…</div>
          ) : simResult?.supported ? (
            <>
              <div className="grid grid-cols-3 gap-2 text-xs font-mono-num">
                <div className="apex-well bg-[#1A1A20] border-[#26262E] p-2.5">
                  <MetricLabel
                    label="E[Race Time]"
                    title="Expected Total Race Time"
                    tip="Mean total race completion time across 200 correlated Monte Carlo simulations including fuel burn, tyre cliffs, traffic, and Safety Car rollouts."
                  />
                  <div className="text-sm font-bold text-[#FAFAFA] mt-0.5">
                    <AnimatedNumber value={Number(simResult.expected_total_time_s) || 0} decimals={1} useGrouping={false} suffix="s" />
                  </div>
                  <div className="text-[10px] text-[#71717A]">[{simResult.time_p10_s}–{simResult.time_p90_s}]</div>
                </div>
                <div className="apex-well bg-[#1A1A20] border-[#26262E] p-2.5">
                  <MetricLabel
                    label="Vs Observed Actual"
                    title="Delta vs Observed Race Time"
                    tip="Simulated expected total time minus the driver's actual recorded finish time. Negative (green) indicates a faster counterfactual outcome; positive (amber) indicates slower."
                  />
                  <div
                    className={`text-sm font-bold mt-0.5 ${
                      (simResult.expected_delta_vs_actual_s ?? 0) <= 0 ? "text-[#00D67D]" : "text-[#F5C518]"
                    }`}
                  >
                    {simResult.expected_delta_vs_actual_s != null ? (
                      <>
                        {simResult.expected_delta_vs_actual_s > 0 ? "+" : ""}
                        <AnimatedNumber value={Number(simResult.expected_delta_vs_actual_s)} decimals={1} suffix="s" />
                      </>
                    ) : (
                      "--"
                    )}
                  </div>
                </div>
                <div className="apex-well bg-[#1A1A20] border-[#26262E] p-2.5">
                  <MetricLabel
                    label="Gain / Lose Prob"
                    title="Position Gain / Loss Probability"
                    tip="Share of Monte Carlo simulations where this strategy finishes ahead of (green) or behind (red) the driver's position at the Decision Lap."
                  />
                  <div className="text-sm font-bold mt-0.5">
                    <span className="text-[#00D67D]">
                      <AnimatedNumber value={(simResult.prob_gain_positions ?? 0) * 100} decimals={0} suffix="%" />
                    </span>{" "}
                    <span className="text-[#71717A]">/</span>{" "}
                    <span className="text-[#FF3333]">
                      <AnimatedNumber value={(simResult.prob_lose_positions ?? 0) * 100} decimals={0} suffix="%" />
                    </span>
                  </div>
                </div>
              </div>

              {/* Position Probability Bars */}
              <div className="apex-well bg-[#141418] border-[#26262E] p-3 space-y-1.5">
                <div className="apex-label text-[#71717A]">FINISHING POSITION PROBABILITY DISTRIBUTION</div>
                {Object.entries(simResult.position_distribution || {}).map(([pos, p]: [string, any], idx) => {
                  const pct = Math.min(100, Number(p) * 100);
                  const isTop = pct >= 25;
                  return (
                    <div key={`${driver}-${parsedFromLap}-${pos}`} className="flex items-center gap-2 text-xs font-mono-num">
                      <span className="w-8 text-[#A1A1AA]">P{pos}</span>
                      <div className="flex-1 h-2.5 bg-[#09090B] border border-[#26262E]/60 rounded-sm overflow-hidden">
                        <div
                          className="h-full apex-bar-sweep"
                          style={{
                            width: `${pct}%`,
                            backgroundColor: isTop ? "#C084FC" : activeTeamColor,
                            animationDelay: `${idx * 35}ms`,
                          }}
                        />
                      </div>
                      <span className="w-12 text-right text-[#FAFAFA]">{pct.toFixed(1)}%</span>
                    </div>
                  );
                })}
              </div>
              <div className="text-[11px] text-[#71717A] italic">{simResult.disclaimer}</div>
            </>
          ) : (
            <div className="text-xs text-[#A1A1AA] py-8 text-center">{simResult?.reason || "Select a processed race to simulate."}</div>
          )}
        </div>

        {/* Virtual Pit Wall Decision Briefing */}
        <div className="xl:col-span-6 apex-panel apex-card-lift bg-[#0F0F12] border-[#26262E] p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <span className="apex-label text-[#71717A]">
              VIRTUAL PIT WALL BRIEFING @ LAP {parsedFromLap ?? "--"}
              {pitWall?.total_laps ? ` / ${pitWall.total_laps}` : ""}
            </span>
            {pitWall?.supported && sit && (
              <div className="flex items-center gap-2">
                <span
                  className="inline-block w-1 h-3.5 rounded-sm"
                  style={{ backgroundColor: activeTeamColor }}
                />
                <span className="font-mono-num text-xs font-bold text-[#FAFAFA]">P{sit.position}</span>
                <TyrePill compound={sit.compound} age={sit.tyre_age} />
              </div>
            )}
          </div>

          {briefingLoading && !pitWall ? (
            <div className="apex-well bg-[#141418] border-[#26262E] p-8 text-center text-xs font-mono-num text-[#A1A1AA]">
              Loading Virtual Pit Wall telemetry & tactical options…
            </div>
          ) : briefingError ? (
            <div className="apex-well bg-[#141418] border-[#FF3333]/40 p-6 text-center text-xs text-[#FF3333]">
              {briefingError}
            </div>
          ) : pitWall?.supported && sit ? (
            <>
              {/* Live Situation Strip */}
              <div className="grid grid-cols-3 sm:grid-cols-5 gap-2 text-[11px] font-mono-num">
                <div className="apex-well bg-[#1A1A20] border-[#26262E] p-2">
                  <div className="text-[9px] uppercase text-[#71717A]">Position</div>
                  <div className="text-xs font-bold text-[#FAFAFA] mt-0.5">P{sit.position}</div>
                </div>
                <div className="apex-well bg-[#1A1A20] border-[#26262E] p-2">
                  <div className="text-[9px] uppercase text-[#71717A]">Tyre</div>
                  <div className="text-xs font-bold mt-0.5 flex items-center gap-1.5">
                    <span
                      className="w-2 h-2 rounded-full shrink-0"
                      style={{ backgroundColor: getCompoundColor(sit.compound) }}
                    />
                    <span className="text-[#FAFAFA]">{String(sit.compound || "?").slice(0, 1)}</span>
                    <span className="text-[#A1A1AA]">{sit.tyre_age ?? "?"}L</span>
                  </div>
                </div>
                <div className="apex-well bg-[#1A1A20] border-[#26262E] p-2">
                  <div className="text-[9px] uppercase text-[#71717A]">Gap Leader</div>
                  <div className="text-xs font-bold text-[#FAFAFA] mt-0.5">
                    {formatGap(sit.gap_to_leader_s, sit.position === 1)}
                  </div>
                </div>
                <div className="apex-well bg-[#1A1A20] border-[#26262E] p-2">
                  <div className="text-[9px] uppercase text-[#71717A]">Interval</div>
                  <div className="text-xs font-bold text-[#FAFAFA] mt-0.5">
                    {formatGap(sit.interval_ahead_s, sit.position === 1)}
                  </div>
                </div>
                <div className="apex-well bg-[#1A1A20] border-[#26262E] p-2 col-span-2 sm:col-span-1">
                  <div className="text-[9px] uppercase text-[#71717A]">Last Lap</div>
                  <div className="text-xs font-bold text-[#C084FC] mt-0.5">
                    {formatLapMs(sit.last_lap_ms)}
                  </div>
                </div>
              </div>

              {/* Ranked Tactical Options */}
              <div className="space-y-1.5">
                <div className="flex items-center justify-between">
                  <span className="apex-label text-[#71717A]">RANKED TACTICAL OPTIONS</span>
                  {briefingLoading && <span className="text-[10px] font-mono-num text-[#71717A]">Updating…</span>}
                </div>
                {(pitWall.ranked_strategies || []).map((opt: any, idx: number) => {
                  const isBest = opt.delta_to_best_s === 0 || idx === 0;
                  return (
                    <button
                      key={opt.option_id || idx}
                      type="button"
                      onClick={() => {
                        if (opt.pit_stops?.length) {
                          if (opt.pit_stops[0]) {
                            setPitLap1Draft(String(opt.pit_stops[0].pit_lap));
                            setComp1(opt.pit_stops[0].next_compound);
                          }
                          if (opt.pit_stops[1]) {
                            setPitLap2Draft(String(opt.pit_stops[1].pit_lap));
                            setComp2(opt.pit_stops[1].next_compound);
                          } else {
                            setPitLap2Draft("");
                          }
                          runSimulation(opt.pit_stops);
                        }
                      }}
                      className="w-full text-left apex-well bg-[#141418] hover:bg-[#1A1A20] border-[#26262E] hover:border-[#E10600]/60 p-2.5 flex items-center justify-between gap-2 text-xs font-mono-num transition-colors"
                    >
                      <div className="min-w-0">
                        <div className="flex items-center gap-2 flex-wrap">
                          <span className={`font-semibold ${isBest ? "text-[#00D67D]" : "text-[#FAFAFA]"}`}>
                            #{idx + 1} {opt.label}
                          </span>
                          <span className="text-[10px] px-1.5 py-0.5 rounded bg-[#1A1A20] border border-[#26262E] text-[#A1A1AA]">
                            {opt.pit_stops?.length ?? 0}-stop
                          </span>
                        </div>
                        <div className="text-[10px] text-[#71717A] mt-0.5">
                          E[Time] {opt.expected_total_time_s}s · E[Pos] P{opt.expected_position} · Gain {((opt.prob_gain_positions ?? 0) * 100).toFixed(0)}%
                        </div>
                      </div>
                      <div className="text-right shrink-0">
                        <div className={isBest ? "text-[#00D67D] font-bold" : "text-[#F5C518] font-semibold"}>
                          {isBest ? "OPTIMAL" : `+${Number(opt.delta_to_best_s).toFixed(2)}s`}
                        </div>
                        <div className="text-[10px] text-[#71717A]">[{opt.time_p10_s}–{opt.time_p90_s}]</div>
                      </div>
                    </button>
                  );
                })}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-xs">
                <div className="apex-well bg-[#141418] border-[#26262E] p-2.5">
                  <div className="apex-label text-[#71717A]">PIT REJOIN TRAFFIC WINDOW</div>
                  {(pitWall.rejoin_traffic_cars || []).length > 0 ? (
                    <div className="space-y-1 mt-1.5">
                      {pitWall.rejoin_traffic_cars.map((t: any) => (
                        <div
                          key={t.driver_code}
                          className="flex items-center justify-between font-mono-num text-[11px] bg-[#1A1A20] border border-[#26262E] rounded px-2 py-1"
                          style={{ borderLeft: `3px solid ${getTeamColor(undefined, t.driver_code)}` }}
                        >
                          <span className="text-[#FAFAFA] font-semibold">
                            P{t.position ?? "?"} {t.driver_code}
                          </span>
                          <span className="text-[#F5C518]">
                            {t.gap_at_rejoin_s >= 0 ? "+" : ""}
                            {Number(t.gap_at_rejoin_s).toFixed(2)}s
                          </span>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <div className="text-[11px] text-[#00D67D] mt-1.5">Clean air rejoin window (±3.0s clear).</div>
                  )}
                </div>
                <div className="apex-well bg-[#141418] border-[#26262E] p-2.5">
                  <div className="apex-label text-[#71717A]">LIVE MODEL THREATS / OPPS</div>
                  {allBattles.length > 0 ? (
                    <div className="space-y-1 mt-1.5">
                      {allBattles.slice(0, 4).map((f: any, i: number) => {
                        const isThreat = f.defender === driver;
                        return (
                          <div
                            key={`${f.attacker}-${f.defender}-${i}`}
                            className="flex items-center justify-between font-mono-num text-[11px] bg-[#1A1A20] border border-[#26262E] rounded px-2 py-1"
                          >
                            <span className="text-[#FAFAFA]">
                              <span style={{ color: getTeamColor(undefined, f.attacker) }} className="font-semibold">{f.attacker}</span>
                              <span className="text-[#71717A] mx-1">&gt;</span>
                              <span style={{ color: getTeamColor(undefined, f.defender) }} className="font-semibold">{f.defender}</span>
                            </span>
                            <span className={isThreat ? "text-[#FF3333] font-bold" : "text-[#2D9CDB] font-bold"}>
                              {((f.predicted_prob ?? 0) * 100).toFixed(0)}%
                            </span>
                          </div>
                        );
                      })}
                    </div>
                  ) : (
                    <div className="text-[11px] text-[#71717A] mt-1.5">
                      No immediate &lt;3.5s battle pair at Lap {parsedFromLap ?? "--"}.
                    </div>
                  )}
                </div>
              </div>
            </>
          ) : (
            <div className="text-xs text-[#A1A1AA] py-8 text-center">
              {pitWall?.reason || "No Pit Wall state available at this lap."}
            </div>
          )}
        </div>
      </div>

      {/* Pareto-Optimal Strategy Frontier (AR(1) Correlated MC) */}
      <div className="apex-panel bg-[#0F0F12] border-[#26262E] p-4 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <MetricLabel
              label="Pareto-Optimal Strategy Frontier"
              title="Pareto-Optimal Frontier"
              tip="Non-dominated pit-stop strategies where no other candidate delivers BOTH a lower expected race time AND lower tail risk (CVaR-90). Click any card to simulate it."
            />
            {pareto?.candidates_evaluated != null && (
              <span className="text-[10px] font-mono-num text-[#71717A]">
                ({pareto.candidates_evaluated} candidates evaluated)
              </span>
            )}
          </div>
          <div className="flex items-center gap-2 text-[11px] font-mono-num text-[#2D9CDB]">
            <InfoTooltip
              title="CVaR-90% (Tail Risk)"
              content="Conditional Value at Risk: the average finish time across the worst 10% of simulated outcomes (e.g., bad Safety Car timing or heavy tyre cliff). Lower is safer."
              side="top"
            >
              <span className="border-b border-dotted border-[#2D9CDB]/60 cursor-help">CVaR-90</span>
            </InfoTooltip>
            <span className="text-[#71717A]">·</span>
            <span>AR(1) ρ={simResult?.assumptions?.ar1_rho ?? 0.48}</span>
          </div>
        </div>

        {paretoLoading && !pareto ? (
          <div className="apex-well bg-[#141418] border-[#26262E] p-4 text-xs font-mono-num text-[#A1A1AA] text-center">
            Evaluating candidate 1-stop and 2-stop windows with Common Random Numbers…
          </div>
        ) : paretoError ? (
          <div className="apex-well bg-[#141418] border-[#FF3333]/35 p-3 text-xs text-[#FF3333]">
            {paretoError}
          </div>
        ) : pareto?.supported && (pareto.pareto_frontier || []).length > 0 ? (
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-2.5 text-xs font-mono-num">
            {pareto.pareto_frontier.slice(0, 8).map((c: any) => (
              <button
                key={c.label}
                type="button"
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
                className="apex-well apex-card-lift bg-[#141418] hover:bg-[#1A1A20] border-[#26262E] hover:border-[#00D67D]/60 p-3 text-left transition-colors"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-semibold text-[#FAFAFA]">{c.label}</span>
                  <span className="text-[9.5px] px-1.5 py-0.5 rounded bg-[#00D67D]/15 text-[#00D67D] border border-[#00D67D]/30 font-semibold">
                    PARETO
                  </span>
                </div>
                <div className="mt-1.5 text-[#FAFAFA] font-semibold">
                  {c.expected_total_time_s}s · <span className="text-[#C084FC]">E[P{c.expected_position}]</span>
                </div>
                <div className="text-[10px] text-[#A1A1AA] mt-0.5">
                  P10 {c.time_p10_s}s · P90 {c.time_p90_s}s (+{c.downside_spread_s}s)
                </div>
                {c.cvar90_s != null && (
                  <div className="text-[10px] text-[#F5C518] mt-0.5">
                    CVaR-90: {c.cvar90_s}s
                    {c.expected_regret_s != null ? ` · Regret ${c.expected_regret_s}s` : ""}
                  </div>
                )}
              </button>
            ))}
          </div>
        ) : (
          <div className="apex-well bg-[#141418] border-[#26262E] p-4 text-xs text-[#A1A1AA] text-center">
            {pareto?.reason || "No Pareto-optimal strategies available for this decision lap."}
          </div>
        )}
      </div>
    </div>
  );
};
