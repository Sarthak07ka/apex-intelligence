"""Incrementally publish local descriptive studies as supporting inputs arrive."""
from contextlib import closing
import argparse
import fcntl
import hashlib
import json
from pathlib import Path
import re
import sqlite3

from research import encounters, pace, strategy
from research.processing import atomic_write, utc_now
from research.session_index import ROOT, open_read


def catalog_fingerprints(path):
    if not path.is_file():
        return {}
    with closing(open_read(path)) as db:
        artifact_parts = {}
        for row in db.execute("SELECT season,round,kind,body FROM details ORDER BY kind"):
            group = artifact_parts.setdefault((row["season"],row["round"]), {})
            group[row["kind"]] = hashlib.sha256(row["body"].encode()).hexdigest()
        for row in db.execute("SELECT season,round,body FROM races"):
            group = artifact_parts.get((row["season"],row["round"]))
            if group is not None:
                group["results"] = hashlib.sha256(row["body"].encode()).hexdigest()
        return artifact_parts


def run(catalog, retry_failed=False):
    store = ROOT/"data"
    store.mkdir(exist_ok=True)
    progress = store/"derived-studies.json"
    with (store/"derived-studies.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        state = json.loads(progress.read_text()) if progress.exists() else {}
        fingerprints = catalog_fingerprints(catalog)
        versions = {
            name: hashlib.sha256(Path(module.__file__).read_bytes()).hexdigest()
            for name,module in (("encounters",encounters),("pace",pace),("strategy",strategy))
        }
        inputs = {}
        for path in store.glob("*_analysis.sqlite"):
            match = re.fullmatch(r"(20\d\d)_(\d{1,2})_analysis\.sqlite",path.name)
            if match:
                stat = path.stat()
                inputs[tuple(map(int,match.groups()))] = f"{stat.st_size}:{stat.st_mtime_ns}"
        for season, rnd in sorted(fingerprints.keys() | inputs.keys()):
            key = f"{season}_{rnd}"
            indexed = inputs.get((season,rnd))
            details = fingerprints.get((season,rnd),{})
            study = []
            if indexed:
                study.append(("pace", indexed, lambda: pace.build(season,rnd)))
                if "pitStops" in details:
                    study.append(("encounters", indexed+details["pitStops"]+details.get("results",""), lambda: encounters.main_report(season,rnd,catalog)))
            if {"laps","pitStops"} <= details.keys():
                study.append(("strategy",details["laps"]+details["pitStops"],lambda: strategy.build_study(season,rnd,catalog)))
            for kind, stamp, build in study:
                stamp += versions[kind]
                name = key+"_"+kind
                output = store/(name+".json")
                previous = state.get(name,{})
                if previous.get("input")==stamp and (
                        previous.get("status")=="ready" and output.is_file()
                        or previous.get("status")=="unavailable" and not retry_failed):
                    continue
                try:
                    build()
                    record = {"input":stamp,"status":"ready","artifact":output.name}
                except (ValueError,OSError,sqlite3.Error) as error:
                    record = {"input":stamp,"status":"unavailable","reason":str(error)}
                state[name] = {**record,"checked_at":utc_now()}
                atomic_write(progress,state)
        return state


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog",type=Path,default=ROOT.parent/"backend/data/apex.sqlite")
    parser.add_argument("--retry-failed",action="store_true")
    args=parser.parse_args()
    records=run(args.catalog,args.retry_failed)
    print({status:sum(r["status"]==status for r in records.values())
           for status in ("ready","unavailable")})
