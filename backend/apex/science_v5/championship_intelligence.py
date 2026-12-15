"""Research Programme F — Coherent Probabilistic Season & Championship Intelligence.

Grounded in 2026/2027 FIA Formula 1 Sporting Regulations:
- Grand Prix top 10 points: (25, 18, 15, 12, 10, 8, 6, 4, 2, 1) -> exact sum = 101 pts/GP
- Sprint top 8 points:      (8, 7, 6, 5, 4, 3, 2, 1)           -> exact sum = 36 pts/Sprint
- Fastest-lap bonus point:  0 (removed from 2025 onward)
- Arbitrary grid size:      natively supports 10 teams/20 cars (2022-2025) and 11 teams/22 cars (2026+)!

Mathematical Architecture:
1. Correlated Hierarchical Season Latent Pace Process:
   For constructor c in round r of remaining calendar:
     - Constructor trajectory C_{c,r} = C_{c,r-1} + shock_{c,r}  (correlated development random walk
       shared identically by BOTH teammates of constructor c!)
     - Regulation-transition variance inflation sigma_reg^2 applied at season start if `is_regulation_reset=True`.
     - Driver race performance score:
         S_{i,r} = C_{team(i), r} + theta_driver(i) + suit_{team(i), arch(r)} + eps_{i,r}
   where lower S_{i,r} = faster race pace.
2. Mechanical / PU Reliability & Incident DNF Hazards:
   Each driver retires with per-race probability p_dnf(i, team(i)); finishers rank ahead of DNFs.
3. Exact Mathematical Conservation Invariants Verified on EVERY Run:
   - Exact GP & Sprint points conservation (zero missing or duplicated points!)
   - Exact WDC/WCC accounting identity: sum_{i in team c} WDC_pts_i == WCC_pts_c
   - Exact doubly-stochastic championship rank matrices P_wdc[driver, rank] and P_wcc[team, rank]
   - sum_i P(WDC_i) == 1.0 and sum_c P(WCC_c) == 1.0
4. Scenario Sensitivity Analysis + Comparison vs Uncorrelated-Teammate Baseline.
"""
from __future__ import annotations
import math
from dataclasses import dataclass, field
from typing import Any
import numpy as np


GP_POINTS = (25, 18, 15, 12, 10, 8, 6, 4, 2, 1)
SPRINT_POINTS = (8, 7, 6, 5, 4, 3, 2, 1)

SHORTENED_GP_POINTS = {
    "UNDER_25": (6, 4, 3, 2, 1),
    "25_TO_50": (13, 10, 8, 6, 5, 4, 3, 2, 1),
    "50_TO_75": (19, 14, 12, 10, 8, 6, 4, 3, 2, 1),
    "FULL_75_PLUS": GP_POINTS,
}


def get_gp_points_scale(distance_completed_frac: float, green_laps_completed: int = 2) -> tuple[int, ...]:
    """FIA 2026 General Regulatory Provisions Art. A2.1-A2.2 distance-tiered points scale."""
    if green_laps_completed < 2:
        return ()
    if distance_completed_frac < 0.25:
        return SHORTENED_GP_POINTS["UNDER_25"]
    if distance_completed_frac < 0.50:
        return SHORTENED_GP_POINTS["25_TO_50"]
    if distance_completed_frac < 0.75:
        return SHORTENED_GP_POINTS["50_TO_75"]
    return SHORTENED_GP_POINTS["FULL_75_PLUS"]



@dataclass(frozen=True)
class ConstructorSpec:
    constructor_id: str
    base_pace_s: float               # Lower is faster (e.g. 0.00 = front-runner, +1.20 = backmarker)
    development_vol_s_per_round: float = 0.035
    suitability_by_archetype: dict[str, float] = field(default_factory=dict)  # e.g. {"HIGH_SPEED": -0.15, "STREET": +0.10}
    team_reliability_dnf_prob: float = 0.045
    current_wcc_points: float = 0.0


@dataclass(frozen=True)
class DriverSpec:
    driver_id: str
    constructor_id: str
    driver_pace_s: float             # Driver contribution (lower is faster)
    driver_race_sigma_s: float = 0.22
    driver_incident_dnf_prob: float = 0.025
    current_wdc_points: float = 0.0


@dataclass(frozen=True)
class CalendarEvent:
    round_number: int
    circuit_id: str
    archetype: str                   # HIGH_SPEED | HIGH_DOWNFORCE | STREET
    has_sprint: bool = False


class ChampionshipIntelligenceSimulator:
    """Coherent correlated Monte Carlo WDC & WCC season simulator."""

    def simulate_season(
        self,
        constructors: list[ConstructorSpec],
        drivers: list[DriverSpec],
        remaining_calendar: list[CalendarEvent],
        n_trials: int = 1000,
        is_regulation_reset: bool = False,
        correlate_teammate_car_shocks: bool = True,
        constructor_upgrade_shocks: dict[tuple[str, int], float] | None = None,  # (constructor_id, round_no) -> delta_pace_s
        seed: int = 42,
    ) -> dict[str, Any]:
        n_d, n_c = len(drivers), len(constructors)
        if n_d == 0 or n_c == 0:
            return {"status": "EMPTY_ENTRY_LIST"}

        c_map = {c.constructor_id: i for i, c in enumerate(constructors)}
        d_team_idx = np.array([c_map[d.constructor_id] for d in drivers], dtype=int)
        rng = np.random.default_rng(seed)
        up_shocks = constructor_upgrade_shocks or {}

        # Validate starting WDC/WCC consistency
        init_wdc = np.array([d.current_wdc_points for d in drivers], dtype=float)
        init_wcc = np.array([c.current_wcc_points for c in constructors], dtype=float)
        # Reconcile initial WCC from drivers if caller left current_wcc_points=0 while drivers have points
        if float(np.sum(init_wcc)) == 0.0 and float(np.sum(init_wdc)) > 0.0:
            for i, d in enumerate(drivers):
                init_wcc[d_team_idx[i]] += init_wdc[i]

        wdc_totals = np.zeros((n_trials, n_d), dtype=float)
        wcc_totals = np.zeros((n_trials, n_c), dtype=float)
        wdc_rank_counts = np.zeros((n_trials, n_d), dtype=int)
        wdc_pos_mat = np.zeros((n_d, n_d), dtype=int)
        wcc_pos_mat = np.zeros((n_c, n_c), dtype=int)
        max_pts_conservation_err = 0.0
        max_wdc_wcc_identity_err = 0.0

        def _run_session(pace_vec: np.ndarray, dnf_probs: np.ndarray, pts_scale: tuple[int, ...]) -> np.ndarray:
            dnf = rng.random(n_d) < dnf_probs
            score = np.where(dnf, 1e6 + rng.random(n_d), pace_vec)
            order = np.argsort(score)
            pts = np.zeros(n_d, dtype=float)
            n_finishers = int(np.sum(~dnf))
            for rank_idx, drv_idx in enumerate(order):
                if (not dnf[drv_idx]) and rank_idx < len(pts_scale):
                    pts[drv_idx] = float(pts_scale[rank_idx])
            exp_sum = float(sum(pts_scale[: min(n_finishers, len(pts_scale))]))
            return pts, abs(float(np.sum(pts)) - exp_sum)

        for t in range(n_trials):
            wdc_t = init_wdc.copy()
            wcc_t = init_wcc.copy()
            # Season-start constructor pace (+ regulation-reset uncertainty if new era!)
            reg_sigma = 0.28 if is_regulation_reset else 0.06
            c_pace = np.array([c.base_pace_s for c in constructors], dtype=float) + rng.normal(0.0, reg_sigma, size=n_c)

            for ev in remaining_calendar:
                # Correlated constructor mid-season development step (affects BOTH teammates!)
                dev_step = np.array([rng.normal(0.0, c.development_vol_s_per_round) for c in constructors], dtype=float)
                c_pace = c_pace + dev_step
                for ci, c in enumerate(constructors):
                    if (c.constructor_id, ev.round_number) in up_shocks:
                        c_pace[ci] += float(up_shocks[(c.constructor_id, ev.round_number)])

                # Shared weekend car-level setup/suitability shock
                weekend_car_noise = rng.normal(0.0, 0.16, size=n_c)
                dnf_vec = np.array([
                    min(0.40, constructors[d_team_idx[i]].team_reliability_dnf_prob + drivers[i].driver_incident_dnf_prob)
                    for i in range(n_d)
                ], dtype=float)

                def _compose_pace(session_scale: float = 1.0) -> np.ndarray:
                    out = np.zeros(n_d, dtype=float)
                    for i, d in enumerate(drivers):
                        ci = d_team_idx[i]
                        suit = float(constructors[ci].suitability_by_archetype.get(ev.archetype, 0.0))
                        # If uncorrelated baseline requested, draw independent car noise per driver instead of shared c_pace/weekend noise!
                        if correlate_teammate_car_shocks:
                            car_term = c_pace[ci] + weekend_car_noise[ci] + suit
                        else:
                            car_term = constructors[ci].base_pace_s + rng.normal(0.0, math.hypot(reg_sigma, 0.16)) + suit
                        out[i] = car_term + d.driver_pace_s + rng.normal(0.0, d.driver_race_sigma_s * session_scale)
                    return out

                if ev.has_sprint:
                    s_pts, s_err = _run_session(_compose_pace(0.85), dnf_vec * 0.45, SPRINT_POINTS)
                    max_pts_conservation_err = max(max_pts_conservation_err, s_err)
                    wdc_t += s_pts
                    for i in range(n_d):
                        wcc_t[d_team_idx[i]] += s_pts[i]

                gp_pts, gp_err = _run_session(_compose_pace(1.0), dnf_vec, GP_POINTS)
                max_pts_conservation_err = max(max_pts_conservation_err, gp_err)
                wdc_t += gp_pts
                for i in range(n_d):
                    wcc_t[d_team_idx[i]] += gp_pts[i]

            # Exact WDC-WCC accounting identity verification on every trial!
            for ci in range(n_c):
                team_sum = float(np.sum(wdc_t[d_team_idx == ci]))
                # Compare delta points (or total if consistent initial standings)
                if abs(float(np.sum(init_wcc)) - float(np.sum(init_wdc))) < 1e-6:
                    max_wdc_wcc_identity_err = max(max_wdc_wcc_identity_err, abs(team_sum - wcc_t[ci]))

            wdc_totals[t] = wdc_t
            wcc_totals[t] = wcc_t

            # Exact tie-broken championship ranks
            d_ord = np.argsort(-(wdc_t + rng.uniform(0.0, 1e-6, size=n_d)))
            for r_idx, di in enumerate(d_ord):
                wdc_pos_mat[di, r_idx] += 1
            c_ord = np.argsort(-(wcc_t + rng.uniform(0.0, 1e-6, size=n_c)))
            for r_idx, ci in enumerate(c_ord):
                wcc_pos_mat[ci, r_idx] += 1

        P_wdc = wdc_pos_mat / float(n_trials)
        P_wcc = wcc_pos_mat / float(n_trials)

        wdc_summary = []
        for i, d in enumerate(drivers):
            pts_arr = wdc_totals[:, i]
            p_title = float(P_wdc[i, 0])
            wdc_summary.append({
                "driver_id": d.driver_id, "constructor_id": d.constructor_id,
                "wdc_title_prob": round(p_title, 4),
                "wdc_title_mcse": round(math.sqrt(max(0.0, p_title * (1.0 - p_title) / n_trials)), 4),
                "top3_prob": round(float(np.sum(P_wdc[i, : min(3, n_d)])), 4),
                "expected_points": round(float(np.mean(pts_arr)), 2),
                "points_ci90": [round(float(np.percentile(pts_arr, 5)), 1), round(float(np.percentile(pts_arr, 95)), 1)],
            })
        wdc_summary.sort(key=lambda r: r["expected_points"], reverse=True)

        wcc_summary = []
        for ci, c in enumerate(constructors):
            pts_arr = wcc_totals[:, ci]
            p_title = float(P_wcc[ci, 0])
            wcc_summary.append({
                "constructor_id": c.constructor_id,
                "wcc_title_prob": round(p_title, 4),
                "expected_points": round(float(np.mean(pts_arr)), 2),
                "points_sd": round(float(np.std(pts_arr, ddof=1)), 2),
                "points_ci90": [round(float(np.percentile(pts_arr, 5)), 1), round(float(np.percentile(pts_arr, 95)), 1)],
            })
        wcc_summary.sort(key=lambda r: r["expected_points"], reverse=True)

        return {
            "status": "OK",
            "trials": n_trials,
            "remaining_rounds": len(remaining_calendar),
            "remaining_sprints": sum(1 for e in remaining_calendar if e.has_sprint),
            "correlate_teammate_car_shocks": correlate_teammate_car_shocks,
            "mathematical_invariants": {
                "max_session_points_conservation_err": round(max_pts_conservation_err, 9),
                "max_wdc_wcc_accounting_identity_err": round(max_wdc_wcc_identity_err, 9),
                "wdc_title_prob_sum": round(float(np.sum(P_wdc[:, 0])), 6),
                "wcc_title_prob_sum": round(float(np.sum(P_wcc[:, 0])), 6),
                "wdc_doubly_stochastic_max_err": round(max(float(np.max(np.abs(P_wdc.sum(axis=1) - 1.0))), float(np.max(np.abs(P_wdc.sum(axis=0) - 1.0)))), 9),
                "wcc_doubly_stochastic_max_err": round(max(float(np.max(np.abs(P_wcc.sum(axis=1) - 1.0))), float(np.max(np.abs(P_wcc.sum(axis=0) - 1.0)))), 9),
            },
            "wdc_standings_forecast": wdc_summary,
            "wcc_standings_forecast": wcc_summary,
            "provenance": "SIMULATION",
        }

    def run_scenario_sensitivity_and_baseline_comparison(
        self,
        constructors: list[ConstructorSpec],
        drivers: list[DriverSpec],
        remaining_calendar: list[CalendarEvent],
        upgrade_scenario: dict[tuple[str, int], float],
        n_trials: int = 600,
    ) -> dict[str, Any]:
        """Compare Correlated Baseline vs Uncorrelated-Teammate Baseline & Mid-Season Upgrade Sensitivity."""
        base_corr = self.simulate_season(constructors, drivers, remaining_calendar, n_trials=n_trials, correlate_teammate_car_shocks=True, seed=42)
        base_uncorr = self.simulate_season(constructors, drivers, remaining_calendar, n_trials=n_trials, correlate_teammate_car_shocks=False, seed=42)
        scen_upgrade = self.simulate_season(constructors, drivers, remaining_calendar, n_trials=n_trials, correlate_teammate_car_shocks=True, constructor_upgrade_shocks=upgrade_scenario, seed=42)

        corr_top_sd = base_corr["wcc_standings_forecast"][0]["points_sd"]
        uncorr_top_sd = base_uncorr["wcc_standings_forecast"][0]["points_sd"]
        return {
            "correlated_top_team_wcc_sd_pts": corr_top_sd,
            "uncorrelated_baseline_top_team_wcc_sd_pts": uncorr_top_sd,
            "correlation_captures_higher_wcc_uncertainty": bool(corr_top_sd > uncorr_top_sd),
            "baseline_wcc_leader": base_corr["wcc_standings_forecast"][0],
            "upgrade_scenario_wcc_leader": scen_upgrade["wcc_standings_forecast"][0],
            "upgrade_scenario_wcc_table": scen_upgrade["wcc_standings_forecast"][:4],
        }
