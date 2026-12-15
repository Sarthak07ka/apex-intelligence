from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore
from apex.processing.tyres import FUEL_CORRECTION_MS_PER_LAP, TyreIntelligenceEngine

COMPOUND_PACE_OFFSET_MS = {
    "SOFT": -450.0,
    "MEDIUM": 0.0,
    "HARD": 420.0,
    "INTERMEDIATE": 4500.0,
    "WET": 8500.0,
}

DEFAULT_DEG_MS = {
    "SOFT": 105.0,
    "MEDIUM": 62.0,
    "HARD": 38.0,
    "INTERMEDIATE": 75.0,
    "WET": 65.0,
}


@dataclass
class PitStopPlan:
    pit_lap: int
    next_compound: str


class StrategySimulator:
    """Reproducible deterministic & Monte Carlo F1 race strategy and counterfactual simulator."""

    def __init__(self, duck: Optional[DuckStore] = None) -> None:
        self.duck = duck or DuckStore()
        self.tyre_engine = TyreIntelligenceEngine(self.duck)

    def simulate_race_strategy(
        self,
        season: int,
        round_number: int,
        driver_code: str,
        pit_stops: List[Dict[str, Any]],
        from_lap: int = 1,
        pit_loss_s: Optional[float] = None,
        sc_probability_per_lap: float = 0.018,
        traffic_penalty_s: float = 0.45,
        deg_multiplier: float = 1.0,
        n_monte_carlo: int = 200,
        seed: int = 42,
    ) -> Dict[str, Any]:
        laps_df = self.duck.query_df(
            """
            SELECT driver_code, lap_number, position, lap_time_ms, compound, tyre_life,
                   is_pit_in_lap, is_pit_out_lap, pit_duration_ms, track_status, lap_start_time_s
            FROM laps
            WHERE season=? AND round_number=? AND session_code='R'
            ORDER BY lap_number, position
            """,
            [season, round_number],
        )
        race_row = self.duck.query(
            "SELECT circuit_id, total_laps, race_name FROM races WHERE season=? AND round_number=?",
            [season, round_number],
        )
        if laps_df.empty or not race_row:
            return {"supported": False, "reason": "Insufficient race lap data for simulation."}

        circuit_id = str(race_row[0]["circuit_id"])
        total_laps = int(race_row[0]["total_laps"] or laps_df["lap_number"].max())
        from_lap = max(1, min(total_laps - 1, from_lap))

        # Historical pit loss estimate for this circuit/race
        if pit_loss_s is None:
            pit_durs = laps_df["pit_duration_ms"].dropna()
            if not pit_durs.empty:
                pit_loss_s = round(float(pit_durs.median()) / 1000.0, 2)
            else:
                pit_loss_s = 21.5

        # Empirical compound benchmarks
        benchmarks = {b["compound"]: b for b in self.tyre_engine.get_compound_benchmarks(circuit_id)}
        if not benchmarks:
            benchmarks = {b["compound"]: b for b in self.tyre_engine.get_compound_benchmarks(None)}

        # Driver's observed laps & baseline clean pace
        drv_laps = laps_df[laps_df["driver_code"] == driver_code.upper()].sort_values("lap_number")
        if drv_laps.empty:
            return {"supported": False, "reason": f"Driver {driver_code} not found in this race."}

        clean_all = laps_df[
            (~laps_df["is_pit_in_lap"])
            & (~laps_df["is_pit_out_lap"])
            & (laps_df["track_status"] == "1")
            & (laps_df["lap_time_ms"].notna())
        ]
        race_med_ms = float(clean_all["lap_time_ms"].median()) if not clean_all.empty else 90000.0

        drv_clean = drv_laps[
            (~drv_laps["is_pit_in_lap"])
            & (~drv_laps["is_pit_out_lap"])
            & (drv_laps["track_status"] == "1")
            & (drv_laps["lap_time_ms"] < race_med_ms * 1.07)
        ]
        base_pace_ms = float(drv_clean["lap_time_ms"].quantile(0.25)) if not drv_clean.empty else race_med_ms

        # Observed cumulative race time up to from_lap
        obs_pre = drv_laps[drv_laps["lap_number"] < from_lap]
        elapsed_pre_s = float(obs_pre["lap_time_ms"].fillna(race_med_ms).sum()) / 1000.0 if not obs_pre.empty else 0.0

        start_row = drv_laps[drv_laps["lap_number"] == from_lap]
        if start_row.empty:
            start_row = drv_laps.iloc[[-1]]
        init_comp = str(start_row["compound"].iloc[0] or "MEDIUM").upper()
        init_age = int(start_row["tyre_life"].iloc[0]) if pd.notna(start_row["tyre_life"].iloc[0]) else 1
        start_pos = int(start_row["position"].iloc[0]) if pd.notna(start_row["position"].iloc[0]) else 10

        # Actual observed future cumulative race time of all drivers (for position comparison!)
        # Build field cumulative finish times for drivers who completed >= 90% race distance
        field_totals: List[Dict[str, Any]] = []
        for d, grp in laps_df.groupby("driver_code"):
            tot_s = float(grp["lap_time_ms"].fillna(race_med_ms).sum()) / 1000.0
            max_l = int(grp["lap_number"].max())
            if max_l >= total_laps - 1:
                field_totals.append({"driver_code": str(d), "total_s": tot_s})
        field_totals.sort(key=lambda x: x["total_s"])
        other_totals = np.array([f["total_s"] for f in field_totals if f["driver_code"] != driver_code.upper()])

        # Actual observed total time for focal driver (if finished)
        actual_drv_total_s = next(
            (f["total_s"] for f in field_totals if f["driver_code"] == driver_code.upper()), None
        )

        # Normalize pit stop schedule >= from_lap
        parsed_stops = sorted(
            [
                PitStopPlan(pit_lap=int(p["pit_lap"]), next_compound=str(p["next_compound"]).upper())
                for p in pit_stops
                if int(p["pit_lap"]) >= from_lap and int(p["pit_lap"]) < total_laps
            ],
            key=lambda x: x.pit_lap,
        )
        stop_map = {s.pit_lap: s.next_compound for s in parsed_stops}

        # Run Correlated Monte Carlo simulation (AR(1) pace correlation + Persistent Markov SC/VSC)
        ar_rho = 0.48
        sc_continue_prob = 0.72  # Expected SC persistence = 1 / (1 - 0.72) = 3.57 laps
        sigma_innov = 220.0 * np.sqrt(1.0 - ar_rho ** 2)
        rng = np.random.default_rng(seed)
        sim_totals = np.zeros(n_monte_carlo)
        sim_positions = np.zeros(n_monte_carlo, dtype=int)
        lap_traces = np.zeros((n_monte_carlo, total_laps - from_lap + 1))

        for sim_i in range(n_monte_carlo):
            cur_comp = init_comp
            cur_age = init_age
            cum_s = elapsed_pre_s
            sc_active = False
            ar_err_ms = 0.0
            deg_shock = float(np.clip(rng.normal(1.0, 0.14), 0.7, 1.4))

            for idx, ln in enumerate(range(from_lap, total_laps + 1)):
                # Persistent Markov Safety Car regime transition
                if ln > 2 and ln < total_laps - 2:
                    if sc_active:
                        sc_active = bool(rng.random() < sc_continue_prob)
                    else:
                        sc_active = bool(rng.random() < sc_probability_per_lap)
                else:
                    sc_active = False

                in_sc = sc_active
                b_info = benchmarks.get(cur_comp)
                deg_slope = (
                    (b_info["deg_p50_ms_per_lap"] if b_info else DEFAULT_DEG_MS.get(cur_comp, 60.0))
                    * deg_multiplier
                    * deg_shock
                )
                typ_max = b_info["typical_max_stint_laps"] if b_info else 28
                comp_off = COMPOUND_PACE_OFFSET_MS.get(cur_comp, 0.0) - COMPOUND_PACE_OFFSET_MS.get(init_comp, 0.0)

                # Nonlinear cliff + fuel burn + AR(1) autocorrelated pace residual
                cliff = 1.0 + max(0.0, (cur_age - typ_max * 0.85) / 7.0) ** 1.35 * 0.4
                fuel_saving = (ln - from_lap) * FUEL_CORRECTION_MS_PER_LAP
                ar_err_ms = ar_rho * ar_err_ms + float(rng.normal(0.0, sigma_innov))
                lap_ms = base_pace_ms + comp_off + (deg_slope * cur_age * cliff) - fuel_saving + ar_err_ms

                if in_sc:
                    lap_ms *= 1.35

                # Traffic risk after pit exit or mid-pack
                if cur_age <= 3 and ln > from_lap:
                    if rng.random() < 0.38:
                        lap_ms += traffic_penalty_s * 1000.0 * rng.uniform(0.5, 1.3)

                # Pit stop execution
                if ln in stop_map:
                    sc_pit_discount = 0.56 if in_sc else 1.0
                    pit_noise = float(rng.normal(0.0, 0.65))
                    cum_s += max(10.0, pit_loss_s * sc_pit_discount + pit_noise)
                    cur_comp = stop_map[ln]
                    cur_age = 0
                    deg_shock = float(np.clip(rng.normal(1.0, 0.14), 0.7, 1.4))

                cum_s += lap_ms / 1000.0
                lap_traces[sim_i, idx] = cum_s
                cur_age += 1

            sim_totals[sim_i] = cum_s
            if len(other_totals) > 0:
                pos_est = 1 + int(np.sum(other_totals < cum_s))
            else:
                pos_est = start_pos
            sim_positions[sim_i] = pos_est

        # Compute summary distributions
        pos_counts = {str(p): round(float(np.mean(sim_positions == p)), 3) for p in sorted(set(sim_positions))}
        p_gain = float(np.mean(sim_positions < start_pos))
        p_lose = float(np.mean(sim_positions > start_pos))

        # Sample lap trace every 2 laps or all if short
        laps_axis = list(range(from_lap, total_laps + 1))
        trace_summary = []
        for idx, ln in enumerate(laps_axis):
            col = lap_traces[:, idx]
            trace_summary.append(
                {
                    "lap": ln,
                    "p50_cum_s": round(float(np.median(col)), 2),
                    "p10_cum_s": round(float(np.percentile(col, 10)), 2),
                    "p90_cum_s": round(float(np.percentile(col, 90)), 2),
                }
            )

        return {
            "supported": True,
            "disclaimer": "Counterfactual Monte Carlo simulation — represents modelled uncertainty under explicit assumptions, not observed historical certainty.",
            "season": season,
            "round_number": round_number,
            "race_name": str(race_row[0]["race_name"]),
            "driver_code": driver_code.upper(),
            "from_lap": from_lap,
            "total_laps": total_laps,
            "start_position": start_pos,
            "pit_stops": [{"pit_lap": s.pit_lap, "next_compound": s.next_compound} for s in parsed_stops],
            "expected_total_time_s": round(float(np.mean(sim_totals)), 2),
            "time_p10_s": round(float(np.percentile(sim_totals, 10)), 2),
            "time_p90_s": round(float(np.percentile(sim_totals, 90)), 2),
            "cvar90_s": round(float(np.mean(np.sort(sim_totals)[max(0, int(0.9 * len(sim_totals))):])), 2),
            "actual_observed_total_s": round(actual_drv_total_s, 2) if actual_drv_total_s else None,
            "expected_delta_vs_actual_s": round(float(np.mean(sim_totals)) - actual_drv_total_s, 2)
            if actual_drv_total_s
            else None,
            "expected_position": round(float(np.mean(sim_positions)), 2),
            "position_p10": int(np.percentile(sim_positions, 10)),
            "position_p90": int(np.percentile(sim_positions, 90)),
            "prob_gain_positions": round(p_gain, 3),
            "prob_lose_positions": round(p_lose, 3),
            "position_distribution": pos_counts,
            "assumptions": {
                "pit_loss_s": pit_loss_s,
                "sc_probability_per_lap": sc_probability_per_lap,
                "traffic_penalty_s": traffic_penalty_s,
                "deg_multiplier": deg_multiplier,
                "fuel_correction_ms_per_lap": FUEL_CORRECTION_MS_PER_LAP,
                "ar1_rho": ar_rho,
                "n_monte_carlo": n_monte_carlo,
                "base_pace_ms": round(base_pace_ms, 1),
            },
            "lap_trace": trace_summary,
            "_raw_totals": sim_totals.tolist(),
        }

    def optimize_pareto_strategies(
        self,
        season: int,
        round_number: int,
        driver_code: str,
        from_lap: int = 1,
        candidate_compounds: Optional[List[str]] = None,
        n_monte_carlo: int = 120,
    ) -> Dict[str, Any]:
        """
        Evaluates candidate 1-stop and 2-stop windows with Common Random Numbers (CRN, shared seed=42),
        computing CVaR-90%, Expected Decision Regret E[T - min_c T_c], and non-dominated Pareto frontier.
        """
        comps = candidate_compounds or ["HARD", "MEDIUM", "SOFT"]
        race_row = self.duck.query(
            "SELECT total_laps, race_name FROM races WHERE season=? AND round_number=?",
            [season, round_number],
        )
        if not race_row:
            return {"supported": False, "reason": "Race not found"}
        total_laps = int(race_row[0]["total_laps"] or 56)
        start_w = max(from_lap + 3, int(round(total_laps * 0.28)))
        end_w = min(total_laps - 6, int(round(total_laps * 0.72)))
        step = max(3, (end_w - start_w) // 4)
        pit_laps = list(range(start_w, end_w + 1, step))[:5]

        candidates: List[Dict[str, Any]] = []
        raw_matrix: List[np.ndarray] = []
        CRN_SEED = 42

        for p1 in pit_laps:
            for c1 in comps:
                sim = self.simulate_race_strategy(
                    season, round_number, driver_code,
                    pit_stops=[{"pit_lap": p1, "next_compound": c1}],
                    from_lap=from_lap, n_monte_carlo=n_monte_carlo, seed=CRN_SEED,
                )
                if sim.get("supported"):
                    raw_matrix.append(np.asarray(sim["_raw_totals"], dtype=float))
                    candidates.append({
                        "label": f"1-Stop L{p1} -> {c1[0]}",
                        "stops": 1,
                        "pit_stops": sim["pit_stops"],
                        "expected_total_time_s": sim["expected_total_time_s"],
                        "time_p10_s": sim["time_p10_s"],
                        "time_p90_s": sim["time_p90_s"],
                        "cvar90_s": sim["cvar90_s"],
                        "downside_spread_s": round(sim["time_p90_s"] - sim["expected_total_time_s"], 2),
                        "expected_position": sim["expected_position"],
                        "prob_gain_positions": sim["prob_gain_positions"],
                    })

        if total_laps - from_lap > 24:
            p1_a = max(from_lap + 3, int(round(total_laps * 0.25)))
            p2_a = min(total_laps - 6, int(round(total_laps * 0.65)))
            if p2_a > p1_a + 8:
                for pair in [("MEDIUM", "HARD"), ("MEDIUM", "SOFT"), ("HARD", "SOFT")]:
                    sim = self.simulate_race_strategy(
                        season, round_number, driver_code,
                        pit_stops=[{"pit_lap": p1_a, "next_compound": pair[0]}, {"pit_lap": p2_a, "next_compound": pair[1]}],
                        from_lap=from_lap, n_monte_carlo=n_monte_carlo, seed=CRN_SEED,
                    )
                    if sim.get("supported"):
                        raw_matrix.append(np.asarray(sim["_raw_totals"], dtype=float))
                        candidates.append({
                            "label": f"2-Stop L{p1_a}->{pair[0][0]}, L{p2_a}->{pair[1][0]}",
                            "stops": 2,
                            "pit_stops": sim["pit_stops"],
                            "expected_total_time_s": sim["expected_total_time_s"],
                            "time_p10_s": sim["time_p10_s"],
                            "time_p90_s": sim["time_p90_s"],
                            "cvar90_s": sim["cvar90_s"],
                            "downside_spread_s": round(sim["time_p90_s"] - sim["expected_total_time_s"], 2),
                            "expected_position": sim["expected_position"],
                            "prob_gain_positions": sim["prob_gain_positions"],
                        })

        if raw_matrix:
            mat = np.vstack(raw_matrix)  # (C, n_mc)
            oracle_per_rollout = np.min(mat, axis=0)
            for idx_c, cand in enumerate(candidates):
                reg_vec = mat[idx_c] - oracle_per_rollout
                tot_vec = np.sort(mat[idx_c])
                k_tail = max(1, int(np.ceil(0.10 * len(tot_vec))))
                tail_vec = tot_vec[len(tot_vec) - k_tail :]
                cand["expected_regret_s"] = round(float(np.mean(reg_vec)), 2)
                cand["expected_regret_mcse_s"] = round(float(np.std(reg_vec, ddof=1) / np.sqrt(len(reg_vec))), 3) if len(reg_vec) > 1 else 0.0
                cand["cvar90_mcse_s"] = round(float(np.std(tail_vec, ddof=1) / np.sqrt(len(tail_vec))), 3) if len(tail_vec) > 1 else 0.0

        for i, a in enumerate(candidates):
            dominated = False
            for j, b in enumerate(candidates):
                if i == j:
                    continue
                if (
                    b["expected_total_time_s"] <= a["expected_total_time_s"]
                    and b["cvar90_s"] <= a["cvar90_s"]
                    and (b["expected_total_time_s"] < a["expected_total_time_s"] or b["cvar90_s"] < a["cvar90_s"])
                ):
                    dominated = True
                    break
            a["pareto_optimal"] = not dominated

        candidates.sort(key=lambda x: (not x["pareto_optimal"], x["expected_total_time_s"]))
        return {
            "supported": True,
            "method": "CRN_AR1_CVaR90_Regret",
            "season": season,
            "round_number": round_number,
            "driver_code": driver_code.upper(),
            "from_lap": from_lap,
            "candidates_evaluated": len(candidates),
            "pareto_frontier": [c for c in candidates if c["pareto_optimal"]],
            "all_candidates": candidates,
        }

    def simulate_adaptive_decision_tree(
        self,
        season: int,
        round_number: int,
        driver_code: str,
        nominal_pit_lap: int,
        nominal_compound: str = "HARD",
        from_lap: int = 1,
        sc_opportunity_prob: float = 0.22,
    ) -> Dict[str, Any]:
        """
        Evaluates a two-stage adaptive pit decision tree (nominal green box at P_base vs
        opportunistic early box if Safety Car appears in [from_lap, P_base - 1]).
        """
        nominal = self.simulate_race_strategy(
            season, round_number, driver_code,
            pit_stops=[{"pit_lap": nominal_pit_lap, "next_compound": nominal_compound}],
            from_lap=from_lap, sc_probability_per_lap=0.0, n_monte_carlo=100, seed=42,
        )
        early_sc_lap = max(from_lap + 1, nominal_pit_lap - 4)
        sc_branch = self.simulate_race_strategy(
            season, round_number, driver_code,
            pit_stops=[{"pit_lap": early_sc_lap, "next_compound": nominal_compound}],
            from_lap=from_lap, pit_loss_s=12.5, sc_probability_per_lap=0.0, n_monte_carlo=100, seed=42,
        )
        if not nominal.get("supported") or not sc_branch.get("supported"):
            return {"supported": False, "reason": "Insufficient data for adaptive tree."}

        ev_adaptive = (1.0 - sc_opportunity_prob) * nominal["expected_total_time_s"] + sc_opportunity_prob * sc_branch["expected_total_time_s"]
        return {
            "supported": True,
            "season": season,
            "round_number": round_number,
            "driver_code": driver_code.upper(),
            "sc_opportunity_prob": sc_opportunity_prob,
            "nominal_green_branch": {
                "pit_lap": nominal_pit_lap,
                "compound": nominal_compound,
                "expected_time_s": nominal["expected_total_time_s"],
                "cvar90_s": nominal["cvar90_s"],
            },
            "opportunistic_sc_branch": {
                "trigger_lap": early_sc_lap,
                "compound": nominal_compound,
                "expected_time_s": sc_branch["expected_total_time_s"],
                "cvar90_s": sc_branch["cvar90_s"],
            },
            "adaptive_expected_time_s": round(ev_adaptive, 2),
            "expected_saving_vs_rigid_s": round(nominal["expected_total_time_s"] - ev_adaptive, 2),
        }

    def forecast_championship(
        self,
        season: int,
        n_monte_carlo: int = 400,
        seed: int = 42,
    ) -> Dict[str, Any]:
        """
        Monte Carlo Drivers' & Constructors' Championship forecast grounded in observed
        completed-season standings and remaining calendar races (explicit SIMULATION provenance).
        """
        from datetime import datetime, timezone
        res_df = self.duck.query_df(
            """
            SELECT round_number, driver_code, constructor_id, position, points
            FROM session_results
            WHERE season=? AND session_code='R'
            ORDER BY round_number, position
            """,
            [season],
        )
        races_df = self.duck.query_df(
            "SELECT round_number, status FROM races WHERE season=? ORDER BY round_number",
            [season],
        )
        from apex.contracts import PredictionEnvelope
        as_of = datetime.now(timezone.utc).isoformat()
        if res_df.empty or races_df.empty:
            env = PredictionEnvelope(
                model_version="championship-mc-v1",
                as_of_timestamp=as_of,
                provenance="UNAVAILABLE",
                coverage="UNAVAILABLE",
                abstained=True,
                abstention_reason=f"No observed race classification records found for {season}.",
            ).model_dump()
            return {
                "supported": False,
                "abstained": True,
                "abstention_reason": env["abstention_reason"],
                "envelope": env,
                "season": season,
            }
        completed_rounds = sorted(int(r) for r in res_df["round_number"].unique())
        through_round = completed_rounds[-1]
        total_sched = int(len(races_df))
        remaining = max(0, total_sched - len(completed_rounds))

        cur_drv = res_df.groupby("driver_code")["points"].sum().to_dict()
        drv_team = res_df.sort_values("round_number").groupby("driver_code")["constructor_id"].last().to_dict()
        drivers = sorted(cur_drv.keys())
        mean_pts_by_d = {d: float(res_df[res_df["driver_code"] == d]["points"].mean()) for d in drivers}
        std_pts_by_d = {d: max(2.5, float(res_df[res_df["driver_code"] == d]["points"].std() or 5.0)) for d in drivers}

        rng = np.random.default_rng(seed)
        drv_wins = {d: 0 for d in drivers}
        con_wins: Dict[str, int] = {}
        sim_drv_totals = {d: [] for d in drivers}

        for _ in range(n_monte_carlo):
            sim_pts = dict(cur_drv)
            for _rem in range(remaining):
                scores = {d: rng.normal(mean_pts_by_d[d], std_pts_by_d[d]) for d in drivers}
                ranked = sorted(drivers, key=lambda d: scores[d], reverse=True)
                pts_scale = [25.0, 18.0, 15.0, 12.0, 10.0, 8.0, 6.0, 4.0, 2.0, 1.0]
                for idx_p, drv in enumerate(ranked[:10]):
                    sim_pts[drv] += pts_scale[idx_p]
            champ_d = max(drivers, key=lambda d: sim_pts[d])
            drv_wins[champ_d] += 1
            for d in drivers:
                sim_drv_totals[d].append(sim_pts[d])
            con_totals: Dict[str, float] = {}
            for d, pt in sim_pts.items():
                c = str(drv_team.get(d, "unknown"))
                con_totals[c] = con_totals.get(c, 0.0) + pt
            champ_c = max(con_totals.keys(), key=lambda c: con_totals[c])
            con_wins[champ_c] = con_wins.get(champ_c, 0) + 1

        driver_probs = [
            {
                "driver_code": d,
                "constructor_id": str(drv_team.get(d, "unknown")),
                "current_points": round(float(cur_drv[d]), 1),
                "projected_mean_points": round(float(np.mean(sim_drv_totals[d])), 1),
                "projected_p10": round(float(np.percentile(sim_drv_totals[d], 10)), 1),
                "projected_p90": round(float(np.percentile(sim_drv_totals[d], 90)), 1),
                "title_probability": round(drv_wins[d] / max(1, n_monte_carlo), 4),
            }
            for d in sorted(drivers, key=lambda x: (-drv_wins[x], -cur_drv[x]))
        ]
        constructor_probs = [
            {"constructor_id": c, "title_probability": round(cnt / max(1, n_monte_carlo), 4)}
            for c, cnt in sorted(con_wins.items(), key=lambda kv: -kv[1])
        ]
        cov_tier = "PARTIALLY_SUPPORTED" if remaining > 0 else "FULLY_SUPPORTED"
        env_ok = PredictionEnvelope(
            model_version="championship-mc-v1",
            as_of_timestamp=as_of,
            confidence=None,
            confidence_is_calibrated=False,
            uncertainty_metric="mc_p10_p90_points",
            provenance="SIMULATION",
            coverage=cov_tier,
            abstained=False,
        ).model_dump()
        return {
            "supported": True,
            "abstained": False,
            "provenance": "SIMULATION",
            "model_version": "championship-mc-v1",
            "as_of_timestamp": as_of,
            "coverage": cov_tier,
            "envelope": env_ok,
            "season": season,
            "through_round": through_round,
            "remaining_rounds": remaining,
            "n_monte_carlo": n_monte_carlo,
            "driver_title_probs": driver_probs[:15],
            "constructor_title_probs": constructor_probs,
        }
