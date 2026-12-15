import unittest

import numpy as np

from research.strategy import evaluate_pit_windows
from research.strategy_scenarios import _ar1_pair, evaluate_scenarios


class StrategyScenarioTests(unittest.TestCase):
    def test_zero_uncertainty_matches_legacy_model(self):
        args = (4, 2, [0, 2], 1, 0, 0, 5)
        expected = evaluate_pit_windows(*args)["options"]
        comparison = evaluate_scenarios(*args)["options"][1:]
        self.assertEqual(
            [row["delta_vs_stay_out_s"] for row in expected],
            [row["delta_vs_stay_out_s"]["mean"] for row in comparison],
        )

    def test_neutralised_stop_discount_and_option_traffic(self):
        result = evaluate_scenarios(
            3, 0, [0, 1], 0, 0, 0, 10,
            neutralisation_laps=[2], neutralisation_pit_cost_fraction=0.4,
            traffic_s_by_option={"stay_out": 2, "1": 3},
        )
        self.assertEqual([x["delta_vs_stay_out_s"]["mean"] for x in result["options"]], [0, 8, 5])
        self.assertEqual(result["options"][0]["simulated_fraction_tied_or_best"], 1)

    def test_paired_identical_tyre_shocks_cancel(self):
        result = evaluate_scenarios(
            4, 0, [0, 2], 0, 0, 0, 0, pace_sd_s=4,
            serial_correlation=0.95, tyre_state_correlation=1,
        )
        for out in result["options"]:
            self.assertEqual(out["delta_vs_stay_out_s"], {"mean": 0, "p05": 0, "p50": 0, "p95": 0})
            self.assertEqual(out["simulated_fraction_tied_or_best"], 1)

    def test_seeded_paths_are_reproducible_with_nontrivial_uncertainty(self):
        args = (12, 10, [0, 4, 8], 0.09, 0.05, -0.5, 10)
        options = dict(pace_sd_s=0.6, pit_cost_sd_s=1.3, draws=300, seed=18)
        first = evaluate_scenarios(*args, **options)
        self.assertEqual(first, evaluate_scenarios(*args, **options))
        sample = first["options"][1]["delta_vs_stay_out_s"]
        self.assertLess(sample["p05"], sample["p95"])
        self.assertNotEqual(first["options"], evaluate_scenarios(*args, **(options | {"seed": 19}))["options"])

    def test_simulated_pace_paths_have_specified_dependence(self):
        old, new = _ar1_pair(2000, 60, 0.75, 0.35, np.random.default_rng(4))
        serial = np.corrcoef(old[:, :-1].ravel(), old[:, 1:].ravel())[0, 1]
        simultaneous = np.corrcoef(old.ravel(), new.ravel())[0, 1]
        self.assertAlmostEqual(serial, 0.75, delta=0.02)
        self.assertAlmostEqual(simultaneous, 0.35, delta=0.02)
        self.assertAlmostEqual(float(old.std()), 1, delta=0.03)

    def test_invalid_inputs_raise(self):
        args = (4, 0, [0, 2], 0, 0, 0, 10)
        for kwargs in (
            {"draws": 5001}, {"neutralisation_laps": [0]}, {"neutralisation_laps": [5]},
            {"traffic_s_by_option": {"3": 1}}, {"traffic_sd_s": 2},
            {"pace_sd_s": float("nan")}, {"serial_correlation": 1},
            {"pit_cost_sd_s": -1}, {"seed": 0.5},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                evaluate_scenarios(*args, **kwargs)
