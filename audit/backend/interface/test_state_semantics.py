"""Synthetic historical-state adversarial examples; source file is read-only."""
import json
from pathlib import Path
import sqlite3
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"frozen"))
from backend.analysis_api import observed_state
from research.session_index import encode_observation,decode_observation

class StateSemantics(unittest.TestCase):
 def setUp(self):
  self.db=sqlite3.connect(":memory:");self.db.row_factory=sqlite3.Row
  self.addCleanup(self.db.close)
  self.db.executescript((ROOT/"frozen/research/session_index.sql").read_text())
 def insert(self,kind,at,row):
  self.db.execute("insert into samples values (?,?,?,?)",(kind,44,at,json.dumps(row)))
 @unittest.expectedFailure
 def test_prior_lap_context_must_not_depend_on_final_future_duration(self):
  self.insert("laps",0,{"lap_number":2,"lap_duration":100})
  first=observed_state(self.db,44,90_000_000)["state"]["lap"]
  self.db.execute("update samples set payload=? where endpoint='laps'",
                  (json.dumps({"lap_number":2,"lap_duration":80}),))
  second=observed_state(self.db,44,90_000_000)["state"]["lap"]
  self.assertEqual(first,second,"Historical lap availability depends on eventual recorded completion")
 def test_future_telemetry_cannot_enter_snapshot(self):
  self.insert("car_data",100,{"speed":10})
  self.insert("car_data",200,{"speed":300})
  self.assertEqual(observed_state(self.db,44,150)["state"]["car_data"]["observation"]["speed"],10)
 def test_compact_unknown_channels_preserved(self):
  original={"date":"2024-01-01T00:00:00Z","new_sensor":17}
  packed=encode_observation("car_data",original,True)
  self.assertEqual(decode_observation("car_data",packed),original)
 def test_overlapping_stints_abstain(self):
  self.insert("laps",0,{"lap_number":2,"lap_duration":100})
  for compound in ("HARD","SOFT"):
   self.insert("stints",None,{"lap_start":1,"lap_end":10,"compound":compound})
  self.assertIsNone(observed_state(self.db,44,50_000_000)["state"]["tyres"])
if __name__=="__main__":unittest.main(verbosity=2)
