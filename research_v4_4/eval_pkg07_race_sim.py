from __future__ import annotations

"""
Empirical Validation of V4.4 PKG-07: Coupled Multi-Car Race Simulator.

Strictly distinguishes CAUSAL PRE-RACE FORECASTING from counterfactual replay:
1. Pre-race inputs for each 2025 race (zero future leakage):
   - Circuit base lap time & pit-lane loss from 2022-2024 dry races
   - Compound offsets & deg from PKG-03 2022-2024 causal priors
   - Driver pre-race `base_pace_s` from pre-race Qualifying % offset (`best_q_ms` vs session median)
   - True pre-race starting `grid_position` (ties resolved by Qualifying order)
   - Historical 2022-2024 DNF per-lap hazard rate & FIA-valid nominal pit plan scaled to `scheduled_total_laps`
2. Evaluates across 2025 dry races (R1-11 early & R1-22 full):
   - Win, Podium, Top-10 Brier scores vs Empirical Grid-Position Base-Rate Baseline (2022-2024)
   - Expected Points MAE & Spearman Finish Rank Correlation vs Qualifying Grid Order Baseline
3. Tests `RaceClassificationRules` (90% threshold / no-result race guard) & `pkg07_race_sim.json` contract.
"""

from typing import Any, Dict, List
import numpy as np
import pandas as pd
from scipy.stats import spearmanr

from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_v4_4.apex_math.pkg05_strategy import RegulatoryAssumptions
from research_v4_4.apex_math.pkg07_race_sim import (
    CarCfg,
    RaceClassificationRules,
    simulate_race,
)
from research_v4_4.empirical_data import extract_clean_stint_laps, validate_against_v4_4_contract
from research_v4_4.eval_pkg05_strategy import _derive_train_priors


def _best_q(row: pd.Series) -> float | None:
    vals = [float(row[c]) for c in ("q1_ms", "q2_ms", "q3_ms") if pd.notna(row.get(c)) and float(row[c]) > 40000.0]
    return min(vals) if vals else None


def run_pkg07_validation(sandbox: ReadOnlyDevSandbox, races_df: pd.DataFrame) -> Dict[str, Any]:
    clean = extract_clean_stint_laps(sandbox, races_df)
    priors = _derive_train_priors(sandbox, races_df, clean)
    profs = priors["compound_profiles"]

    comp_off = {k: v.base_offset_s for k, v in profs.items()}
    comp_deg = {k: v.deg_mean for k, v in profs.items()}
    comp_std = {k: v.deg_std for k, v in profs.items()}

    res_r = sandbox.dev_results("R").copy()
    res_q = sandbox.dev_results("Q").copy()
    res_q["best_q_ms"] = res_q.apply(_best_q, axis=1)

    # Historical 2022-2024 empirical Grid-Position Base Rates (win/podium/top10/points) & per-lap DNF hazard
    tr_r = res_r[res_r["season"] <= 2024].copy()
    tr_grid = tr_r[tr_r["grid_position"].notna() & (tr_r["grid_position"] >= 1)].copy()
    tr_grid["g"] = tr_grid["grid_position"].astype(int)
    tr_grid["win"] = (tr_grid["position"] == 1).astype(float)
    tr_grid["podium"] = (tr_grid["position"] <= 3).astype(float)
    tr_grid["top10"] = (tr_grid["position"] <= 10).astype(float)
    grid_rates = tr_grid.groupby("g")[["win", "podium", "top10", "points"]].mean().to_dict("index")

    tot_laps_tr = float(tr_r["laps_completed"].fillna(0).sum())
    dnf_mask_tr = ~tr_r["status"].isin(["Finished", "+1 Lap", "+2 Laps", "+3 Laps", "Lapped"])
    dnf_rate_per_lap = float(np.clip(dnf_mask_tr.sum() / max(tot_laps_tr, 1.0), 0.0008, 0.006))

    val_races = races_df[(races_df["season"] == 2025) & (~races_df["is_wet_race"])].copy()
    reg_rules = RegulatoryAssumptions(require_two_dry_compounds=True, is_wet_declared=False, is_sprint_session=False)
    cls_rules = RaceClassificationRules(classification_min_lap_fraction=0.90, require_active_finisher_for_result=True)

    rows_eval: List[Dict[str, Any]] = []
    race_rhos_sim: List[float] = []
    race_rhos_grid: List[float] = []
    sample_contracts: List[Dict[str, Any]] = []

    for r in val_races.itertuples():
        rnd = int(r.round_number)
        rid = str(r.race_id)
        sched_laps = int(r.scheduled_total_laps)
        cir = str(r.circuit_id)
        base_lap = float(priors["circuit_base_lap_s"].get(cir, 90.0))
        pit_green = float(priors["circuit_pit_loss_s"].get(cir, priors["global_pit_loss_s"]))
        pit_sc = round(0.53 * pit_green, 2)
        sc_prob = float(priors["global_sc_prob_per_lap"])

        rr = res_r[(res_r["season"] == 2025) & (res_r["round_number"] == rnd)].copy()
        qq = res_q[(res_q["season"] == 2025) & (res_q["round_number"] == rnd)].copy()
        if len(rr) < 10:
            continue

        q_med = float(qq["best_q_ms"].median()) if qq["best_q_ms"].notna().any() else 90000.0
        q_map = {str(x.driver_code): float(x.best_q_ms) for x in qq.itertuples() if pd.notna(x.best_q_ms)}

        # Sort strictly by pre-race grid / Q time to enforce unique grid_pos >= 1 required by PKG-07
        rr["raw_grid"] = rr["grid_position"].fillna(99).astype(int).replace({0: 99})
        rr["q_ms_fill"] = [q_map.get(str(d), q_med * 1.03) for d in rr["driver_code"]]
        rr = rr.sort_values(["raw_grid", "q_ms_fill", "driver_code"]).reset_index(drop=True)

        pit_lap_a = max(4, int(round(0.38 * sched_laps)))
        pit_lap_b = max(4, int(round(0.45 * sched_laps)))
        cars: List[CarCfg] = []
        for idx, cr in enumerate(rr.itertuples()):
            gpos = idx + 1
            q_pct = (cr.q_ms_fill - q_med) / max(q_med, 1.0)
            pace_s = float(np.clip(base_lap * (1.0 + 0.65 * q_pct), 55.0, 140.0))
            start_cmp = "SOFT" if gpos <= 6 else ("MEDIUM" if gpos <= 14 else "HARD")
            plan = ((pit_lap_a, "HARD"),) if start_cmp != "HARD" else ((pit_lap_b, "MEDIUM"),)
            cars.append(CarCfg(str(cr.driver_code), gpos, round(pace_s, 3), start_cmp, plan, dnf_prob=round(dnf_rate_per_lap, 5)))

        dists = simulate_race(
            cars, comp_off, comp_deg, sched_laps, comp_deg_std=comp_std,
            sc_prob=sc_prob, pit_green=pit_green, pit_sc=pit_sc,
            n_sims=150, rules=cls_rules, reg_rules=reg_rules, validate_strategies=True, seed=2025 + rnd,
        )
        dist_map = {d.driver_id: d for d in dists}

        sim_ranks, grid_ranks, actual_ranks = [], [], []
        for idx, cr in enumerate(rr.itertuples()):
            drv = str(cr.driver_code)
            gpos = idx + 1
            d_obj = dist_map[drv]
            act_pos = int(cr.position) if pd.notna(cr.position) else len(rr)
            act_pts = float(cr.points) if pd.notna(cr.points) else 0.0
            gr = grid_rates.get(min(gpos, 20), {"win": 0.0, "podium": 0.0, "top10": 0.2, "points": 1.0})

            rows_eval.append({
                "race_id": rid,
                "round_number": rnd,
                "driver_code": drv,
                "y_win": 1.0 if act_pos == 1 else 0.0,
                "y_podium": 1.0 if act_pos <= 3 else 0.0,
                "y_top10": 1.0 if act_pos <= 10 else 0.0,
                "y_points": act_pts,
                "sim_win": d_obj.win_prob,
                "sim_podium": d_obj.podium_prob,
                "sim_top10": d_obj.top10_prob,
                "sim_pts": d_obj.exp_points,
                "base_win": float(gr["win"]),
                "base_podium": float(gr["podium"]),
                "base_top10": float(gr["top10"]),
                "base_pts": float(gr["points"]),
            })
            sim_ranks.append(-d_obj.exp_points)
            grid_ranks.append(gpos)
            actual_ranks.append(act_pos)

            if len(sample_contracts) < 2:
                payload = {
                    "contract_id": "APEX-PROPOSED-SIM-09",
                    "model_version": "pkg07-v4.4-empirical",
                    "readiness_status": "RESEARCH_ONLY",
                    "abstained": False,
                    "abstention_reasons": [],
                    "driver_id": d_obj.driver_id,
                    "win_prob": round(d_obj.win_prob, 4),
                    "podium_prob": round(d_obj.podium_prob, 4),
                    "top10_prob": round(d_obj.top10_prob, 4),
                    "dnf_prob": round(d_obj.dnf_prob, 4),
                    "no_result_race_prob": round(d_obj.no_result_race_prob, 4),
                    "exp_points": round(d_obj.exp_points, 3),
                }
                payload["contract_check"] = validate_against_v4_4_contract(payload, "pkg07_race_sim.json")
                sample_contracts.append(payload)

        rho_s = float(spearmanr(sim_ranks, actual_ranks).statistic)
        rho_g = float(spearmanr(grid_ranks, actual_ranks).statistic)
        if np.isfinite(rho_s):
            race_rhos_sim.append(rho_s)
        if np.isfinite(rho_g):
            race_rhos_grid.append(rho_g)

    ev = pd.DataFrame(rows_eval)

    def _agg(df_sub: pd.DataFrame) -> Dict[str, Any]:
        if df_sub.empty:
            return {"n_driver_races": 0}
        return {
            "n_driver_races": int(len(df_sub)),
            "n_races": int(df_sub["race_id"].nunique()),
            "win_brier": {"pkg07": round(float(np.mean((df_sub["sim_win"] - df_sub["y_win"]) ** 2)), 4), "grid_base_rate": round(float(np.mean((df_sub["base_win"] - df_sub["y_win"]) ** 2)), 4)},
            "podium_brier": {"pkg07": round(float(np.mean((df_sub["sim_podium"] - df_sub["y_podium"]) ** 2)), 4), "grid_base_rate": round(float(np.mean((df_sub["base_podium"] - df_sub["y_podium"]) ** 2)), 4)},
            "top10_brier": {"pkg07": round(float(np.mean((df_sub["sim_top10"] - df_sub["y_top10"]) ** 2)), 4), "grid_base_rate": round(float(np.mean((df_sub["base_top10"] - df_sub["y_top10"]) ** 2)), 4)},
            "exp_points_mae": {"pkg07": round(float(np.mean(np.abs(df_sub["sim_pts"] - df_sub["y_points"]))), 3), "grid_base_rate": round(float(np.mean(np.abs(df_sub["base_pts"] - df_sub["y_points"]))), 3)},
        }

    # Audit RaceClassificationRules active 90% threshold vs legacy no-truncation test
    red_flag_guard = simulate_race(
        [CarCfg("DRV1", 1, 90.0, "MEDIUM", ((12, "HARD"),), dnf_prob=0.0), CarCfg("DRV2", 2, 90.3, "MEDIUM", ((12, "HARD"),), dnf_prob=0.0)],
        {"MEDIUM": 0.0, "HARD": 0.3}, {"MEDIUM": 0.04, "HARD": 0.02},
        sched_laps=53, sc_prob=0.0, n_sims=20,
        rules=RaceClassificationRules(classification_min_lap_fraction=0.90, require_active_finisher_for_result=True),
        reg_rules=reg_rules, seed=99,
    )

    return {
        "package": "PKG-07",
        "readiness_status": "RESEARCH_ONLY",
        "causal_dnf_hazard_per_lap": round(dnf_rate_per_lap, 5),
        "early_2025_r1_11": _agg(ev[ev["round_number"] <= 11]),
        "full_2025_r1_22": _agg(ev),
        "mean_race_spearman_rho": {
            "pkg07_sim": round(float(np.mean(race_rhos_sim)), 4) if race_rhos_sim else None,
            "grid_order_baseline": round(float(np.mean(race_rhos_grid)), 4) if race_rhos_grid else None,
        },
        "classification_rule_audit": {
            "min_lap_fraction": 0.90,
            "healthy_dry_no_result_prob": red_flag_guard[0].no_result_race_prob,
        },
        "sample_contract_outputs": sample_contracts,
    }


if __name__ == "__main__":
    import json
    from research_v4_4.empirical_data import load_verified_dev_races

    sb = ReadOnlyDevSandbox()
    races = load_verified_dev_races(sb)
    print(json.dumps(run_pkg07_validation(sb, races), indent=2))
