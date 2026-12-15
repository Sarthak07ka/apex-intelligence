import unittest

import numpy as np

from research.predict_gap import average_precision, feature_vector, scores, train


def reading(at, gap, lead=8):
    return (at * 1_000_000, {"interval": gap, "gap_to_leader": lead})


class GapPredictorTests(unittest.TestCase):
    def test_feature_vector_cannot_see_future_packet(self):
        initial = [reading(5, 1.4), reading(10, .8)]
        future = initial + [reading(11, 9)]
        def compute(rows):
            return feature_vector(rows, [row[0] for row in rows], 10_000_000)
        self.assertEqual(compute(initial), compute(future))
        self.assertTrue(compute(future)[1])

    def test_refuses_missing_stale_or_lapped_observations(self):
        for rows in ([reading(0, 2), reading(10, .7)],
                     [reading(5, 2), reading(10, .7, "+1 LAP")],
                     [reading(5, 2), reading(13, .7)]):
            self.assertIsNone(feature_vector(rows, [row[0] for row in rows], 10_000_000))

    def test_precision_recall_ties_and_perfect_brier(self):
        self.assertAlmostEqual(average_precision([1,0,1,0], [.5]*4), .5)
        self.assertAlmostEqual(average_precision([1,0,1,0], [.9,.1,.8,.2]), 1)
        self.assertLess(scores(np.array([0,1]), np.array([0,1]))["brier"], 1e-12)

    def test_holdout_changes_do_not_change_fit(self):
        pairs = [[.2,.1,1],[1.4,.3,1.8]] * 300
        dev = dict(x=pairs,y=[1,0]*300,persistence=[1,0]*300)
        cal = dict(x=pairs[:150],y=[1,0]*75)
        self.assertEqual(train({"train":[dev],"calibration":[cal],"test":[{"y":[1]}]}),
                         train({"train":[dev],"calibration":[cal],"test":[{"y":[0]}]}))
