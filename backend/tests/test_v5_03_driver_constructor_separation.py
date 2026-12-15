from __future__ import annotations
import unittest
import numpy as np
import pandas as pd
from apex.science_v5.contracts import IdentifiabilityStatus
from apex.science_v5.driver_constructor_separation import DriverConstructorSeparationModel


def _build_bipartite_panel(include_transfers: bool = True, seed: int = 44) -> tuple[pd.DataFrame, dict[str, float], dict[str, float]]:
    rng = np.random.default_rng(seed)
    true_drv = {"D1": -0.35, "D2": 0.15, "D3": -0.20, "D4": 0.25, "D5": -0.10, "D6": 0.30}
    true_car = {"T1@2025": -0.60, "T2@2025": 0.05, "T3@2025": 0.65, "T1@2026": -0.30, "T2@2026": -0.45, "T3@2026": 0.55}
    lineups_2025 = {"T1": ("D1", "D2"), "T2": ("D3", "D4"), "T3": ("D5", "D6")}
    # Transfers in 2026 connect ALL 3 teams into a single connected bipartite component!
    lineups_2026 = {"T1": ("D1", "D3"), "T2": ("D2", "D5"), "T3": ("D4", "D6")} if include_transfers else lineups_2025

    rows = []
    circuits = ["BAH", "MON", "SPA", "MONZA"]
    for season, lmap in ((2025, lineups_2025), (2026, lineups_2026)):
        for r_i in range(1, 13):
            circ = circuits[r_i % len(circuits)]
            for team, drvs in lmap.items():
                for d in drvs:
                    age = int(rng.integers(2, 24))
                    soft = int(rng.choice([1, 2, 3]))
                    wet = int(r_i % 6 == 0)
                    traf = float(rng.uniform(0.0, 0.35))
                    suit = -0.12 if (team == "T1" and circ == "SPA") else (0.12 if (team == "T3" and circ == "MON") else 0.0)
                    y = true_drv[d] + true_car[f"{team}@{season}"] + suit + 0.02 * age - 0.12 * soft + 0.15 * wet + traf + float(rng.normal(0.0, 0.14))
                    rows.append({
                        "race_id": f"{season}_R{r_i:02d}", "season": season, "circuit_id": circ,
                        "constructor_id": team, "driver_id": d, "tyre_age": age, "compound_softness": soft,
                        "wet_flag": wet, "strategy_traffic_penalty_s": traf, "pace_residual_s": y,
                    })
    return pd.DataFrame(rows), true_drv, true_car


class TestV5ProgrammeCDriverConstructorSeparation(unittest.TestCase):
    def test_01_bipartite_graph_detects_connected_vs_disconnected_identifiability(self):
        mdl = DriverConstructorSeparationModel()
        df_conn, _, _ = _build_bipartite_panel(include_transfers=True)
        df_disc, _, _ = _build_bipartite_panel(include_transfers=False)

        aud_c = mdl.audit_bipartite_identifiability(df_conn)
        aud_d = mdl.audit_bipartite_identifiability(df_disc)
        self.assertEqual(aud_c["connected_components"], 1)
        self.assertTrue(aud_c["fully_connected_for_relative_fe"])
        self.assertGreaterEqual(len(aud_c["bridge_transfer_drivers"]), 4)
        self.assertEqual(aud_d["connected_components"], 3)
        self.assertFalse(aud_d["fully_connected_for_relative_fe"])
        self.assertEqual(aud_d["identifiability_status"], IdentifiabilityStatus.SET_IDENTIFIED_BOUNDS.value)

    def test_02_connected_separation_recovers_driver_order_beats_baselines_and_runs_sensitivity(self):
        df, true_drv, _ = _build_bipartite_panel(include_transfers=True)
        train = df[df["race_id"].str.endswith(("01", "02", "03", "04", "05", "06", "07", "08", "09"))]
        test = df[~df.index.isin(train.index)]

        mdl = DriverConstructorSeparationModel()
        fit_meta = mdl.fit(train)
        est = mdl.get_estimates()
        # D1 (-0.35) MUST be estimated faster than D2 (+0.15) and D6 (+0.30)!
        self.assertLess(est["driver_effects"]["D1"]["pace_effect_s"], est["driver_effects"]["D2"]["pace_effect_s"] - 0.25)
        self.assertLess(est["driver_effects"]["D3"]["pace_effect_s"], est["driver_effects"]["D4"]["pace_effect_s"] - 0.20)
        # Teammate contrast for T1 2025 (D1 vs D2) recovers true gap (-0.50s) accurately
        t1_25 = next(c for c in fit_meta["teammate_contrasts"] if c["constructor_id"] == "T1" and c["season"] == 2025)
        self.assertAlmostEqual(t1_25["delta_a_minus_b_s"], -0.50, delta=0.15)

        bench = mdl.benchmark_vs_baselines(test)
        self.assertTrue(bench["beats_raw_driver_baseline"])
        self.assertTrue(bench["beats_car_only_baseline"])

        sens = mdl.run_prior_sensitivity_analysis(train)
        self.assertEqual(len(sens["by_ratio"]), 4)
