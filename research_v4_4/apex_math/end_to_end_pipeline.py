"""
Genuine End-to-End Integrated Scientific Pipeline (PKG-03 -> PKG-04 -> PKG-05 -> PKG-07).

V4.3 Targeted Fixes:
- Dynamically generates race-distance-appropriate candidate strategies (no IndexError
  for short races like sched_laps=10) and abstains cleanly if no legal strategy exists
  (e.g., sched_laps=1 on a dry race).
- Generates valid rival strategies inside [1, sched_laps - 1] and validates all
  participants in PKG-07.
- Propagates upstream tyre degradation uncertainty (comp_deg_std) directly into
  both PKG-05 and PKG-07.
"""
from __future__ import annotations
from typing import Dict, List, Optional
import numpy as np
from .pkg03_tyre_deg import HierarchicalTyreModel
from .pkg04_laptime_ssm import LapObs, StudentTSwitchingPaceFilter
from .pkg05_strategy import CompoundProf, RegulatoryAssumptions, StratCand, evaluate_strategies
from .pkg07_race_sim import CarCfg, simulate_race


def _generate_candidates(sched_laps: int) -> List[StratCand]:
    if sched_laps < 2:
        return []
    cands: List[StratCand] = []
    l1_med = max(1, min(sched_laps - 1, int(round(0.40 * sched_laps))))
    l1_soft = max(1, min(sched_laps - 1, int(round(0.30 * sched_laps))))
    cands.append(StratCand(f"1STOP_M_H_L{l1_med}", "MEDIUM", ((l1_med, "HARD"),)))
    cands.append(StratCand(f"1STOP_S_H_L{l1_soft}", "SOFT", ((l1_soft, "HARD"),)))
    if sched_laps >= 6:
        s1 = max(1, int(round(0.25 * sched_laps)))
        s2 = max(s1 + 1, min(sched_laps - 1, int(round(0.60 * sched_laps))))
        if s2 < sched_laps:
            cands.append(StratCand(f"2STOP_S_M_H_L{s1}_L{s2}", "SOFT", ((s1, "MEDIUM"), (s2, "HARD"))))
    cands.append(StratCand(f"ILLEGAL_M_M_L{l1_med}", "MEDIUM", ((l1_med, "MEDIUM"),)))
    return cands


def run_integrated_race_pipeline(
    true_soft_deg: float = 0.12,
    true_med_deg: float = 0.06,
    true_hard_deg: float = 0.03,
    target_compound_check: str = "MEDIUM",
    sched_laps: int = 50,
    rules: Optional[RegulatoryAssumptions] = None,
    seed: int = 2026,
) -> Dict[str, object]:
    if not isinstance(sched_laps, (int, np.integer)) or isinstance(sched_laps, bool) or sched_laps < 1:
        return {"abstained": True, "abstention_reasons": ["INVALID_SCHEDULED_LAPS"]}

    eff_rules = rules or RegulatoryAssumptions()
    rng = np.random.default_rng(seed)

    # 1. Fit PKG-03 tyre degradation
    laps, ages, comps, teams, traf, times, clusters = [], [], [], [], [], [], []
    for cl in range(6):
        for c, slp, slen in [("SOFT", true_soft_deg, 14), ("MEDIUM", true_med_deg, 20), ("HARD", true_hard_deg, 28)]:
            for a in range(1, slen + 1):
                laps.append(a + 2); ages.append(a); comps.append(c)
                teams.append("APEX_TEAM"); traf.append(0.0); clusters.append(f"R{cl}")
                times.append(90.0 - 0.06 * (a + 2) + slp * a + rng.normal(0, 0.10))
    tyre_mod = HierarchicalTyreModel().fit(
        np.array(times), np.array(laps), np.array(ages),
        np.array(comps), np.array(teams), np.array(traf), cluster_ids=np.array(clusters),
    )

    check_est = tyre_mod.predict(target_compound_check, "APEX_TEAM", 10)
    if check_est.abstained:
        return {"abstained": True, "abstention_reasons": check_est.abstention_reasons}

    soft_est = tyre_mod.predict("SOFT", "APEX_TEAM", 10)
    med_est = tyre_mod.predict("MEDIUM", "APEX_TEAM", 12)
    hard_est = tyre_mod.predict("HARD", "APEX_TEAM", 15)

    # 2. Propagate PKG-03 drift into PKG-04 traffic-adjusted lap-time filter
    pace_filter = StudentTSwitchingPaceFilter()
    for ell in range(2, 10):
        pace_filter.update(LapObs(
            lap_number=ell, position=3, lap_time_s=90.2, interval_ahead_s=1.1,
            expected_drift_s=(med_est.expected_deg_s_per_lap or 0.06) - 0.06,
        ))
    fc = pace_filter.predict_next(pos=3, gap=0.9, cohort="CONDITIONAL_GREEN")
    if fc.abstained or fc.traffic_penalty_s is None or fc.latent_clean_s is None:
        return {"abstained": True, "abstention_reasons": fc.abstention_reasons}

    # 3. Compete multiple legal strategies in PKG-05 using upstream uncertainty
    def _std_from_ci(ci):
        return max(0.005, (ci[1] - ci[0]) / 3.29)

    profs = {
        "SOFT": CompoundProf("SOFT", -1.1, max(0.01, soft_est.expected_deg_s_per_lap), _std_from_ci(soft_est.statistical_ci90), 14, 0.04),
        "MEDIUM": CompoundProf("MEDIUM", -0.5, max(0.01, med_est.expected_deg_s_per_lap), _std_from_ci(med_est.statistical_ci90), 22, 0.02),
        "HARD": CompoundProf("HARD", 0.0, max(0.01, hard_est.expected_deg_s_per_lap), _std_from_ci(hard_est.statistical_ci90), 35, 0.01),
    }
    candidates = _generate_candidates(sched_laps)
    if not candidates:
        return {"abstained": True, "abstention_reasons": ["NO_FEASIBLE_LEGAL_STRATEGY"]}

    strat_evals = evaluate_strategies(
        candidates, profs, sched_laps=sched_laps,
        dirty_air_s=fc.traffic_penalty_s, n_mc=120, rules=eff_rules, seed=seed,
    )
    legal_evals = [e for e in strat_evals if e.fia_valid]
    if not legal_evals:
        return {"abstained": True, "abstention_reasons": ["NO_FEASIBLE_LEGAL_STRATEGY"]}
    selected = legal_evals[0]

    # 4. Run PKG-07 simulator with validated rival strategies AND propagated comp_deg_std
    selected_cand = next(c for c in candidates if c.strategy_id == selected.strategy_id)
    rival_pit_lap = max(1, min(sched_laps - 1, int(round(0.44 * sched_laps))))
    cars = [
        CarCfg("EGO", 1, fc.latent_clean_s, selected_cand.start_compound, selected_cand.pit_stops)
    ] + [
        CarCfg(f"RIVAL_{i}", i + 1, fc.latent_clean_s + 0.05 * i, "MEDIUM", ((rival_pit_lap, "HARD"),))
        for i in range(1, 10)
    ]
    comp_deg_means = {k: profs[k].deg_mean for k in profs}
    comp_deg_stds = {k: profs[k].deg_std for k in profs}
    sim_out = simulate_race(
        cars,
        {"SOFT": -1.1, "MEDIUM": -0.5, "HARD": 0.0},
        comp_deg_means,
        sched_laps=sched_laps,
        comp_deg_std=comp_deg_stds,
        dirty_air=fc.traffic_penalty_s,
        n_sims=60,
        reg_rules=eff_rules,
        validate_strategies=True,
        seed=seed,
    )
    ego_dist = next(d for d in sim_out if d.driver_id == "EGO")
    return {
        "abstained": False,
        "selected_strategy_id": selected.strategy_id,
        "selected_pit_stops": list(selected.pit_stops),
        "selected_cvar90_s": selected.cvar90_s,
        "propagated_deg_stds": comp_deg_stds,
        "ego_win_prob": ego_dist.win_prob,
        "ego_exp_points": ego_dist.exp_points,
        "sum_win_prob": float(sum(d.win_prob for d in sim_out)),
    }
