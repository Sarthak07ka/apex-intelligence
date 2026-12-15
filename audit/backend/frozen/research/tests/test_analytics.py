import unittest,sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).parents[1]))
from analytics import stint_trends
class AnalyticsTests(unittest.TestCase):
 def test_known_slope(self):
  laps=[dict(driver_number=1,lap_number=i,lap_duration=80+.1*i) for i in range(1,21)]
  result=stint_trends(laps,[dict(driver_number=1,lap_start=1,lap_end=20,compound='HARD')])
  self.assertAlmostEqual(result[0]['slope_seconds_per_lap'],.1)
 def test_caution_exclusion(self):
  laps=[dict(driver_number=1,lap_number=i,lap_duration=80+.1*i) for i in range(1,13)]
  result=stint_trends(laps,[dict(driver_number=1,lap_start=1,lap_end=12,compound='HARD')],[dict(lap_number=5,flag='YELLOW')])
  self.assertEqual(result,[])
 def test_small_sample_abstains(self):
  self.assertEqual(stint_trends([],[]),[])
if __name__=='__main__':unittest.main()
