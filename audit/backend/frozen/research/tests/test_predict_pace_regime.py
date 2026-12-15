import unittest

from research.predict_pace_regime import decision_rows, regime_timeline, metrics


def source(lap, start, length, *, pit=False):
    return (44, round(start*1e6), {"lap_number": lap, "lap_duration": length, "is_pit_out_lap": pit})


class PaceRegimeTests(unittest.TestCase):
    def laps(self, next_duration=94):
        return [source(i, (i-1)*90,90) for i in range(1,6)] + [
            source(6,450,120,pit=True), source(7,570,next_duration)]

    def test_future_duration_only_changes_label(self):
        messages = [(0,"SESSION STARTED")]
        original = next(x for x in decision_rows("race",self.laps(),messages) if x["cutoff"] == 570_000_000)
        altered = next(x for x in decision_rows("race",self.laps(102),messages) if x["cutoff"] == 570_000_000)
        self.assertEqual(original["guarded"],90)
        self.assertEqual(original["last"],120)
        self.assertEqual({k:v for k,v in original.items() if k != "target"},
                         {k:v for k,v in altered.items() if k != "target"})
        self.assertNotEqual(original["target"],altered["target"])

    def test_no_future_phase_stratum_and_no_assumption_after_clear(self):
        rows = list(decision_rows("race", self.laps(), [(0,"SESSION STARTED"),
                    (571_000_000,"RED FLAG")]))
        target = next(x for x in rows if x["cutoff"]==570_000_000)
        self.assertEqual(target["phase"],"running")
        self.assertEqual(regime_timeline([(0,"SESSION STARTED"),(1,"RED FLAG"),
                         (2,"TRACK CLEAR")])[-1],(2,"unknown"))

    def test_absent_label_is_censored(self):
        row = {"target":None,"last":90,"guarded":90,"intervened":False}
        self.assertEqual(metrics([row],"last")["censored"],1)
        self.assertIsNone(metrics([row],"last")["mae_s"])
