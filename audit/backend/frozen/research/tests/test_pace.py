import unittest

from research.pace import analyse, block_interval, caution_times, clean_laps, teammate_rows


def lap(driver=1, number=10, time="2023-03-05T16:00:00Z"):
    return dict(driver_number=driver, lap_number=number, date_start=time,
                lap_duration=100, is_pit_out_lap=False)


def stint(driver=1, start=6, end=20):
    return dict(driver_number=driver, lap_start=start, lap_end=end, stint_number=2,
                compound="HARD", tyre_age_at_start=0)


class PaceTests(unittest.TestCase):
    def test_ambiguous_stint_and_pit_are_excluded(self):
        rows, counts = clean_laps([lap()], [stint(), stint()], [], [])
        self.assertFalse(rows)
        self.assertEqual(counts["missing_or_ambiguous_stint"], 1)
        rows, counts = clean_laps([lap()], [stint()], [], [{"lap_number": 11, "driver_number": 1}])
        self.assertFalse(rows)
        self.assertEqual(counts["pit_or_unknown_pit_out"], 1)

    def test_red_period_ends_at_observed_restart(self):
        control = [
            dict(lap_number=1, date="2023-03-05T16:00:10Z", flag="RED", message="RED FLAG"),
            dict(lap_number=1, date="2023-03-05T16:05:00Z", flag="GREEN", scope="Track",
                 message="GREEN LIGHT - PIT EXIT OPEN"),
            dict(lap_number=1, date="2023-03-05T16:10:00Z", message="SESSION STARTED"),
        ]
        _, spans = caution_times(control)
        self.assertEqual(spans[0][1] - spans[0][0], 650_000_000)
        rows, counts = clean_laps([lap(1, 10)], [stint()], control, [])
        self.assertFalse(rows)
        self.assertEqual(counts["wall_clock_caution"], 1)

    def test_phase_and_compound_match_and_gap_guard(self):
        rows, _ = clean_laps([lap(), lap(2, time="2023-03-05T16:00:15Z"),
                              lap(1, 11), lap(2, 11, "2023-03-05T16:00:31Z")],
                             [stint(), stint(2)], [], [])
        roster = [{"team_name": "Example", "driver_number": i} for i in (1, 2)]
        paired = teammate_rows(rows, roster)
        self.assertEqual([r[0] for r in paired["Example", 1, 2]], [10])

    def test_block_interval_abstains_for_fragmented_rows(self):
        contiguous = [(i, 1, 1, 0.321, 0) for i in range(20)]
        self.assertEqual(block_interval(contiguous), [0.321, 0.321])
        self.assertIsNone(block_interval([(i * 2, 1, 1, 0.321, 0) for i in range(20)]))

    def test_required_channel_missing_is_unknown(self):
        report = analyse([lap()], [stint()], [{"driver_number": 1}], [], [])
        self.assertEqual(report["availability"], "required_channel_missing")
        self.assertIsNone(report["eligible_laps"])
