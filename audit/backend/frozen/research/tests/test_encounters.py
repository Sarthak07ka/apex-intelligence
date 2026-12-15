import unittest

from research.encounters import measure_driver, race_mask


class ExposureTests(unittest.TestCase):
    @staticmethod
    def observed(interval, leader=5):
        return {"interval": interval, "gap_to_leader": leader}

    def test_thresholds_and_observed_denominator(self):
        rows = [(0, self.observed(.4)), (1_000_000, self.observed(.6)),
                (2_000_000, self.observed(1.2)), (3_000_000, self.observed(.3))]
        out = measure_driver(rows, [(0, 4_000_000, 2, False)], set(), 0, 4_000_000)
        self.assertEqual(out["eligible_s"], 3)
        self.assertEqual(out["close_s"], {"0.5": 0, "1.0": 1, "1.5": 3})

    def test_missing_is_not_zero_and_no_gap_bridging(self):
        rows = [(0, self.observed(.4)), (1_000_000, self.observed(.6, "+1 LAP")),
                (12_000_000, self.observed(.5))]
        out = measure_driver(rows, [(0, 20_000_000, 4, False)], set(), 0, 20_000_000)
        self.assertEqual(out["eligible_s"], 0)
        self.assertIsNone(out["close_share"]["1.0"])
        self.assertEqual(out["excluded_s_between_observations"]["sampling_gap"], 11)

    def test_caution_bounds(self):
        control = [(1, {"message":"SESSION STARTED"}), (2, {"flag":"YELLOW", "lap_number":5}),
                   (3, {"flag":"CHEQUERED"})]
        self.assertEqual(race_mask(control), (1, 3, {4, 5, 6}))
