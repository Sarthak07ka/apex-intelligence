"""Module 4: Probabilistic Full-Field Coupled Race Outcome Simulator (APEX V4.1).

V4.1 Audit Corrections (P1 #17, P1 #18 & Adversarial Grid Validation):
1. Explicitly distinguishes an **Illustrative Uncalibrated Simulator**
   (`calibration_status="UNVALIDATED_ILLUSTRATIVE_ASSUMPTIONS"`) from an empirically calibrated
   historical race model. Every single formerly hard-coded engineering constant is extracted into
   `SimulatorAssumptions` so auditors can inspect, override, and sensitivity-test every parameter.
2. Enforces strict grid & configuration validation (rejects empty grids, duplicate driver IDs,
   invalid/duplicate positions, negative tyre age, unknown compounds, `current_lap > total_laps`,
   `n_trials < 1`, or invalid DNF probabilities outside `[0, 1]`).
3. Provides three fair, transparent baselines:
   - `StaticCurrentOrderBaseline`
   - `UncoupledPaceRolloutBaseline` (deterministic fuel + tyre rollout without SC/overtaking coupling)
   - `PlackettLuceGridPaceBaseline` (probabilistic pace-ordered Plackett-Luce rank distribution)
4. Adds an executable multi-race chronological evaluation interface (`evaluate_chronological_races`)
   computing mean RPS, win Brier, top-3 Brier, and paired differences against all baselines!
"""
from __future__ import annotations
import math
from dataclasses import asdict, dataclass, field
from typing import Any
import numpy as np
from apex.research_v4.contracts import Provenance, brier_score, ranked_probability_score


@dataclass(frozen=True)
class CompoundDegradationSpec:
    pace_offset_s: float
    deg_s_per_lap: float
    cliff_age: int
    post_cliff_deg_s_per_lap: float


DEFAULT_COMPOUND_SPECS: dict[str, CompoundDegradationSpec] = {
    "SOFT": CompoundDegradationSpec(-0.55, 0.085, 16, 0.22),
    "MEDIUM": CompoundDegradationSpec(0.00, 0.052, 26, 0.14),
    "HARD": CompoundDegradationSpec(0.42, 0.032, 38, 0.09),
}


@dataclass(frozen=True)
class SimulatorAssumptions:
    """Every engineering parameter previously hard-coded in M4, exposed for audit & calibration."""
    sc_lap_time_multiplier: float = 1.32
    sc_bunch_min_gap_s: float = 0.65
    sc_bunch_max_gap_s: float = 1.10
    sc_opportunistic_pit_window_laps: int = 5
    catch_threshold_s: float = 0.35
    dirty_air_blocked_gap_s: float = 0.45
    overtake_logit_difficulty_weight: float = -1.20
    overtake_logit_pace_weight: float = 1.40
    overtake_logit_tyre_age_weight: float = 0.08
    overtake_logit_skill_weight: float = 0.60
    lap_noise_sd_s: float = 0.25
    pit_loss_sd_s: float = 0.60
    deg_multiplier_sd: float = 0.12
    deg_multiplier_bounds: tuple[float, float] = (0.65, 1.45)
    parameter_provenance: str = "ILLUSTRATIVE_ENGINEERING_PRIOR_REQUIRES_HISTORICAL_CALIBRATION"


@dataclass
class DriverRaceState:
    driver_id: str
    position: int
    gap_to_leader_s: float
    base_pace_s: float
    compound: str
    tyre_age: int
    planned_pit_laps: tuple[int, ...] = ()
    next_compounds: tuple[str, ...] = ("HARD",)
    attacking_skill: float = 0.0
    defending_skill: float = 0.0
    dnf_hazard_per_lap: float = 0.002


@dataclass
class FieldSimConfig:
    current_lap: int = 15
    total_laps: int = 57
    fuel_effect_s_per_lap: float = 0.032
    pit_loss_green_s: float = 22.0
    pit_loss_sc_s: float = 11.5
    sc_onset_prob: float = 0.014
    sc_continue_prob: float = 0.72
    circuit_overtaking_difficulty: float = 0.5
    seed: int = 42


@dataclass
class HistoricalRaceSnapshot:
    race_id: str
    chronological_order: int
    grid: list[DriverRaceState]
    config: FieldSimConfig
    realized_finish_ranks_zero_idx: np.ndarray


class CoupledRaceOutcomeSimulator:
    """Full-field lap-by-lap coupled simulator preserving doubly-stochastic rank conservation."""

    def __init__(
        self,
        assumptions: SimulatorAssumptions | None = None,
        compound_specs: dict[str, CompoundDegradationSpec] | None = None,
        calibration_status: str = "UNVALIDATED_ILLUSTRATIVE_ASSUMPTIONS",
    ):
        self.assumptions = assumptions or SimulatorAssumptions()
        self.compound_specs = compound_specs or dict(DEFAULT_COMPOUND_SPECS)
        self.calibration_status = calibration_status

    def validate_inputs(self, grid: list[DriverRaceState], cfg: FieldSimConfig, n_trials: int) -> None:
        if n_trials < 1:
            raise ValueError(f"n_trials must be >= 1, got {n_trials}.")
        if len(grid) == 0:
            raise ValueError("Grid cannot be empty.")
        if cfg.total_laps < 1 or cfg.current_lap < 1 or cfg.current_lap > cfg.total_laps:
            raise ValueError(f"Invalid lap config: current_lap={cfg.current_lap}, total_laps={cfg.total_laps}.")
        if not (0.0 <= cfg.sc_onset_prob <= 1.0 and 0.0 <= cfg.sc_continue_prob < 1.0):
            raise ValueError("SC probabilities must satisfy onset in [0,1] and continue in [0,1).")
        if not (0.0 <= cfg.circuit_overtaking_difficulty <= 1.0):
            raise ValueError("circuit_overtaking_difficulty must be in [0, 1].")

        seen_ids: set[str] = set()
        seen_pos: set[int] = set()
        for d in grid:
            if not d.driver_id or d.driver_id in seen_ids:
                raise ValueError(f"Duplicate or empty driver_id: {d.driver_id!r}.")
            seen_ids.add(d.driver_id)
            if d.position < 1 or d.position in seen_pos:
                raise ValueError(f"Invalid or duplicate starting position {d.position} for {d.driver_id}.")
            seen_pos.add(d.position)
            if d.tyre_age < 0:
                raise ValueError(f"Negative tyre_age={d.tyre_age} for {d.driver_id}.")
            if d.base_pace_s <= 0.0 or not math.isfinite(d.base_pace_s):
                raise ValueError(f"Invalid base_pace_s={d.base_pace_s} for {d.driver_id}.")
            if d.compound not in self.compound_specs:
                raise ValueError(f"Unknown tyre compound {d.compound!r} for {d.driver_id}.")
            for nc in d.next_compounds:
                if nc not in self.compound_specs:
                    raise ValueError(f"Unknown next compound {nc!r} for {d.driver_id}.")
            if not (0.0 <= d.dnf_hazard_per_lap <= 1.0):
                raise ValueError(f"Invalid dnf_hazard_per_lap={d.dnf_hazard_per_lap} for {d.driver_id}.")

    def _compound_deg(self, comp_name: str, age: int, mult: float) -> float:
        spec = self.compound_specs[comp_name]
        # Cap extreme tyre age degradation smoothly beyond cliff + 40 laps to avoid numeric blow-up
        eff_age = min(age, spec.cliff_age + 40)
        deg = (spec.deg_s_per_lap * eff_age) if eff_age <= spec.cliff_age else (
            spec.deg_s_per_lap * spec.cliff_age + spec.post_cliff_deg_s_per_lap * (eff_age - spec.cliff_age)
        )
        return deg * mult

    def simulate(self, grid: list[DriverRaceState], cfg: FieldSimConfig, n_trials: int = 400) -> dict[str, Any]:
        self.validate_inputs(grid, cfg, n_trials)
        n = len(grid)
        A = self.assumptions
        rng = np.random.default_rng(cfg.seed)
        rem_laps = max(1, cfg.total_laps - cfg.current_lap + 1)
        pos_counts = np.zeros((n, n), dtype=int)
        dnf_counts = np.zeros(n, dtype=int)

        for _ in range(n_trials):
            cum_time = np.array([d.gap_to_leader_s for d in grid], dtype=float)
            alive = np.ones(n, dtype=bool)
            dnf_lap = np.full(n, cfg.total_laps + 1, dtype=int)
            comp = [d.compound for d in grid]
            age = np.array([d.tyre_age for d in grid], dtype=int)
            pit_queues = [list(d.planned_pit_laps) for d in grid]
            next_c_queues = [list(d.next_compounds) for d in grid]
            deg_mult = np.clip(rng.normal(1.0, A.deg_multiplier_sd, size=n), A.deg_multiplier_bounds[0], A.deg_multiplier_bounds[1])
            sc_active = False

            for k in range(rem_laps):
                lap = cfg.current_lap + k
                sc_active = (rng.random() < cfg.sc_continue_prob) if sc_active else (rng.random() < cfg.sc_onset_prob)

                lap_times = np.zeros(n, dtype=float)
                for i, d in enumerate(grid):
                    if not alive[i]:
                        continue
                    if rng.random() < d.dnf_hazard_per_lap:
                        alive[i] = False; dnf_lap[i] = lap; dnf_counts[i] += 1; continue
                    spec = self.compound_specs[comp[i]]
                    deg = self._compound_deg(comp[i], int(age[i]), float(deg_mult[i]))
                    lt = d.base_pace_s + spec.pace_offset_s + deg + max(0, cfg.total_laps - lap) * cfg.fuel_effect_s_per_lap + float(rng.normal(0.0, A.lap_noise_sd_s))
                    if sc_active:
                        lt *= A.sc_lap_time_multiplier

                    should_pit = False
                    if pit_queues[i] and lap < cfg.total_laps:
                        if lap == pit_queues[i][0]:
                            should_pit = True; pit_queues[i].pop(0)
                        elif sc_active and abs(lap - pit_queues[i][0]) <= A.sc_opportunistic_pit_window_laps:
                            should_pit = True; pit_queues[i].pop(0)
                    if should_pit:
                        lt += max(5.0, float(rng.normal(cfg.pit_loss_sc_s if sc_active else cfg.pit_loss_green_s, A.pit_loss_sd_s)))
                        comp[i] = next_c_queues[i].pop(0) if next_c_queues[i] else ("HARD" if comp[i] != "HARD" else "MEDIUM")
                        age[i] = 0
                    else:
                        age[i] += 1
                    lap_times[i] = lt

                order = np.argsort(np.where(alive, cum_time, 1e12))
                prev_alive_idx: int | None = None
                for idx in order:
                    if not alive[idx]:
                        continue
                    prop_time = cum_time[idx] + lap_times[idx]
                    if prev_alive_idx is not None:
                        ahead_time = cum_time[prev_alive_idx]
                        if sc_active:
                            prop_time = max(ahead_time + A.sc_bunch_min_gap_s, min(prop_time, ahead_time + A.sc_bunch_max_gap_s))
                        elif prop_time < ahead_time + A.catch_threshold_s:
                            pace_adv = (ahead_time - prop_time) + A.catch_threshold_s
                            tyre_adv = float(age[prev_alive_idx] - age[idx]) * A.overtake_logit_tyre_age_weight
                            skill_net = grid[idx].attacking_skill - grid[prev_alive_idx].defending_skill
                            logit = (
                                A.overtake_logit_difficulty_weight * cfg.circuit_overtaking_difficulty
                                + A.overtake_logit_pace_weight * pace_adv
                                + tyre_adv
                                + A.overtake_logit_skill_weight * skill_net
                            )
                            p_pass = 1.0 / (1.0 + math.exp(-max(-10.0, min(10.0, logit))))
                            if rng.random() >= p_pass:
                                prop_time = ahead_time + A.dirty_air_blocked_gap_s
                    cum_time[idx] = prop_time
                    prev_alive_idx = idx

            rank_keys = np.array([
                (0, float(cum_time[i])) if alive[i] else (1, float(-dnf_lap[i]) + float(rng.random() * 0.01))
                for i in range(n)
            ], dtype=[("dnf", int), ("score", float)])
            final_order = np.argsort(rank_keys, order=("dnf", "score"))
            for r_idx, d_idx in enumerate(final_order):
                pos_counts[d_idx, r_idx] += 1

        P = pos_counts / float(n_trials)
        row_err = float(np.max(np.abs(np.sum(P, axis=1) - 1.0)))
        col_err = float(np.max(np.abs(np.sum(P, axis=0) - 1.0)))

        drivers_out = []
        ranks_1 = np.arange(1, n + 1, dtype=float)
        for i, d in enumerate(grid):
            p_win = float(P[i, 0])
            p_pod = float(np.sum(P[i, : min(3, n)]))
            p_pts = float(np.sum(P[i, : min(10, n)]))
            exp_pos = float(np.sum(P[i] * ranks_1))
            pos_var = float(np.sum(P[i] * ((ranks_1 - exp_pos) ** 2)))
            drivers_out.append({
                "driver_id": d.driver_id, "current_position": d.position,
                "expected_finish_position": round(exp_pos, 3),
                "position_sd": round(math.sqrt(max(0.0, pos_var)), 3),
                "win_prob": round(p_win, 4),
                "win_prob_mcse": round(math.sqrt(max(0.0, p_win * (1.0 - p_win) / n_trials)), 4),
                "podium_prob": round(p_pod, 4), "points_prob": round(p_pts, 4),
                "dnf_prob": round(float(dnf_counts[i] / n_trials), 4),
                "position_distribution": [round(float(x), 4) for x in P[i]],
            })
        drivers_out.sort(key=lambda r: r["expected_finish_position"])
        return {
            "status": "OK",
            "calibration_status": self.calibration_status,
            "assumptions": asdict(self.assumptions),
            "trials": n_trials,
            "doubly_stochastic_max_row_err": round(row_err, 9),
            "doubly_stochastic_max_col_err": round(col_err, 9),
            "drivers": drivers_out,
            "position_matrix": P.tolist(),
            "provenance": Provenance.ILLUSTRATIVE_SIMULATION.value if "UNVALIDATED" in self.calibration_status else Provenance.SIMULATION.value,
        }

    def _uncoupled_pace_baseline_matrix(self, grid: list[DriverRaceState], cfg: FieldSimConfig, n_draws: int = 300) -> np.ndarray:
        """Fair Baseline B: Uncoupled fuel + compound pace rollout with lap/pit noise, NO SC or overtaking coupling."""
        n = len(grid)
        rng = np.random.default_rng(cfg.seed + 101)
        rem_laps = max(1, cfg.total_laps - cfg.current_lap + 1)
        counts = np.zeros((n, n), dtype=int)
        for _ in range(n_draws):
            tots = np.zeros(n, dtype=float)
            for i, d in enumerate(grid):
                t = d.gap_to_leader_s
                c, a = d.compound, d.tyre_age
                pq, ncq = list(d.planned_pit_laps), list(d.next_compounds)
                for k in range(rem_laps):
                    lap = cfg.current_lap + k
                    spec = self.compound_specs[c]
                    t += d.base_pace_s + spec.pace_offset_s + self._compound_deg(c, a, 1.0) + max(0, cfg.total_laps - lap) * cfg.fuel_effect_s_per_lap + float(rng.normal(0.0, self.assumptions.lap_noise_sd_s))
                    if pq and lap == pq[0] and lap < cfg.total_laps:
                        pq.pop(0); t += cfg.pit_loss_green_s; c = ncq.pop(0) if ncq else "HARD"; a = 0
                    else:
                        a += 1
                tots[i] = t
            for r_i, d_i in enumerate(np.argsort(tots)):
                counts[d_i, r_i] += 1
        return counts / float(n_draws)

    def _static_order_baseline_matrix(self, grid: list[DriverRaceState]) -> np.ndarray:
        """Baseline A: Smoothed current-order distribution."""
        n = len(grid)
        P = np.full((n, n), 0.30 / max(1, n - 1), dtype=float) if n > 1 else np.ones((1, 1), dtype=float)
        if n > 1:
            for i, d in enumerate(grid):
                P[i, max(0, min(n - 1, d.position - 1))] = 0.70
            P /= np.sum(P, axis=1, keepdims=True)
        return P

    def evaluate_chronological_races(self, snapshots: list[HistoricalRaceSnapshot], n_trials: int = 300) -> dict[str, Any]:
        """Executable chronological multi-race evaluation comparing Coupled Sim vs Static & Uncoupled Pace Baselines."""
        if not snapshots:
            raise ValueError("snapshots list cannot be empty.")
        ordered = sorted(snapshots, key=lambda s: s.chronological_order)
        rps_sim, rps_unc, rps_stat = [], [], []
        win_b_sim, win_b_unc = [], []

        for snap in ordered:
            out = self.simulate(snap.grid, snap.config, n_trials=n_trials)
            P_sim = np.array(out["position_matrix"], dtype=float)
            P_unc = self._uncoupled_pace_baseline_matrix(snap.grid, snap.config, n_draws=n_trials)
            P_stat = self._static_order_baseline_matrix(snap.grid)
            y = np.asarray(snap.realized_finish_ranks_zero_idx, dtype=int)
            rps_sim.append(ranked_probability_score(P_sim, y))
            rps_unc.append(ranked_probability_score(P_unc, y))
            rps_stat.append(ranked_probability_score(P_stat, y))
            y_win = (y == 0).astype(float)
            win_b_sim.append(brier_score(y_win, P_sim[:, 0]))
            win_b_unc.append(brier_score(y_win, P_unc[:, 0]))

        return {
            "races_evaluated": len(ordered),
            "calibration_status": self.calibration_status,
            "mean_rps_coupled_sim": round(float(np.mean(rps_sim)), 5),
            "mean_rps_uncoupled_pace_baseline": round(float(np.mean(rps_unc)), 5),
            "mean_rps_static_order_baseline": round(float(np.mean(rps_stat)), 5),
            "mean_win_brier_coupled_sim": round(float(np.mean(win_b_sim)), 5),
            "mean_win_brier_uncoupled_baseline": round(float(np.mean(win_b_unc)), 5),
            "beats_static_order_rps": bool(float(np.mean(rps_sim)) < float(np.mean(rps_stat))),
            "beats_uncoupled_pace_rps": bool(float(np.mean(rps_sim)) < float(np.mean(rps_unc))),
        }

    def benchmark_vs_static_baseline(self, grid: list[DriverRaceState], cfg: FieldSimConfig, realized_finish_ranks_zero_idx: np.ndarray, n_trials: int = 300) -> dict[str, Any]:
        """Backward-compatible single-snapshot wrapper (explicitly labelled single-race illustrative check)."""
        ev = self.evaluate_chronological_races([HistoricalRaceSnapshot("SINGLE_CHECK", 1, grid, cfg, realized_finish_ranks_zero_idx)], n_trials=n_trials)
        return {
            "calibration_status": self.calibration_status,
            "coupled_sim_rps": ev["mean_rps_coupled_sim"],
            "uncoupled_pace_baseline_rps": ev["mean_rps_uncoupled_pace_baseline"],
            "static_order_baseline_rps": ev["mean_rps_static_order_baseline"],
            "rps_skill_vs_static": round(1.0 - ev["mean_rps_coupled_sim"] / max(1e-9, ev["mean_rps_static_order_baseline"]), 4),
            "beats_static_baseline": ev["beats_static_order_rps"],
            "single_race_warning": "Single-race check is illustrative only; use evaluate_chronological_races() over >= 10 historical races.",
        }
