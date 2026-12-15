import unittest
from unittest.mock import patch

from research.predict_pace import ForecastRow, calibration_radius, make_rows, run, scores


def observed(number, start, duration, pit=False):
    return (44, start * 1_000_000, {"lap_number": number, "lap_duration": duration,
                                   "is_pit_out_lap": pit})


class PredictPaceTests(unittest.TestCase):
    def test_future_target_and_later_correction_cannot_change_prior_decision(self):
        prior = [observed(1, 0, 90), observed(2, 90, 89)]
        original = make_rows("test", prior + [observed(3, 179, 88)])[1]
        modified = make_rows("test", prior + [observed(3, 179, 108, True),
                                               observed(2, 500, 70, True)])[1]
        self.assertEqual((original.as_of_us, original.features, original.rolling_s),
                         (modified.as_of_us, modified.features, modified.rolling_s))
        self.assertEqual((original.target_s, modified.target_s), (88, 108))

    def test_missing_and_overlapping_labels_are_unscored(self):
        rows = make_rows("test", [observed(1, 10, 90), observed(3, 15, 60)])
        self.assertTrue(all(row.target_s is None for row in rows))
        overlap = make_rows("test", [observed(1, 10, 90), observed(2, 15, 60)])
        self.assertTrue(all(row.target_s is None for row in overlap))

    def test_holdout_is_loaded_only_after_calibration_and_never_passed_to_fit(self):
        calls = []

        def sample(season, round_number):
            key = f"{season}-{round_number}"
            calls.append(key)
            return [ForecastRow(key, 1, (season * 100 + round_number) * 100 + n, 2,
                                90, 90, (0, 0, 1), 91) for n in range(12)], {"race": key}

        def record_fit(rows):
            self.assertTrue(all(r.race in ("2023-1", "2023-2", "2023-3", "2023-4") for r in rows))
            self.assertNotIn("2024-8", calls)
            return dict(intercept_s=1, weights=[0, 0, 0], center=[0, 0, 0], scale=[1, 1, 1])

        with patch("research.predict_pace.race_data", side_effect=sample), patch(
                "research.predict_pace.fit_ridge", side_effect=record_fit):
            report = run()
        self.assertEqual(calls[-2:], ["2023-5", "2024-8"])
        self.assertEqual(report["promotion_state"], "research_only")

    def test_interval_radius_and_missing_denominator(self):
        rows = [ForecastRow("test", 1, i, 2, 90, 90, (0, 0, 1), 92)
                for i in range(10)]
        rows += [ForecastRow("test", 1, 10, 2, 90, 90, (0, 0, 1), None)]
        result = scores(rows, "last", radius=calibration_radius(rows, "last", None))
        self.assertEqual(result["missing_outcomes"], 1)
        self.assertEqual(result["mae_s"], 2)
        self.assertEqual(result["empirical_interval_coverage"], 1)
