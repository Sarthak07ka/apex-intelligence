"""All in-memory fixtures below are synthetic adversarial cases."""
import json,sys,unittest,tempfile
from pathlib import Path
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'frozen'))
from research.events import classify,seconds,Series,tyre_context,cache_source
from research.track import RacingLine
from research.strategy import evaluate_pit_windows
from research.strategy_scenarios import evaluate_scenarios,_ar1_pair

class ScienceTests(unittest.TestCase):
 def context(self,phase='race_running',pits=None):return {'phase':phase,'pit_candidates':pits or []}
 def candidate(self,date):return {'date':date,'overtaking_driver_number':77,'overtaken_driver_number':2,'position':13}
 @unittest.expectedFailure
 def test_invalid_timestamp_cannot_get_corroborated_pass(self):
  self.assertNotEqual(classify(self.candidate('2024-05-26T14:52:INVALID'),self.context(),9523)[0],'corroborated_on_track_pass')
 @unittest.expectedFailure
 def test_minute_report_must_not_verify_two_distinct_packets(self):
  results=[classify(self.candidate(t),self.context(),9523)[0] for t in ('2024-05-26T14:52:01Z','2024-05-26T14:52:59Z')]
  self.assertLess(sum(x=='corroborated_on_track_pass' for x in results),2)
 def test_unreviewed_pit_exchange_is_excluded(self):
  row=dict(self.candidate('2024-05-26T14:52:01Z'),overtaking_driver_number=99)
  t=seconds(row['date']);self.assertEqual(classify(row,self.context(pits=[{'possible_window_start':t-10,'possible_window_end':t+10}]),999)[0],'pit_cycle_candidate')
 def test_unreviewed_neutralized_exchange_is_excluded(self):
  self.assertEqual(classify(self.candidate('2024-05-26T14:52:01Z'),self.context('red_flag'),999)[0],'neutralized_position_change')
 def test_unseen_session_abstains(self):
  self.assertEqual(classify(self.candidate('2024-05-26T14:52:01Z'),self.context(),999)[0],'unresolved')
 def test_conflicting_stints_abstain(self):
  x={'driver_number':1,'lap_start':2,'lap_end':8,'compound':'HARD'}
  self.assertIsNone(tyre_context([x,dict(x,compound='SOFT')],1,4))
 def test_reconstruction_near_may_include_future_but_records_are_retrospective(self):
  series=Series([{'date':'2024-01-01T00:00:01Z','speed':100}]);at=seconds('2024-01-01T00:00:00.9Z')
  self.assertIsNotNone(series.near(at,.2));self.assertIsNone(series.at(at))
 def test_sparse_reconstruction_abstains(self):
  series=Series([{'date':'2024-01-01T00:00:01Z'}]);self.assertIsNone(series.near(seconds('2024-01-01T00:00:10Z'),.75))
 def test_missing_cache_has_no_synthetic_rows(self):
  with tempfile.TemporaryDirectory() as tmp:
   data,proof=cache_source('location',9523,directory=Path(tmp));self.assertEqual(data,[]);self.assertEqual(proof['status'],'missing')
 def test_geometry_unknown_pit_and_nonfinite_abstain(self):
  line=RacingLine([{'X':0,'Y':0},{'X':1000,'Y':0},{'X':1000,'Y':1000}])
  self.assertEqual(line.match(10,0)['status'],'pit_context_unknown')
  self.assertEqual(line.match(float('nan'),0,pit=False)['status'],'invalid_location')
  self.assertEqual(line.match(10,0,pit=True)['status'],'pit_excluded')
 def test_geometry_units_scale_changes_progress_not_fraction(self):
  a=[{'X':0,'Y':0},{'X':1000,'Y':0},{'X':1000,'Y':1000}];b=[{k:v*10 for k,v in p.items()} for p in a]
  x=RacingLine(a).match(200,0,pit=False);y=RacingLine(b).match(2000,0,pit=False)
  self.assertAlmostEqual(x['lap_fraction'],y['lap_fraction']);self.assertEqual(y['progress'],10*x['progress'])
 def test_zero_uncertainty_matches_deterministic(self):
  args=(4,2,[0,2],1,0,0,5);baseline=evaluate_pit_windows(*args);scenario=evaluate_scenarios(*args,draws=20)
  self.assertEqual([r['delta_vs_stay_out_s'] for r in baseline['options']],[r['delta_vs_stay_out_s']['mean'] for r in scenario['options'][1:]])
 def test_seed_reproducible_and_explicit_uncalibrated(self):
  kw={'pace_sd_s':2,'pit_cost_sd_s':1,'draws':100,'seed':37}
  first=evaluate_scenarios(10,4,[0,2],.1,.1,-.2,20,**kw)
  self.assertEqual(first,evaluate_scenarios(10,4,[0,2],.1,.1,-.2,20,**kw));self.assertIn('not_historically_calibrated',first['calibration_status'])
 def test_invalid_uncertainty_rejected(self):
  with self.assertRaises(ValueError):evaluate_scenarios(10,4,[0],.1,.1,0,20,serial_correlation=1)
  with self.assertRaises(ValueError):evaluate_scenarios(10,4,[0],.1,.1,0,20,pace_sd_s=float('nan'))
 def test_declared_correlations_empirically_recovered(self):
  a,b=_ar1_pair(2000,30,.7,.5,np.random.default_rng(4));self.assertAlmostEqual(np.corrcoef(a[:,1:].ravel(),a[:,:-1].ravel())[0,1],.7,delta=.025);self.assertAlmostEqual(np.corrcoef(a.ravel(),b.ravel())[0,1],.5,delta=.025)
if __name__=='__main__':unittest.main(verbosity=2)
