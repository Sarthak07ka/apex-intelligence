import unittest

from research.strategy import evaluate_pit_windows, pit_window_study


class StrategyTests(unittest.TestCase):
    def test_recovers_known_pair_excess_and_excludes_missing_car(self):
        laps = [{"number": str(i), "Timings": [
            {"driverId": "driver", "time": "1:42.000" if i in (9, 10) else "1:30.000"}]}
                for i in range(2, 17)]
        out = pit_window_study(laps, [{"driverId": "driver", "lap": "9"},
                                     {"driverId": "absent", "lap": "9"}])
        self.assertEqual(out["denominator"], 2)
        self.assertEqual(out["included"], 1)
        self.assertEqual(out["excluded"]["missing_pair"], 1)
        self.assertEqual(out["estimate"]["median_s"], 24.0)

    def test_simulation_compares_same_horizon(self):
        result = evaluate_pit_windows(4, 2, [0, 2], 1, 0, 0, 5)
        self.assertEqual([r["delta_vs_stay_out_s"] for r in result["options"]], [-9, -4])

    def test_invalid_and_nonfinite_scenarios_rejected(self):
        with self.assertRaises(ValueError):
            evaluate_pit_windows(4, 2, [4], 1, 0, 0, 5)
        with self.assertRaises(ValueError):
            evaluate_pit_windows(4, 2, [0], float("nan"), 0, 0, 5)
