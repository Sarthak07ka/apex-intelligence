from __future__ import annotations
import math, unittest
import numpy as np
import pandas as pd
from apex.research_v4.driver_behaviour import HierarchicalDriverBehaviourModel


def _synth_driver_behaviour_df(n: int = 900, seed: int = 303) -> tuple[pd.DataFrame, dict[str, float], dict[str, float]]:
    rng = np.random.default_rng(seed)
    drivers = [f"DRV_{i:02d}" for i in range(1, 11)]
    team_map = {drivers[i]: f"TEAM_{i // 2}" for i in range(10)}
    car_pace = {f"TEAM_{k}": -0.6 + 0.3 * k for k in range(5)}
    circuits = {"SPA": 0.7, "BAH": 0.4, "MON": -1.4}
    true_att = {d: float(rng.normal(0.0, 0.85)) for d in drivers}
    true_def = {d: float(rng.normal(0.0, 0.85)) for d in drivers}
    true_att["DRV_01"] = 1.6; true_def["DRV_04"] = 1.6

    rows = []
    for _ in range(n):
        att, dfd = rng.choice(drivers, size=2, replace=False)
        ac, dc = team_map[att], team_map[dfd]
        circ = str(rng.choice(list(circuits.keys())))
        gap = float(rng.uniform(0.25, 1.3))
        td = float(rng.integers(-5, 10))
        rel_car = car_pace[ac] - car_pace[dc]
        aid = int(gap <= 1.0)
        logit = -0.2 - 1.3 * gap + 0.12 * td - 1.1 * rel_car + 0.6 * aid + circuits[circ] + true_att[att] - true_def[dfd]
        y = int(rng.random() < (1.0 / (1.0 + math.exp(-logit))))
        rows.append({
            "attacker_id": att, "defender_id": dfd, "attacker_constructor": ac, "defender_constructor": dc,
            "circuit_id": circ, "gap_s": gap, "tyre_age_delta": td, "relative_car_pace_s": rel_car,
            "overtaking_aid_eligible": aid, "outcome_converted": y,
        })
    return pd.DataFrame(rows), true_att, true_def


class TestV4DriverBehaviour(unittest.TestCase):
    def test_01_empirical_bayes_hierarchical_behaviour_recovers_skills_and_beats_baselines(self):
        df, _, _ = _synth_driver_behaviour_df(900)
        mdl = HierarchicalDriverBehaviourModel(fit_empirical_bayes=True)
        meta = mdl.fit(df.iloc[:650])
        self.assertEqual(meta["estimation_method"], "LAPLACE_EMPIRICAL_BAYES_HIERARCHICAL_LOGIT")
        bench = mdl.benchmark_vs_baselines(df.iloc[650:])
        self.assertTrue(bench["beats_context_only"])
        self.assertTrue(bench["beats_unpooled"])
        profs = mdl.get_driver_profiles()
        self.assertGreater(profs["DRV_01"]["attacking_log_odds"], 0.6)
        self.assertGreater(profs["DRV_04"]["defending_log_odds"], 0.6)
