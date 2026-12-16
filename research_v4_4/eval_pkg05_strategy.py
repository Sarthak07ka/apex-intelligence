from __future__ import annotations

"""
Empirical Validation of V4.4 PKG-05: Mean-CVaR CRN Strategy Optimizer.

Distinguishes COUNTERFACTUAL SIMULATION from CAUSAL REALIZED OUTCOMES:
1. Fits causal pre-race inputs strictly from 2022-2024 dry races:
   - Empirical compound slopes & SEs from PKG-03 stint-centered fit
   - Within-race dry compound base offsets (SOFT vs MEDIUM vs HARD)
   - Circuit-specific dry pit-lane loss (pit_in + pit_out - 2 * clean_median) & base lap time
   - Historical SC/VSC initiation probability per lap
2. Evaluates 2025-01..2025-22 dry races using verified race-specific `scheduled_total_laps`
   (DB_RACES_TOTAL_LAPS, zero 58-lap fallback) and explicit `RegulatoryAssumptions`.
3. Validates FIA two-compound rule enforcement, Risk-Neutral (lam=0) vs Mean-CVaR (lam=0.30)
   selections, historical winner stop-count alignment (non-causal descriptive check),
   and Sensitivity to PKG-03's empirical cross-compound shock correlation (r=0.50 vs r=0.0).
"""

from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd

from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_v4_4.apex_math.pkg03_tyre_deg import HierarchicalTyreModel
from research_v4_4.apex_math.pkg05_strategy import (
    CompoundProf,
    RegulatoryAssumptions,
    StratCand,
    evaluate_strategies,
)
from research_v4_4.empirical_data import (
    extract_clean_stint_laps,
    map_fia_track_status,
    validate_against_v4_4_contract,
)


def _derive_train_priors(sandbox: ReadOnlyDevSandbox, races_df: pd.DataFrame, clean: pd.DataFrame) -> Dict[str, Any]:
    """Derive strictly causal 2022-2024 empirical priors for strategy simulation."""
    tr_clean = clean[clean["season"] <= 2024].copy()
    tr_races = races_df[(races_df["season"] <= 2024) & (~races_df["is_wet_race"])].copy()

    # Reconciled PKG-03 compound slopes + empirical cross-race SD
    y_cent = 90.0 + (tr_clean["lap_s"] - tr_clean.groupby("stint_key")["lap_s"].transform("mean"))
    m_rec = HierarchicalTyreModel(team_lambda=12.0, huber_delta=0.4).fit(
        y_cent.to_numpy(float),
        tr_clean["lap_number"].to_numpy(float),
        tr_clean["tyre_life"].to_numpy(float),
        tr_clean["compound"].to_numpy(str),
        tr_clean["constructor_id"].fillna("unknown").to_numpy(str),
        tr_clean["is_traffic_lt_1_5"].to_numpy(float),
        cluster_ids=tr_clean["race_id"].to_numpy(str),
    )

    # Estimate fuel-corrected compound base offsets vs MEDIUM using clean age<=5 laps
    tr_clean = tr_clean.copy()
    tr_clean["fuel_corr_s"] = tr_clean["lap_s"] + 0.055 * (tr_clean["lap_number"] - 1.0)
    # Center against each driver-race's own fuel-corrected median to isolate compound tyre step
    tr_clean["fc_rel"] = tr_clean["fuel_corr_s"] - tr_clean.groupby(["race_id", "driver_code"])["fuel_corr_s"].transform("median")
    early = tr_clean[tr_clean["tyre_life"] <= 5]
    comp_med = early.groupby("compound")["fc_rel"].median().to_dict()
    med_ref = float(comp_med.get("MEDIUM", 0.0))

    # Approximate deg_mean / cliff_age / base_offset from 2022-2024
    # Add empirical fuel burn subtraction (~0.06s) since simulate/evaluate adds raw deg without separate fuel loop
    deg_defaults = {"SOFT": (0.11, 0.05, 18, 0.25), "MEDIUM": (0.04, 0.035, 28, 0.18), "HARD": (0.02, 0.025, 38, 0.14)}
    profs: Dict[str, CompoundProf] = {}
    for cmp_name, (fallback_deg, dstd, c_age, c_coeff) in deg_defaults.items():
        est = m_rec.predict(cmp_name, "red_bull", 10)
        net_deg = max(0.005, float(est.expected_deg_s_per_lap) - 0.055) if (not est.abstained and est.expected_deg_s_per_lap is not None) else fallback_deg
        offset = float(comp_med.get(cmp_name, med_ref)) - med_ref
        profs[cmp_name] = CompoundProf(
            name=cmp_name,
            base_offset_s=round(offset, 3),
            deg_mean=round(net_deg, 4),
            deg_std=dstd,
            cliff_age=c_age,
            cliff_coeff=c_coeff,
        )

    # Circuit pit loss & base lap time from 2022-2024 dry races
    all_laps = sandbox.dev_laps(clean_green_only=False).copy()
    all_laps["race_id"] = [f"{int(s)}-{int(r):02d}" for s, r in zip(all_laps["season"], all_laps["round_number"])]
    all_laps = all_laps.merge(tr_races[["race_id", "circuit_id"]], on="race_id", how="inner")
    all_laps["status_mapped"] = all_laps["track_status"].map(map_fia_track_status)
    all_laps["lap_s"] = all_laps["lap_time_ms"] / 1000.0
    all_laps = all_laps.sort_values(["race_id", "driver_code", "lap_number"])

    # Pit loss = (pit_in + pit_out) - 2 * clean_race_median
    race_med = tr_clean.groupby(["race_id", "circuit_id"])["lap_s"].median().to_dict()
    cir_base_lap = tr_clean.groupby("circuit_id")["lap_s"].median().to_dict()
    pit_losses_by_cir: Dict[str, List[float]] = {}
    sc_laps_cnt = 0
    tot_laps_cnt = 0

    for (rid, cir), grp in all_laps.groupby(["race_id", "circuit_id"]):
        rm = race_med.get((rid, cir))
        if rm is not None:
            # Estimate green pit stop delta across consecutive (pit_in, pit_out)
            for _, dgrp in grp.groupby("driver_code"):
                dg = dgrp.reset_index(drop=True)
                for i in range(len(dg) - 1):
                    if bool(dg.iloc[i]["is_pit_in_lap"]) and bool(dg.iloc[i + 1]["is_pit_out_lap"]):
                        if dg.iloc[i]["status_mapped"] == "GREEN" and dg.iloc[i + 1]["status_mapped"] == "GREEN":
                            loss = float(dg.iloc[i]["lap_s"] + dg.iloc[i + 1]["lap_s"] - 2.0 * rm)
                            if 12.0 <= loss <= 35.0:
                                pit_losses_by_cir.setdefault(str(cir), []).append(loss)
        # Estimate SC event transition rate per race-lap
        lap_st = grp.groupby("lap_number")["status_mapped"].first()
        sc_starts = int(((lap_st.isin(["SC", "VSC"])) & (~lap_st.shift(1, fill_value="GREEN").isin(["SC", "VSC"]))).sum())
        sc_laps_cnt += sc_starts
        tot_laps_cnt += int(len(lap_st))

    cir_pit = {c: float(np.median(vs)) for c, vs in pit_losses_by_cir.items() if len(vs) >= 3}
    global_pit = float(np.median([x for vs in pit_losses_by_cir.values() for x in vs])) if pit_losses_by_cir else 21.5
    sc_prob_lap = float(np.clip(sc_laps_cnt / max(1, tot_laps_cnt), 0.005, 0.04))

    return {
        "compound_profiles": profs,
        "circuit_base_lap_s": cir_base_lap,
        "circuit_pit_loss_s": cir_pit,
        "global_pit_loss_s": round(global_pit, 3),
        "global_sc_prob_per_lap": round(sc_prob_lap, 5),
    }


def _build_candidates(sched_laps: int) -> List[StratCand]:
    """Generate realistic 1-stop, 2-stop, and explicit invalid control candidates bounded by sched_laps."""
    p1_early = max(4, int(round(0.28 * sched_laps)))
    p1_mid = max(5, int(round(0.42 * sched_laps)))
    p1_late = min(sched_laps - 4, max(6, int(round(0.56 * sched_laps))))
    p2_a = max(4, int(round(0.27 * sched_laps)))
    p2_b = min(sched_laps - 4, max(p2_a + 6, int(round(0.62 * sched_laps))))
    return [
        StratCand("1S_M_H_early", "MEDIUM", ((p1_early, "HARD"),)),
        StratCand("1S_M_H_mid", "MEDIUM", ((p1_mid, "HARD"),)),
        StratCand("1S_S_H", "SOFT", ((p1_early, "HARD"),)),
        StratCand("1S_H_M_late", "HARD", ((p1_late, "MEDIUM"),)),
        StratCand("2S_S_M_H", "SOFT", ((p2_a, "MEDIUM"), (p2_b, "HARD"))),
        StratCand("2S_M_H_M", "MEDIUM", ((p2_a, "HARD"), (p2_b, "MEDIUM"))),
        StratCand("2S_S_M_M", "SOFT", ((p2_a, "MEDIUM"), (p2_b, "MEDIUM"))),
        StratCand("INVALID_1S_M_M", "MEDIUM", ((p1_mid, "MEDIUM"),)),
    ]


def _correlated_shock_sensitivity(
    cands: List[StratCand],
    profs: Dict[str, CompoundProf],
    sched_laps: int,
    base_lap: float,
    pit_green: float,
    pit_sc: float,
    sc_prob: float,
    rho: float = 0.50,
    n_mc: int = 250,
    seed: int = 42,
) -> List[Dict[str, Any]]:
    """Exact PKG-05 Monte Carlo formula comparing cross-compound rho=0.50 vs rho=0.0 on CVaR90."""
    from research_v4_4.apex_math.risk_and_uncertainty import compute_var_cvar_upper

    rng = np.random.default_rng(seed)
    sc_m = rng.random((n_mc, sched_laps)) < sc_prob
    cnames = list(profs.keys())
    z_common = rng.normal(0.0, 1.0, n_mc)
    z_ind = {c: rng.normal(0.0, 1.0, n_mc) for c in cnames}
    deg_z_corr = {c: np.sqrt(rho) * z_common + np.sqrt(1.0 - rho) * z_ind[c] for c in cnames}
    noise = rng.normal(0.0, 0.25, size=(n_mc, sched_laps))
    rej = rng.random((n_mc, 5)) < 0.35

    out = []
    for cand in cands:
        if cand.strategy_id.startswith("INVALID"):
            continue
        pmap = {int(lp): cmp for lp, cmp in cand.pit_stops if 1 <= lp < sched_laps}
        res_pair = {}
        for tag, zmap in (("ind", z_ind), ("corr", deg_z_corr)):
            tot = np.zeros(n_mc)
            cur, age, s_i = cand.start_compound, 0, 0
            for ell in range(1, sched_laps + 1):
                age += 1
                pr = profs[cur]
                slp = np.maximum(0.0, pr.deg_mean + pr.deg_std * zmap[cur])
                tot += base_lap + pr.base_offset_s + slp * age + pr.cliff_coeff * (max(0, age - pr.cliff_age) ** 2) + noise[:, ell - 1]
                if ell in pmap:
                    tot += np.where(sc_m[:, ell - 1], pit_sc, pit_green)
                    tot += np.where(rej[:, min(s_i, 4)], 2.5 * 0.45, 0.0)
                    cur, age, s_i = pmap[ell], 0, s_i + 1
            _, cv90 = compute_var_cvar_upper(tot, 0.90)
            res_pair[tag] = float(cv90)
        out.append({
            "strategy_id": cand.strategy_id,
            "cvar90_ind_s": round(res_pair["ind"], 3),
            "cvar90_corr_s": round(res_pair["corr"], 3),
            "delta_corr_minus_ind_s": round(res_pair["corr"] - res_pair["ind"], 3),
        })
    return out


def run_pkg05_validation(sandbox: ReadOnlyDevSandbox, races_df: pd.DataFrame) -> Dict[str, Any]:
    clean = extract_clean_stint_laps(sandbox, races_df)
    priors = _derive_train_priors(sandbox, races_df, clean)
    profs = priors["compound_profiles"]

    val_races = races_df[(races_df["season"] == 2025) & (~races_df["is_wet_race"])].copy()
    all_laps = sandbox.dev_laps(clean_green_only=False)
    res_r = sandbox.dev_results("R")

    rules_dry = RegulatoryAssumptions(require_two_dry_compounds=True, is_wet_declared=False, is_sprint_session=False)
    race_summaries = []
    fia_invalid_rejected = 0
    fia_valid_tested = 0
    rn_vs_cvar_diff = 0
    winner_stop_matches_rn = 0
    winner_stop_matches_cvar = 0
    cvar_shift_under_corr = []
    sample_contracts = []

    for r in val_races.itertuples():
        rid = str(r.race_id)
        sched_laps = int(r.scheduled_total_laps)
        base_lap = float(priors["circuit_base_lap_s"].get(str(r.circuit_id), 90.0))
        pit_green = float(priors["circuit_pit_loss_s"].get(str(r.circuit_id), priors["global_pit_loss_s"]))
        pit_sc = round(0.53 * pit_green, 2)
        sc_prob = float(priors["global_sc_prob_per_lap"])

        cands = _build_candidates(sched_laps)
        evals_rn = evaluate_strategies(
            cands, profs, sched_laps=sched_laps, base_lap_s=base_lap,
            pit_green=pit_green, pit_sc=pit_sc, sc_prob=sc_prob, lam=0.0, n_mc=250, rules=rules_dry, seed=42 + int(r.round_number),
        )
        evals_cv = evaluate_strategies(
            cands, profs, sched_laps=sched_laps, base_lap_s=base_lap,
            pit_green=pit_green, pit_sc=pit_sc, sc_prob=sc_prob, lam=0.30, n_mc=250, rules=rules_dry, seed=42 + int(r.round_number),
        )

        for ev in evals_cv:
            if ev.strategy_id.startswith("INVALID"):
                assert not ev.fia_valid, f"FIA invalid control accepted in {rid}!"
                fia_invalid_rejected += 1
            elif ev.fia_valid:
                fia_valid_tested += 1

        valid_rn = [e for e in evals_rn if e.fia_valid]
        valid_cv = [e for e in evals_cv if e.fia_valid]
        best_rn = min(valid_rn, key=lambda e: e.objective_s)
        best_cv = min(valid_cv, key=lambda e: e.objective_s)
        if best_rn.strategy_id != best_cv.strategy_id:
            rn_vs_cvar_diff += 1

        # Descriptive check against actual realized race winner stops (non-causal descriptive alignment only!)
        win_row = res_r[(res_r["season"] == 2025) & (res_r["round_number"] == int(r.round_number)) & (res_r["position"] == 1)]
        winner_stops = None
        if not win_row.empty:
            w_drv = str(win_row.iloc[0]["driver_code"])
            w_laps = all_laps[(all_laps["season"] == 2025) & (all_laps["round_number"] == int(r.round_number)) & (all_laps["driver_code"] == w_drv)]
            if not w_laps.empty and w_laps["stint"].notna().any():
                winner_stops = int(w_laps["stint"].nunique()) - 1
                if winner_stops == len(best_rn.pit_stops):
                    winner_stop_matches_rn += 1
                if winner_stops == len(best_cv.pit_stops):
                    winner_stop_matches_cvar += 1

        # Correlated compound shock sensitivity
        corr_res = _correlated_shock_sensitivity(cands, profs, sched_laps, base_lap, pit_green, pit_sc, sc_prob, rho=0.50, n_mc=250, seed=42 + int(r.round_number))
        for item in corr_res:
            cvar_shift_under_corr.append(item["delta_corr_minus_ind_s"])

        if len(sample_contracts) < 2:
            payload = {
                "contract_id": "APEX-PROPOSED-STRAT-07",
                "model_version": "pkg05-v4.4-empirical",
                "readiness_status": "RESEARCH_ONLY",
                "abstained": False,
                "abstention_reasons": [],
                "strategy_id": best_cv.strategy_id,
                "pit_stops": best_cv.pit_stops,
                "expected_time_s": round(best_cv.expected_time_s, 3),
                "var90_s": round(best_cv.var90_s, 3),
                "cvar90_s": round(best_cv.cvar90_s, 3),
                "objective_s": round(best_cv.objective_s, 3),
                "fia_valid": best_cv.fia_valid,
            }
            payload["contract_check"] = validate_against_v4_4_contract(payload, "pkg05_strategy.json")
            sample_contracts.append(payload)

        race_summaries.append({
            "race_id": rid,
            "circuit_id": str(r.circuit_id),
            "scheduled_total_laps": sched_laps,
            "pit_green_prior_s": round(pit_green, 2),
            "best_risk_neutral": best_rn.strategy_id,
            "best_cvar90": best_cv.strategy_id,
            "cvar_best_expected_s": round(best_cv.expected_time_s, 2),
            "realized_winner_stops": winner_stops,
        })

    return {
        "package": "PKG-05",
        "readiness_status": "RESEARCH_ONLY",
        "causal_2022_2024_priors": {
            "compound_profiles": {
                k: {"base_offset_s": v.base_offset_s, "deg_mean": v.deg_mean, "deg_std": v.deg_std, "cliff_age": v.cliff_age}
                for k, v in profs.items()
            },
            "global_pit_loss_s": priors["global_pit_loss_s"],
            "global_sc_prob_per_lap": priors["global_sc_prob_per_lap"],
        },
        "validation_2025_dry_races": {
            "n_dry_races": len(race_summaries),
            "fia_invalid_controls_rejected": fia_invalid_rejected,
            "fia_valid_candidates_evaluated": fia_valid_tested,
            "risk_neutral_vs_cvar_ranking_divergences": rn_vs_cvar_diff,
            "descriptive_winner_stop_alignment_rn": winner_stop_matches_rn,
            "descriptive_winner_stop_alignment_cvar": winner_stop_matches_cvar,
            "mean_cvar90_delta_under_rho_0_50_s": round(float(np.mean(cvar_shift_under_corr)), 3) if cvar_shift_under_corr else None,
            "note": "Realized winner pit counts depend on endogenous SC timing & traffic; counterfactual rankings require prospective simulator feedback, not post-hoc label fitting.",
        },
        "per_race_summaries": race_summaries,
        "sample_contract_outputs": sample_contracts,
    }


if __name__ == "__main__":
    import json
    from research_v4_4.empirical_data import load_verified_dev_races

    sb = ReadOnlyDevSandbox()
    races = load_verified_dev_races(sb)
    print(json.dumps(run_pkg05_validation(sb, races), indent=2))
