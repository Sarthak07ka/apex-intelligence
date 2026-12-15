"""Read only copied audit evidence; no active sources or acquisition."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import sqlite3
from contextlib import closing

ROOT=Path(__file__).parent
baseline=json.loads((ROOT/"BASELINE.json").read_text())
changed=[name for name,digest in baseline["files"].items()
         if not (ROOT/name).is_file() or hashlib.sha256((ROOT/name).read_bytes()).hexdigest()!=digest]
report={"baseline_commit":baseline["commit"],"baseline_hash_mismatches":changed,"databases":{}}
for name in ("catalog","archive"):
 with closing(sqlite3.connect((ROOT/"artifacts"/(name+".sqlite")).resolve().as_uri()+"?mode=ro",uri=True)) as db:
  report["databases"][name]={"integrity_check":db.execute("pragma integrity_check").fetchone()[0]}
  if name=="catalog":
   races=[json.loads(row[0]) for row in db.execute("select body from races")]
   keys=[(r["season"],r["round"]) for r in races]
   report["databases"][name].update(races=len(races),duplicate_race_ids=len(keys)-len(set(keys)),
       circuit_ids=len({r["Circuit"]["circuitId"] for r in races}),
       result_rows=sum(len(r.get("Results",[])) for r in races),
       duplicate_driver_results=sum(len(r.get("Results",[]))-len({v["Driver"]["driverId"] for v in r.get("Results",[])}) for r in races),
       per_season=dict(Counter(r["season"] for r in races)))
  else:
   report["databases"][name].update(
    partition_states=db.execute("select status,count(*) from partitions group by status").fetchall(),
    failures=db.execute("select endpoint,error,count(*) from partitions where status='failed' group by endpoint,error order by count(*) desc").fetchall(),
    channel_source_rows=db.execute("select endpoint,count(*),sum(rows) from partitions where status='ready' group by endpoint").fetchall())
   problems=[]
   for season,rnd,session,endpoint,driver,proof in db.execute("select season,round,session,endpoint,driver,provenance from partitions where status='ready'"):
    try:
     evidence=json.loads(proof)
     if len(evidence)!=1 or not evidence[0].get("sha256") or not evidence[0].get("url"):
      problems.append([season,rnd,endpoint,driver,"missing or ambiguous proof"])
    except (ValueError,TypeError):
     problems.append([season,rnd,endpoint,driver,"unreadable proof"])
   report["databases"][name]["ready_provenance_metadata_problems"]=problems
events={}
for path in sorted((ROOT/"artifacts").glob("*_events.json")):
 d=json.loads(path.read_text())
 rows=d.get("overtakes",[])
 events[path.name]={"season":d.get("season"),"round":d.get("round"),
  "classifications":dict(Counter(r.get("classification") for r in rows)),
  "duplicate_event_ids":len(rows)-len({r.get("id") for r in rows}),
  "incidents":len(d.get("incidents",[])),
  "scope":"Copied artifact version not proven bound to frozen commit"}
report["events"]=events
models={}
for path in sorted((ROOT/"artifacts").glob("*predict*.json")):
 d=json.loads(path.read_text())
 models[path.name]={"keys":list(d),"sha256":hashlib.sha256(path.read_bytes()).hexdigest(),
 "contains_model_or_dataset_digest":any("sha256" in str(k).lower() or "hash" in str(k).lower() for k in d),
 "scope":"Top-level digest discovery is diagnostic, not a recursive lineage validation."}
report["model_artifacts"]=models
(ROOT/"HISTORICAL_EVIDENCE.json").write_text(json.dumps(report,indent=2,allow_nan=False)+"\n")
print(json.dumps({"hash_mismatches":changed,"integrity":{k:v["integrity_check"] for k,v in report["databases"].items()},
                 "event_artifacts":len(events),"model_artifacts":len(models)}))
if changed: raise SystemExit(1)
