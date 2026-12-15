import hashlib,json,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parent))
from guards import *

class CandidateGuardTests(unittest.TestCase):
 def test_conflict_permutation_invariant(self):
  a=[(1,{"v":2}),(1,{"v":9}),(2,{"v":1}),(2,{"v":1})]
  self.assertEqual(reconciled_observations(a),reconciled_observations(a[::-1]))
  self.assertEqual(len(reconciled_observations(a)),1)
 def test_cache_integrity_and_identity(self):
  raw=json.dumps([{"session_key":1,"driver_number":44}]).encode()
  proof={"sha256":hashlib.sha256(raw).hexdigest(),"rows":1}
  self.assertEqual(len(validated_cache(raw,proof,1,44)),1)
  with self.assertRaises(EvidenceMismatch):validated_cache(b"corrupt",proof,1,44)
  with self.assertRaises(EvidenceMismatch):validated_cache(raw,proof,2,44)
 def test_index_identity(self):
  with self.assertRaises(EvidenceMismatch):validate_identity({"season":2023,"round":1},2024,8)
 def test_censoring_uncertainty_widens(self):
  self.assertEqual(censoring_bounds(10,[0]*5)["brier_upper"],.5)
  self.assertEqual(censoring_bounds(10,[0]*10)["brier_upper"],0)
if __name__=="__main__":unittest.main(verbosity=2)
