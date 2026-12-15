import json
from pathlib import Path
import tempfile
import unittest

from backend.event_catalog import event_catalog


class EventCatalogTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)
        (self.root/"2023_1_events.json").write_text(json.dumps({
            "season":2023, "round":1, "incidents":[],
            "overtakes":[{"id":"pass-1-a","timestamp":"2023-03-05T16:00:00Z",
                          "classification":"unresolved","attacker":44,"defender":1,"autopsy":{"big":True}},
                         {"id":"pass-1-b","classification":"corroborated_on_track_pass",
                          "attacker":14,"defender":44}],
        }))

    def test_paginates_omits_autopsies_and_filters_drivers(self):
        first = event_catalog(self.root,"overtakes",{"driver":["44"],"limit":["1"]})
        self.assertEqual(first["total"],2)
        self.assertEqual(first["next_offset"],1)
        self.assertNotIn("autopsy",first["events"][0])
        result = event_catalog(self.root,"overtakes",{"driver":["1"],"classification":["unresolved"]})
        self.assertEqual(result["total"],1)
        self.assertEqual(result["events"][0]["id"],"pass-1-a")
        self.assertNotIn("autopsy",result["events"][0])

    def test_empty_review_and_missing_race_are_distinct(self):
        self.assertTrue(event_catalog(self.root,"incidents",{"race":["2023-1"]})["available"])
        self.assertFalse(event_catalog(self.root,"incidents",{"race":["2023-2"]})["available"])
        with self.assertRaises(ValueError):
            event_catalog(self.root,"overtakes",{"race":["../invalid"]})
