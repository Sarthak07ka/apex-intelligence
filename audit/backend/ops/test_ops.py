"""Independent synthetic operational adversarial fixtures; no active network or data writes."""
import sys, unittest, tempfile, json, sqlite3, hashlib, io
from pathlib import Path
from unittest.mock import patch, Mock
from urllib.error import HTTPError, URLError
ROOT=Path(__file__).resolve().parents[1]
sys.dont_write_bytecode=True
sys.path[:0]=[str(ROOT/'frozen'),str(ROOT/'frozen/research')]
import ingest_openf1 as ingest
from research import processing, session_index
from backend import analysis_api, app

class OpsAudit(unittest.TestCase):
 def setUp(self):
  t=tempfile.TemporaryDirectory();self.addCleanup(t.cleanup);self.tmp=Path(t.name)
 def fetch_error(self, code, headers=None):
  return HTTPError('https://api.openf1.org',code,'fixture',headers or {},None)
 def test_auth_401_403_fail_closed_without_retries(self):
  for code in (401,403):
   with patch.object(ingest,'BASE',self.tmp/str(code)),patch.object(ingest.urllib.request,'urlopen',side_effect=self.fetch_error(code)) as get,patch.object(ingest.time,'sleep') as sleep:
    with self.assertRaises(HTTPError):ingest.fetch('car_data','session_key=1')
    self.assertEqual(get.call_count,1);sleep.assert_not_called()
 def test_429_retry_after_not_retried_early(self):
  response=Mock();response.__enter__=Mock(return_value=io.BytesIO(b'[]'));response.__exit__=Mock(return_value=False)
  with patch.object(ingest,'BASE',self.tmp),patch.object(ingest.urllib.request,'urlopen',side_effect=[self.fetch_error(429,{'Retry-After':'20'}),response]),patch.object(ingest.time,'sleep') as sleep:
   self.assertEqual(ingest.fetch('car_data','session_key=1'),[])
   self.assertEqual(sleep.call_args_list[0].args,(20.0,))
 def test_long_retry_after_returns_to_operator(self):
  with patch.object(ingest,'BASE',self.tmp),patch.object(ingest.urllib.request,'urlopen',side_effect=self.fetch_error(429,{'Retry-After':'121'})) as get,patch.object(ingest.time,'sleep') as sleep:
   with self.assertRaises(HTTPError):ingest.fetch('laps','session_key=1')
   self.assertEqual(get.call_count,1);sleep.assert_not_called()
 def test_transient_connection_recovers_and_caches(self):
  response=Mock();response.__enter__=Mock(return_value=io.BytesIO(b'[{"session_key":1}]'));response.__exit__=Mock(return_value=False)
  with patch.object(ingest,'BASE',self.tmp),patch.object(ingest.urllib.request,'urlopen',side_effect=[URLError('fixture'),response]) as get,patch.object(ingest.time,'sleep'):
   a=ingest.fetch('laps','session_key=1');b=ingest.fetch('laps','session_key=1')
   self.assertEqual(a,b);self.assertEqual(get.call_count,2)
 def test_index_load_rejects_content_hash_and_count_mismatch(self):
  cache=self.tmp/'cache/openf1';cache.mkdir(parents=True)
  url='https://api.openf1.org/v1/laps?session_key=1';raw=b'[{"session_key":1}]'
  path=cache/(hashlib.sha256(url.encode()).hexdigest()+'.json');path.write_bytes(raw)
  row={'provenance':json.dumps([{'url':url,'sha256':'wrong'}]),'rows':1}
  with self.assertRaises(ValueError):session_index.load_partition(self.tmp,row)
  row['provenance']=json.dumps([{'url':url,'sha256':hashlib.sha256(raw).hexdigest()}]);row['rows']=2
  with self.assertRaises(ValueError):session_index.load_partition(self.tmp,row)
 @unittest.expectedFailure
 def test_worker_rejects_missing_dense_table_rows(self):
  p=self.tmp/'empty.sqlite'
  with sqlite3.connect(p) as db:db.execute('create table partitions(endpoint,state)')
  self.assertFalse(processing.index_usable(p))
 @unittest.expectedFailure
 def test_ready_worker_rechecks_corrupt_output_index(self):
  # Existing-state fast path trusts any file when source fingerprint is unchanged.
  store=self.tmp/'data';store.mkdir();db=sqlite3.connect(store/'archive.sqlite');self.addCleanup(db.close)
  db.execute('create table partitions(season,round,session,endpoint,driver,status,rows,error,provenance,updated_at)')
  for endpoint,driver in [('drivers',0),('car_data',44),('location',44)]:
   db.execute("insert into partitions values(2024,8,1,?,?,'ready',1,NULL,'[]','2024-01-01T00:00:00Z')",(endpoint,driver))
  db.commit();(store/'2024_8_analysis.sqlite').write_bytes(b'corrupted')
  state={'2024-8':{'fingerprint':'fixture','status':'ready'}}
  with patch.object(processing,'source_fingerprint',return_value='fixture'):
   processing.run_cycle(self.tmp,state,min_free_gib=0)
  self.assertNotEqual(state['2024-8']['status'],'ready')
 @unittest.expectedFailure
 def test_predictive_report_rejects_unverifiable_provenance(self):
  (self.tmp/'data').mkdir();(self.tmp/'data/predictive_gap.json').write_text('{"version":"forged","status":"approved","fit":{}}')
  with patch.object(analysis_api,'ROOT',self.tmp):
   _,status=analysis_api.prediction_report('/api/v1/prediction/reports/close-gap')
  self.assertNotEqual(status,200)
 @unittest.expectedFailure
 def test_race_artifact_rejects_wrong_identity(self):
  (self.tmp/'data').mkdir();(self.tmp/'data/2024_8_events.json').write_text('{"season":2023,"round":1,"overtakes":[]}')
  with patch.object(analysis_api,'ROOT',self.tmp):_,status=analysis_api.artifact(2024,8,'events')
  self.assertNotEqual(status,200)
 def test_api_missing_model_is_explicitly_unavailable(self):
  with patch.object(analysis_api,'ROOT',self.tmp):
   payload,status=analysis_api.prediction_report('/api/v1/prediction/reports/close-gap')
  self.assertEqual(status,404);self.assertFalse(payload['available'])
 def test_malformed_artifact_is_not_synthetic_fallback(self):
  (self.tmp/'data').mkdir();(self.tmp/'data/2024_8_events.json').write_text('broken')
  with patch.object(analysis_api,'ROOT',self.tmp),self.assertRaises(ValueError):analysis_api.artifact(2024,8,'events')
 def test_stale_heartbeat_is_unknown(self):
  p=self.tmp/'worker.json';p.write_text('{"status":"running","heartbeat_at":"2000-01-01T00:00:00+00:00"}')
  self.assertEqual(app.archive_worker(p)['state'],'stale_or_unknown')
 def test_legacy_health_contract_without_live_server(self):
  h=object.__new__(app.Handler);h.path='/api/health';results=[];h.send=lambda data,status=200:results.append((data,status))
  h.do_GET();self.assertEqual(results[0][1],200);self.assertEqual(results[0][0]['status'],'ok')

if __name__=='__main__':unittest.main(verbosity=2)
