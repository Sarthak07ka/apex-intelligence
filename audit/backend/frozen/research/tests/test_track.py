import unittest

from research.track import RacingLine


class TrackTests(unittest.TestCase):
    def setUp(self):
        self.line = RacingLine([{"X": x, "Y": y} for x, y in
                               [(0, 0), (900, 0), (900, 20), (0, 20), (0, 0)]])

    def test_projection(self):
        p = self.line.match(200, 1, pit=False, ambiguity_margin=5)
        self.assertEqual(p["status"], "estimated")
        self.assertEqual(p["progress"], 200)
        self.assertEqual(p["residual"], 1)
        self.assertIsNone(p["corner"])

    def test_close_parallel_sections_abstain(self):
        self.assertEqual(self.line.match(200, 10, pit=False)["status"], "ambiguous")

    def test_pit_context_and_off_reference(self):
        self.assertEqual(self.line.match(200, 0, pit=True)["status"], "pit_excluded")
        self.assertEqual(self.line.match(200, 0)["status"], "pit_context_unknown")
        self.assertEqual(self.line.match(200, 200, pit=False)["status"], "off_reference")


class RegistrationTests(unittest.TestCase):
    @staticmethod
    def line(y=0):
        return RacingLine([{"X": x, "Y": height + y} for x,height in
                           [(0, 0), (1000, 0), (1000, 500), (0, 500), (0, 0)]])

    @staticmethod
    def marker(number, x):
        return {"number": number, "trackPosition": {"x": x, "y": 0}}

    def test_two_lap_registration(self):
        from research.track_registration import register
        corners = register(self.line(), self.line(2), [self.marker(1, 200), self.marker(2, 700)], 2)
        self.assertEqual([c["number"] for c in corners], [1, 2])
        self.assertEqual(corners[0]["reference_residual_source_units"], 0)
        self.assertEqual(corners[0]["validation_residual_source_units"], 2)

    def test_wrong_numbering_and_direction_rejected(self):
        from research.track_registration import register
        with self.assertRaisesRegex(ValueError, "numbers"):
            register(self.line(), self.line(), [self.marker(1, 200), self.marker(1, 700)], 2)
        with self.assertRaisesRegex(ValueError, "ordering"):
            register(self.line(), self.line(), [self.marker(1, 700), self.marker(2, 200)], 2)

    def test_inconsistent_reference_abstains(self):
        from research.track_registration import register
        with self.assertRaisesRegex(ValueError, "unambiguous"):
            register(self.line(), self.line(200), [self.marker(1, 200)], 1)
