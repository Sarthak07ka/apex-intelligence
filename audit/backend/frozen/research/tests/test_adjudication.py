import unittest

from research.adjudication import score, stratified_sample


class AdjudicationTests(unittest.TestCase):
    def test_sample_blinds_detector_and_never_defaults_to_negative(self):
        sample,key = stratified_sample({(2023,1,0):True,(2023,1,10_000_000):False}, 5, 1)
        self.assertTrue(all("stratum" not in item and item["label"] is None for item in sample))
        self.assertEqual(score(sample,key)["status"],"adjudication_incomplete")
        self.assertIsNone(score(sample,key)["recall"])

    def test_reweights_distinct_strata_to_population_and_requires_evidence(self):
        private = [{"id":"a","stratum":"true","population":10,"sample_size":1},
                   {"id":"b","stratum":"false","population":90,"sample_size":1}]
        packet = [{"id":tag,"label":"pass","evidence_url":"https://example.test/review"} for tag in ("a","b")]
        out = score(packet,private)
        self.assertEqual(out["precision"],1)
        self.assertEqual(out["recall"],.1)
        packet[1]["evidence_url"] = None
        self.assertIsNone(score(packet,private)["precision"])

    def test_rejects_duplicate_review_rows(self):
        with self.assertRaises(ValueError):
            score([{"id":"a"},{"id":"a"}],[{"id":"a"}])
