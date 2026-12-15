import unittest

from research.predict_strategy import backtest, calibrated_radius, extract


class PitCostBacktestTests(unittest.TestCase):
    def test_future_laps_affect_target_not_reference(self):
        def laps(future):
            return [{"number": str(n), "Timings": [{"driverId": "d", "time":
                     "1:30.000" if n < 10 else future}]} for n in range(2, 16)]
        stops = [{"driverId": "d", "lap": "10"}]
        normal, _, _ = extract(laps("1:40.000"), stops)
        changed, _, _ = extract(laps("1:50.000"), stops)
        self.assertEqual(normal[0]["reference_laps"], list(range(2, 10)))
        self.assertEqual(normal[0]["reference_laps"], changed[0]["reference_laps"])
        self.assertEqual(normal[0]["pre_stop_median_s"], changed[0]["pre_stop_median_s"])
        self.assertEqual(normal[0]["target_s"], 20)
        self.assertEqual(changed[0]["target_s"], 40)

    def test_race_order_and_holdout_perturbation(self):
        def make(day):
            return {"race": str(day), "date": f"2024-03-{day:02}", "circuit": "venue",
                    "stops": 8, "excluded": {}, "observations": [
                        {"planned_pit_lap": 12, "target_s": day + 20} for _ in range(8)]}
        races = [make(day) for day in range(1, 15)]
        original = backtest(races[::-1])
        self.assertEqual(original["split"]["train"], [str(x) for x in range(1, 7)])
        self.assertEqual(original["split"]["holdout"], ["11", "12", "13", "14"])
        races[-1]["observations"][0]["target_s"] = 500
        changed = backtest(races)
        self.assertEqual(changed["parameters"], original["parameters"])
        name = "historical_median"
        self.assertEqual(changed["models"][name]["radius_s"], original["models"][name]["radius_s"])
        self.assertGreater(changed["models"][name]["race_weighted_mae_s"],
                           original["models"][name]["race_weighted_mae_s"])
        self.assertEqual(backtest(races[:-1])["status"], "abstained")

    def test_calibration_size_guard(self):
        self.assertIsNone(calibrated_radius([1, 2, 3]))
        self.assertEqual(calibrated_radius([1, 3, 2, 9]), 9)
