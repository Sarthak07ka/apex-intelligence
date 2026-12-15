import unittest

from research.pair_context import infer_ahead


class PairContextTests(unittest.TestCase):
    def test_requires_recent_unique_rank_and_consistent_numeric_timing(self):
        time = 30_000_000
        ranks = {44: ([time-1], [{"position":4}]), 14: ([time-1], [{"position":3}])}
        gaps = {14: ([time-1], [{"gap_to_leader":4.1}])}
        interval = {"gap_to_leader":4.8, "interval":.7}
        self.assertEqual(infer_ahead(44,time,interval,ranks,gaps),(14,0.0))
        self.assertIsNone(infer_ahead(44,time,{**interval,"gap_to_leader":6},ranks,gaps))
        self.assertIsNone(infer_ahead(44,time,interval,{**ranks,1:ranks[14]},gaps))
        self.assertIsNone(infer_ahead(44,time,interval,ranks,{14:([time-3_000_000],[{"gap_to_leader":4.1}])}))
