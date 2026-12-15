"""Synthetic isolated HTTP/contract probes; baseline source stays unchanged."""
import contextlib
import http.client
import io
import json
from pathlib import Path
import socket
import sqlite3
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

AUDIT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(AUDIT/"frozen"))
from backend import app, analysis_api
from research.session_index import open_read

class ContractTests(unittest.TestCase):
 def setUp(self):
  workspace=tempfile.TemporaryDirectory()
  self.addCleanup(workspace.cleanup)
  self.root=Path(workspace.name)
  self.store=self.root/"research"
  (self.store/"data").mkdir(parents=True)
  self.db=self.store/"data/2024_8_analysis.sqlite"
  with contextlib.closing(sqlite3.connect(self.db)) as db:
   db.executescript((AUDIT/"frozen/research/session_index.sql").read_text())
   db.execute("insert into identity values(2024,8,9523,'frozen-test')")
   db.commit()
  for attribute,value in [('DATA',self.root/"catalog"),('ROOT',self.root/"backend")]:
   p=patch.object(app,attribute,value);p.start();self.addCleanup(p.stop)
  p=patch.object(analysis_api,"ROOT",self.store);p.start();self.addCleanup(p.stop)
  p=patch.object(analysis_api,"index_path",lambda *a:self.db);p.start();self.addCleanup(p.stop)
  self.server=app.ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
  thread=threading.Thread(target=self.server.serve_forever,daemon=True);thread.start()
  self.addCleanup(self.server.server_close);self.addCleanup(self.server.shutdown)
 def request(self,path,body=None,origin=None,raw=None):
  connection=http.client.HTTPConnection("127.0.0.1",self.server.server_port,timeout=3)
  self.addCleanup(connection.close)
  headers={}
  if origin:headers["Origin"]=origin
  encoded=raw if raw is not None else json.dumps(body) if body is not None else None
  if encoded is not None:headers["Content-Type"]="application/json"
  connection.request("POST" if encoded is not None else "GET",path,body=encoded,headers=headers)
  response=connection.getresponse()
  return response.status,json.loads(response.read())
 def test_health_and_legacy_races_do_not_synthesize_missing_results(self):
  status,data=self.request("/api/health");self.assertEqual(status,200)
  status,data=self.request("/api/races?season=2024");self.assertEqual(data,{"races":[]})
 def test_unavailable_artifact_and_unknown_report_remain_unavailable(self):
  self.assertEqual(self.request("/api/v1/races/2024-8/events")[0],404)
  self.assertEqual(self.request("/api/v1/prediction/reports/not-real")[0],404)
 def test_sparse_unknown_driver_state_is_null(self):
  status,data=self.request("/api/v1/races/2024-8/state?driver=999&at=2024-05-26T14:00:00Z")
  self.assertEqual(status,200)
  self.assertTrue(all(value is None for value in data["state"].values()))
 def test_oversize_window_and_naive_timestamp_are_client_errors(self):
  for start,end in [('2024-05-26T14:00:00Z','2024-05-26T15:00:00Z'),
                    ('2024-05-26T14:00:00','2024-05-26T14:00:01')]:
   status,_=self.request("/api/v1/races/2024-8/telemetry?driver=44&start="+start+"&end="+end)
   self.assertEqual(status,400)
 def test_nonlocal_origin_and_invalid_body_rejected(self):
  self.assertEqual(self.request("/api/ingest",{},origin="https://foreign.example")[0],403)
  self.assertEqual(self.request("/api/ingest",raw="not-json")[0],400)
 def test_unexpected_scenario_option_and_nan_rejected(self):
  body=dict(laps_remaining=4,old_age=2,candidate_after=[0],old_slope=1,new_slope=0,new_delta=0,pit_cost=5)
  self.assertEqual(self.request("/api/v1/strategy/scenarios",{**body,"old_slope":float("nan")})[0],400)
  self.assertEqual(self.request("/api/v1/strategy/scenarios",{**body,"invented":4})[0],400)
 @unittest.expectedFailure
 def test_requested_index_race_identity_must_match_response(self):
  with contextlib.closing(sqlite3.connect(self.db)) as db:
   db.execute("update identity set season=2023,round=1,session=7953");db.commit()
  status,data=self.request("/api/v1/races/2024-8/coverage")
  self.assertNotEqual(status,200,"Requested Monaco index returns Bahrain identity with HTTP 200")
 @unittest.expectedFailure
 def test_malformed_model_artifact_is_server_failure_not_client_bad_request(self):
  (self.store/"data/predictive_gap.json").write_text("broken")
  status,_=self.request("/api/v1/prediction/reports/close-gap")
  self.assertEqual(status,503)
 @unittest.expectedFailure
 def test_invalid_coordinate_observation_not_served_as_valid_source_value(self):
  with contextlib.closing(sqlite3.connect(self.db)) as db:
   at=1716732000000000
   db.execute("insert into samples values('location',44,?,?)",(at,json.dumps({"x":float("nan"),"y":0,"z":0})));db.commit()
  status,result=self.request("/api/v1/races/2024-8/state?driver=44&at=2024-05-26T14:00:00Z")
  self.assertTrue(result["state"]["location"] is None or result["state"]["location"].get("quality")=="invalid")
if __name__=="__main__":unittest.main(verbosity=2)
