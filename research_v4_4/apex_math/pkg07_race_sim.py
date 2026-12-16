"""
PKG-07: Coupled Multi-Car Probabilistic Race Simulator.

V4.4 Final Guards:
- Validates finiteness of all numeric parameters: comp_off, comp_deg, comp_deg_std,
  pit_green, pit_sc, dirty_air, sc_prob, pass_prob, base_pace_s, dnf_prob.
- Enforces physical non-negativity of comp_deg, pit_green, pit_sc, dirty_air.
- Enforces strictly positive baseline lap duration (c.base_pace_s + comp_off[cmp] > min_lap_s)
  for every compound used by every participant (rejecting physically impossible
  negative lap durations up front).
- Guards simulated lap durations against extreme heavy-tailed draws (flooring at
  min_lap_s > 0.0 so no simulated lap can ever be zero or negative).
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np
from .pkg05_strategy import RegulatoryAssumptions, is_strategy_fia_valid

POINTS = (25.0, 18.0, 15.0, 12.0, 10.0, 8.0, 6.0, 4.0, 2.0, 1.0)
MIN_PHYSICAL_LAP_S = 1.0


def _is_int(v: object) -> bool:
    return isinstance(v, (int, np.integer)) and not isinstance(v, bool)


@dataclass(frozen=True)
class RaceClassificationRules:
    classification_min_lap_fraction: float = 0.90
    require_active_finisher_for_result: bool = True


@dataclass(frozen=True)
class CarCfg:
    driver_id: str
    grid_pos: int
    base_pace_s: float
    start_compound: str
    pit_plan: Tuple[Tuple[int, str], ...]
    dnf_prob: float = 0.0015


@dataclass(frozen=True)
class RaceDist:
    driver_id: str
    win_prob: float
    podium_prob: float
    top10_prob: float
    dnf_prob: float
    no_result_race_prob: float
    exp_points: float


def simulate_race(
    cars: Sequence[CarCfg],
    comp_off: Dict[str, float],
    comp_deg: Dict[str, float],
    sched_laps: int,
    comp_deg_std: Optional[Dict[str, float]] = None,
    sc_prob: float = 0.018,
    pit_green: float = 21.0,
    pit_sc: float = 11.0,
    pass_prob: float = 0.35,
    dirty_air: float = 0.40,
    n_sims: int = 100,
    rules: Optional[RaceClassificationRules] = None,
    reg_rules: Optional[RegulatoryAssumptions] = None,
    validate_strategies: bool = True,
    seed: int = 2026,
) -> List[RaceDist]:
    if not cars:
        raise ValueError("cars must be non-empty.")
    if not _is_int(sched_laps) or sched_laps < 1 or not _is_int(n_sims) or n_sims < 1:
        raise ValueError("sched_laps and n_sims must be positive integers.")

    # Finiteness and range guards on scalar simulation parameters
    for name, val in (
        ("sc_prob", sc_prob), ("pass_prob", pass_prob),
        ("pit_green", pit_green), ("pit_sc", pit_sc), ("dirty_air", dirty_air),
    ):
        if not isinstance(val, (int, float, np.number)) or isinstance(val, bool) or not np.isfinite(val):
            raise ValueError(f"{name} must be finite.")
    if not (0.0 <= sc_prob <= 1.0 and 0.0 <= pass_prob <= 1.0):
        raise ValueError("sc_prob and pass_prob must be in [0, 1].")
    if pit_green < 0.0 or pit_sc < 0.0 or dirty_air < 0.0:
        raise ValueError("pit_green, pit_sc, and dirty_air must be non-negative.")

    # Finiteness and physical guards on compound dictionaries
    for k, off in comp_off.items():
        if not isinstance(off, (int, float, np.number)) or isinstance(off, bool) or not np.isfinite(off):
            raise ValueError(f"Non-finite compound pace offset for '{k}': {off}")
    for k, deg in comp_deg.items():
        if not isinstance(deg, (int, float, np.number)) or isinstance(deg, bool) or not np.isfinite(deg) or deg < 0.0:
            raise ValueError(f"Invalid compound degradation slope for '{k}': {deg}")
    if comp_deg_std is not None:
        for k, sd in comp_deg_std.items():
            if not isinstance(sd, (int, float, np.number)) or isinstance(sd, bool) or not np.isfinite(sd) or sd < 0.0:
                raise ValueError(f"Invalid comp_deg_std for '{k}': {sd}")

    if len({c.driver_id for c in cars}) != len(cars):
        raise ValueError("Duplicate driver_id detected.")
    if len({c.grid_pos for c in cars}) != len(cars) or any(not _is_int(c.grid_pos) or c.grid_pos < 1 for c in cars):
        raise ValueError("grid_pos must be unique positive integers.")

    eff_reg = reg_rules or RegulatoryAssumptions()
    for c in cars:
        if not np.isfinite(c.base_pace_s) or c.base_pace_s <= 0.0 or not np.isfinite(c.dnf_prob) or not (0.0 <= c.dnf_prob <= 1.0):
            raise ValueError(f"Invalid pace or dnf_prob for {c.driver_id}.")
        if c.start_compound not in comp_off or c.start_compound not in comp_deg:
            raise ValueError(f"Unknown start_compound '{c.start_compound}' for {c.driver_id}.")
        if c.base_pace_s + comp_off[c.start_compound] < MIN_PHYSICAL_LAP_S:
            raise ValueError(
                f"Physically impossible baseline lap duration ({c.base_pace_s + comp_off[c.start_compound]:.2f}s) "
                f"for {c.driver_id} on {c.start_compound}."
            )
        seen_laps = set()
        for lap, cmp_name in c.pit_plan:
            if not _is_int(lap) or lap < 1 or lap >= sched_laps or lap in seen_laps:
                raise ValueError(
                    f"Invalid pit stop lap {lap} for {c.driver_id} in a {sched_laps}-lap race."
                )
            if cmp_name not in comp_off or cmp_name not in comp_deg:
                raise ValueError(f"Unknown pit compound '{cmp_name}' for {c.driver_id}.")
            if c.base_pace_s + comp_off[cmp_name] < MIN_PHYSICAL_LAP_S:
                raise ValueError(
                    f"Physically impossible baseline lap duration ({c.base_pace_s + comp_off[cmp_name]:.2f}s) "
                    f"for {c.driver_id} on {cmp_name}."
                )
            seen_laps.add(int(lap))
        if validate_strategies and not is_strategy_fia_valid(c.start_compound, c.pit_plan, sched_laps, rules=eff_reg):
            raise ValueError(
                f"Strategy for {c.driver_id} ({c.start_compound}, {c.pit_plan}) violates regulatory assumptions."
            )

    eff_rules = rules or RaceClassificationRules()
    rng = np.random.default_rng(seed)
    sc = sorted(cars, key=lambda c: c.grid_pos)
    n = len(sc)
    pmaps = [{int(lap): cmp for lap, cmp in c.pit_plan} for c in sc]

    wins = np.zeros((n_sims, n), dtype=bool)
    podiums = np.zeros((n_sims, n), dtype=bool)
    top10s = np.zeros((n_sims, n), dtype=bool)
    dnfs = np.zeros((n_sims, n), dtype=bool)
    no_res = np.zeros(n_sims, dtype=bool)
    pts = np.zeros((n_sims, n), dtype=np.float64)

    for s in range(n_sims):
        ct = np.array([0.35 * i for i in range(n)], dtype=np.float64)
        act = np.ones(n, dtype=bool)
        cmp = [c.start_compound for c in sc]
        age = np.zeros(n, dtype=np.int32)
        laps_c = np.zeros(n, dtype=np.int32)

        if comp_deg_std is not None:
            race_deg = {
                k: max(0.0, comp_deg[k] + comp_deg_std.get(k, 0.0) * float(rng.normal(0.0, 1.0)))
                for k in comp_deg
            }
        else:
            race_deg = {k: max(0.0, comp_deg[k] * max(0.3, 1.0 + float(rng.normal(0.0, 0.15)))) for k in comp_deg}

        for ell in range(1, sched_laps + 1):
            is_sc = rng.random() < sc_prob
            ct_start = ct.copy()
            order = [i for i in np.argsort(ct_start) if act[i]]
            if not order:
                break
            prev_end_t = -1e9
            prev_start_t = -1e9

            for rk, i in enumerate(order):
                if rng.random() < sc[i].dnf_prob:
                    act[i] = False
                    dnfs[s, i] = True
                    continue
                age[i] += 1
                laps_c[i] += 1
                raw_lt = sc[i].base_pace_s + comp_off[cmp[i]] + race_deg[cmp[i]] * age[i] + float(rng.standard_t(4.0) * 0.18)
                lt = max(MIN_PHYSICAL_LAP_S, raw_lt)
                if rk > 0 and not is_sc:
                    g_start = ct_start[i] - prev_start_t
                    if 0.0 < g_start < 1.5:
                        lt += dirty_air * np.exp(-g_start / 1.2)
                nt = ct_start[i] + lt
                if rk > 0 and not is_sc and nt < prev_end_t:
                    if rng.random() > float(np.clip(pass_prob + 0.35 * (prev_end_t - nt), 0.05, 0.95)):
                        nt = prev_end_t + 0.25
                if ell in pmaps[i]:
                    nt += pit_sc if is_sc else pit_green
                    cmp[i] = pmaps[i][ell]
                    age[i] = 0
                ct[i] = nt
                prev_end_t = nt
                prev_start_t = ct_start[i]

            if is_sc:
                ao = [i for i in np.argsort(ct) if act[i]]
                if ao:
                    lt0 = ct[ao[0]]
                    for k, i in enumerate(ao):
                        ct[i] = lt0 + 0.6 * k

        active_finishers = [i for i in range(n) if act[i] and laps_c[i] == sched_laps]
        if eff_rules.require_active_finisher_for_result and not active_finishers:
            no_res[s] = True
            continue

        winner_laps = sched_laps if active_finishers else int(np.max(laps_c))
        if winner_laps <= 0:
            no_res[s] = True
            continue

        min_class_laps = int(np.floor(eff_rules.classification_min_lap_fraction * winner_laps))
        classified = [i for i in range(n) if laps_c[i] >= min_class_laps and laps_c[i] > 0]
        classified.sort(key=lambda i: (-int(laps_c[i]), float(ct[i])))

        for p_idx, i in enumerate(classified):
            pos = p_idx + 1
            if pos == 1:
                wins[s, i] = True
            if pos <= 3:
                podiums[s, i] = True
            if pos <= 10:
                top10s[s, i] = True
            if pos <= 10:
                pts[s, i] = POINTS[pos - 1]

    no_res_prob = float(np.mean(no_res))
    return [
        RaceDist(
            sc[i].driver_id,
            float(np.mean(wins[:, i])),
            float(np.mean(podiums[:, i])),
            float(np.mean(top10s[:, i])),
            float(np.mean(dnfs[:, i])),
            no_res_prob,
            float(np.mean(pts[:, i])),
        )
        for i in range(n)
    ]
