import json,tempfile,unittest
from pathlib import Path
import app

class BackendTests(unittest.TestCase):
 def setUp(self):
  self.old=app.DATA;self.temp=tempfile.TemporaryDirectory();app.DATA=Path(self.temp.name)
 def tearDown(self): app.DATA=self.old;self.temp.cleanup()
 def test_empty_coverage_is_not_zero_incidents(self):
  c=app.coverage();self.assertEqual(c['totals']['races'],0);self.assertEqual(len(c['seasons']),5)
 def test_merge_lap_positions_not_claimed_as_overtakes(self):
  with app.connect() as c:
   c.execute('insert into races values(?,?,?)',(2024,1,json.dumps({'Results':[]})))
   c.execute('insert into details values(?,?,?,?)',(2024,1,'laps',json.dumps([{'number':'1','Timings':[{'driverId':'a','position':'2','time':'1:23.000'}]},{'number':'2','Timings':[{'driverId':'a','position':'1','time':'1:22.000'}]}])))
  d=app.race_data(2024,1);self.assertEqual(d['coverage']['lap_records'],2);self.assertIn('not validated',d['positionChanges'][0]['classification']);self.assertIsNone(d['positionChanges'][0]['location'])
 def test_cached_source_never_downloads(self):
  url=app.BASE+'2024/results.json'
  with app.connect() as c: c.execute('insert into cache values(?,?,?)',(url,app.now(),json.dumps({'MRData':{'total':'0'}})))
  self.assertEqual(app.fetch('2024/results.json')['MRData']['total'],'0')
 def test_paginated_lap_fragments(self):
  from unittest.mock import patch
  pages=[{'MRData':{'limit':'1','total':'2','RaceTable':{'Races':[{'Laps':[{'number':'1','Timings':[{'driverId':'a','position':'1'}]}]}]}}},{'MRData':{'limit':'1','total':'2','RaceTable':{'Races':[{'Laps':[{'number':'1','Timings':[{'driverId':'b','position':'2'}]}]}]}}}]
  with patch.object(app,'fetch',side_effect=pages):
   rows=app.paginated('2024/1/laps.json')
  self.assertEqual(len(rows),2)
  self.assertEqual(rows[1]['Timings'][0]['driverId'],'b')
 def test_ingestion_lock(self):
  app.LOCK.acquire()
  try:
   with self.assertRaises(ValueError): app.start_job(2024)
  finally: app.LOCK.release()
 def test_comparison_team_changes_dns_and_consistency(self):
  def result(driver,team,pos,points,status='Finished'):
   return {'Driver':{'driverId':driver,'givenName':driver,'familyName':'Test'},'Constructor':{'constructorId':team,'name':team},'position':str(pos),'points':str(points),'grid':'1','status':status}
  races=[{'round':'1','raceName':'One','Results':[result('a','X',1,25),result('b','X',2,18),result('c','Y',20,0,'Did not start')]},{'round':'2','raceName':'Two','Results':[result('a','Y',3,15),result('b','X',19,0,'Engine')]}]
  with app.connect() as c:
   for r in races:c.execute('insert into races values(?,?,?)',(2024,int(r['round']),json.dumps(r)))
  out=app.comparison(2024);drivers={d['driverId']:d for d in out['drivers']};teams={t['constructorId']:t for t in out['constructors']}
  self.assertEqual(drivers['a']['points'],40);self.assertEqual(drivers['a']['position_stddev'],1);self.assertEqual(drivers['a']['podiums'],2)
  self.assertEqual(set(drivers['a']['constructors']),{'X','Y'});self.assertEqual(teams['X']['points'],43);self.assertEqual(teams['X']['starts'],3)
  self.assertEqual(drivers['c']['starts'],0);self.assertIsNone(drivers['c']['position_stddev']);self.assertEqual(drivers['b']['non_finishes'],1)
 def test_comparison_empty_and_invalid(self):
  self.assertEqual(app.comparison(2024)['drivers'],[])
  with self.assertRaises(ValueError):app.comparison(2020)
 def test_missing_race(self): self.assertIsNone(app.race_data(2022,1))
 def test_invalid_season(self):
  with self.assertRaises(ValueError): app.ingest(2021)
if __name__=='__main__':unittest.main()
