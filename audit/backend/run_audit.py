"""Run isolated adversarial suites. No active backend writes."""
import json,os,subprocess,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
scripts=["test_adversarial.py","interface/test_contracts.py","interface/test_state_semantics.py",
         "ops/test_ops.py","science/test_science.py","temporal/test_temporal.py",
         "proposed_corrections/test_guards.py"]
logs=ROOT/"logs";logs.mkdir(exist_ok=True)
results=[]
for name in scripts:
 env={**os.environ,"PYTHONDONTWRITEBYTECODE":"1"}
 run=subprocess.run([sys.executable,str(ROOT/name)],cwd=ROOT,env=env,capture_output=True,text=True)
 log=logs/(name.replace("/","_")+".log")
 log.write_text(run.stdout+run.stderr)
 results.append(dict(suite=name,exit_code=run.returncode,log=str(log.relative_to(ROOT))))
(ROOT/"EXECUTION_SUMMARY.json").write_text(json.dumps(results,indent=2)+"\n")
print(json.dumps(results,indent=2))
raise SystemExit(any(r["exit_code"] for r in results))
