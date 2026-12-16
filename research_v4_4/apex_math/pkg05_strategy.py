"""
PKG-05: Risk-Sensitive (Mean-CVaR) Probabilistic Race Strategy Optimiser.

Fixes Second Audit Defects:
- Strictly rejects non-integer pit laps (e.g., 2.5), booleans, invalid compounds,
  out-of-range laps, and duplicate pit laps.
- Replaces hardcoded universal FIA legality with explicit event-specific
  RegulatoryAssumptions (e.g., dry compound requirement, wet exemption, sprint exemption).
"""
from __future__ import annotations
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np
from .risk_and_uncertainty import compute_var_cvar_upper

VALID_COMPOUNDS = {"SOFT", "MEDIUM", "HARD", "INTERMEDIATE", "WET"}
DRY_COMPOUNDS = {"SOFT", "MEDIUM", "HARD"}


def _is_int(v: object) -> bool:
    return isinstance(v, (int, np.integer)) and not isinstance(v, bool)


@dataclass(frozen=True)
class RegulatoryAssumptions:
    """Explicit event-specific tyre regulation assumptions."""
    require_two_dry_compounds: bool = True
    is_wet_declared: bool = False
    is_sprint_session: bool = False


@dataclass(frozen=True)
class CompoundProf:
    name: str
    base_offset_s: float
    deg_mean: float
    deg_std: float
    cliff_age: int
    cliff_coeff: float


@dataclass(frozen=True)
class StratCand:
    strategy_id: str
    start_compound: str
    pit_stops: Tuple[Tuple[int, str], ...]


@dataclass(frozen=True)
class StratEval:
    strategy_id: str
    pit_stops: Tuple[Tuple[int, str], ...]
    expected_time_s: float
    var90_s: float
    cvar90_s: float
    objective_s: float
    fia_valid: bool


def is_strategy_fia_valid(
    start_compound: str,
    pit_stops: Sequence[Tuple[int, str]],
    sched_laps: int,
    is_wet: bool = False,
    rules: Optional[RegulatoryAssumptions] = None,
) -> bool:
    if not _is_int(sched_laps) or sched_laps < 1:
        return False
    if start_compound not in VALID_COMPOUNDS:
        return False

    eff_rules = rules or RegulatoryAssumptions(is_wet_declared=is_wet)
    laps_seen = set()
    executed_compounds = {start_compound}
    for lap, comp in pit_stops:
        # Strict integer check (rejects 2.5, True/False, etc.)
        if not _is_int(lap) or lap < 1 or lap >= sched_laps or lap in laps_seen:
            return False
        if comp not in VALID_COMPOUNDS:
            return False
        laps_seen.add(int(lap))
        executed_compounds.add(comp)

    if eff_rules.is_wet_declared or eff_rules.is_sprint_session or not eff_rules.require_two_dry_compounds:
        return True
    dry_used = executed_compounds & DRY_COMPOUNDS
    return len(dry_used) >= 2


def evaluate_strategies(
    cands: Sequence[StratCand],
    profs: Dict[str, CompoundProf],
    sched_laps: int,
    base_lap_s: float = 90.0,
    pit_green: float = 21.5,
    pit_sc: float = 11.5,
    sc_prob: float = 0.015,
    rejoin_prob: float = 0.35,
    laps_stuck: float = 2.5,
    dirty_air_s: float = 0.45,
    lam: float = 0.30,
    n_mc: int = 250,
    is_wet: bool = False,
    rules: Optional[RegulatoryAssumptions] = None,
    seed: int = 42,
) -> List[StratEval]:
    if not _is_int(sched_laps) or sched_laps < 1:
        raise ValueError("sched_laps must be a positive integer.")
    if not _is_int(n_mc) or n_mc < 1:
        raise ValueError("n_mc must be a positive integer.")
    if not (0.0 <= lam <= 1.0 and 0.0 <= sc_prob <= 1.0 and 0.0 <= rejoin_prob <= 1.0):
        raise ValueError("lam, sc_prob, and rejoin_prob must be in [0, 1].")
    if base_lap_s <= 0.0 or pit_green < 0.0 or pit_sc < 0.0:
        raise ValueError("base_lap_s must be positive; pit losses non-negative.")

    rng = np.random.default_rng(seed)
    sc_m = rng.random((n_mc, sched_laps)) < sc_prob
    deg_z = {c: rng.normal(0.0, 1.0, size=n_mc) for c in profs}
    noise = rng.normal(0.0, 0.25, size=(n_mc, sched_laps))
    rej = rng.random((n_mc, 5)) < rejoin_prob
    out = []
    for c in cands:
        valid = is_strategy_fia_valid(c.start_compound, c.pit_stops, sched_laps, is_wet=is_wet, rules=rules)
        pmap = {int(lap): cmp for lap, cmp in c.pit_stops if _is_int(lap) and 1 <= lap < sched_laps and cmp in profs}
        tot = np.zeros(n_mc)
        cur, age, s_i = c.start_compound, 0, 0
        if cur not in profs:
            raise ValueError(f"Unknown compound '{cur}' not in profiles.")
        for ell in range(1, sched_laps + 1):
            age += 1
            pr = profs[cur]
            slp = np.maximum(0.0, pr.deg_mean + pr.deg_std * deg_z[cur])
            tot += base_lap_s + pr.base_offset_s + slp * age + pr.cliff_coeff * (max(0, age - pr.cliff_age) ** 2) + noise[:, ell - 1]
            if ell in pmap:
                tot += np.where(sc_m[:, ell - 1], pit_sc, pit_green)
                tot += np.where(rej[:, min(s_i, 4)], laps_stuck * dirty_air_s, 0.0)
                cur, age, s_i = pmap[ell], 0, s_i + 1
        mean_t = float(np.mean(tot))
        v90, cv90 = compute_var_cvar_upper(tot, 0.90)
        obj = (1.0 - lam) * mean_t + lam * cv90 + (0.0 if valid else 1e6)
        out.append(StratEval(c.strategy_id, c.pit_stops, mean_t, v90, cv90, float(obj), valid))
    return sorted(out, key=lambda e: e.objective_s)
