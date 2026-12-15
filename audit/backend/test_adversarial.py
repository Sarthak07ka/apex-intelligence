"""Synthetic adversarial fixtures. Expected failures represent confirmed baseline defects."""
import sys,unittest,tempfile,sqlite3,json
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).parent
sys.path[:0]=[str(ROOT/"frozen"),str(ROOT/"frozen/research")]
import archive
from research.predict_gap import feature_vector,last_reading
from research.track import RacingLine
from research.session_index import utc_us

class Adversarial(unittest.TestCase):
 @unittest.expectedFailure
 def test_ready_cache_corruption_must_trigger_revalidation(self):
  with tempfile.TemporaryDirectory() as tmp:
   file=Path(tmp)/"cache.json";file.write_text("corrupted")
   db=sqlite3.connect(":memory:");self.addCleanup(db.close)
   db.execute("create table partitions(season,round,session,endpoint,driver,status,rows,error)")
   db.execute("insert into partitions values(2024,8,9523,'car_data',44,'ready',100,NULL)")
   with patch.object(archive,"cache_path",return_value=file),patch.object(archive,"fetch") as fetch:
    archive.acquire(db,2024,8,9523,"car_data",44)
    self.assertTrue(fetch.called,"Corrupt existing cache was trusted solely because it exists")
 @unittest.expectedFailure
 def test_duplicate_conflicting_packet_must_abstain(self):
  rows=[(5_000_000,{"interval":2,"gap_to_leader":9}),
        (10_000_000,{"interval":.2,"gap_to_leader":9}),
        (10_000_000,{"interval":8,"gap_to_leader":9})]
  self.assertIsNone(feature_vector(rows,[r[0] for r in rows],10_000_000))
 def test_future_packet_does_not_change_predictor(self):
  a=[(5_000_000,{"interval":2,"gap_to_leader":9}),(10_000_000,{"interval":.2,"gap_to_leader":9})]
  b=a+[(11_000_000,{"interval":8,"gap_to_leader":9})]
  self.assertEqual(feature_vector(a,[r[0] for r in a],10_000_000),feature_vector(b,[r[0] for r in b],10_000_000))
 def test_excessive_gap_abstains(self):
  self.assertIsNone(last_reading([(1,{})],[1],10_000_000))
 def test_unknown_pit_state_does_not_assign_track(self):
  line=RacingLine([{"X":0,"Y":0},{"X":100,"Y":0},{"X":100,"Y":100}])
  self.assertEqual(line.match(10,0)["status"],"pit_context_unknown")
 def test_naive_timestamp_rejected(self):
  with self.assertRaises(ValueError):utc_us("2024-05-26T14:00:00")
if __name__=="__main__":unittest.main(verbosity=2)
