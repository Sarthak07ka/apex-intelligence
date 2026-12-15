"""Finalize a reviewable backend checkpoint after the resumable acquisition pipeline exits.

No final audit-holdout data is queried by the prediction exporter. All outputs are
explicitly development validation; independent release approval remains separate.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import zipfile
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
DATA = ROOT / 'data'
REGISTRY = ROOT / 'registry'


def run(*args: str, log: Path | None = None) -> str:
    p = subprocess.run(args, cwd=ROOT, text=True, capture_output=True)
    if log:
        log.write_text(p.stdout + p.stderr, encoding='utf-8')
    if p.returncode:
        raise RuntimeError(f'{args[0]} exited {p.returncode}; see {log or "captured output"}: {(p.stderr or p.stdout)[-400:]}')
    return p.stdout


def wait_pipeline(pid: int) -> None:
    while pid > 0:
        p = subprocess.run(['ps', '-p', str(pid), '-o', 'command='], capture_output=True, text=True)
        if p.returncode or 'takeover_pipeline.py' not in p.stdout:
            return
        time.sleep(60)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument('--wait-pid', type=int, default=0)
    ap.add_argument('--push', action='store_true')
    args = ap.parse_args()
    wait_pipeline(args.wait_pid)
    receipt_path=DATA/'release_candidate_receipt.json'
    archive=DATA/'APEX_BACKEND_RELEASE_CANDIDATE.zip'
    if receipt_path.exists() and archive.exists():
        receipt=json.loads(receipt_path.read_text())
        if receipt.get('status')=='REVIEW_READY_NOT_APPROVED' and hashlib.sha256(archive.read_bytes()).hexdigest()==receipt.get('archive_sha256'):
            print(json.dumps({'status':'ALREADY_FINALIZED','commit':receipt.get('commit'),'archive':str(archive)}))
            return
    state = json.loads((DATA/'takeover_pipeline_state.json').read_text())
    required = ['acquire_2025','acquire_2026','process','coverage_and_integrity','regression']
    unfinished = {k:state.get('steps',{}).get(k,{}).get('status','not_started') for k in required if state.get('steps',{}).get(k,{}).get('status')!='complete'}
    if unfinished:
        (DATA/'release_candidate_blocker.json').write_text(json.dumps({'status':'BLOCKED_INCOMPLETE_PIPELINE','steps':unfinished},indent=2))
        raise RuntimeError(f'Acquisition pipeline incomplete: {unfinished}')
    run(sys.executable,'backend/scripts/export_development_predictions.py',log=DATA/'release_prediction_export.log')
    coverage=json.loads((REGISTRY/'historical_coverage_report.json').read_text())
    models=json.loads((DATA/'development_validation/summary.json').read_text())['models']
    regression=(DATA/'takeover_logs/regression.log').read_text()
    matches=re.findall(r'(\d+) passed(?:, (\d+) warnings)?',regression)
    if not matches:
        raise RuntimeError('Final regression pass count missing from pipeline log')
    benchmark=json.loads(run(sys.executable,'backend/scripts/benchmark_perf.py',log=DATA/'release_benchmark.log'))
    import duckdb
    from pyarrow.parquet import ParquetFile
    files=list((DATA/'parquet/telemetry').glob('season=*/round=*/R.parquet'))
    rows_by_season={str(y):0 for y in range(2022,2027)}
    races_by_season={str(y):0 for y in range(2022,2027)}
    for f in files:
        year=f.parts[-3].split('=')[1]
        rows_by_season[year]+=ParquetFile(f).metadata.num_rows
        races_by_season[year]+=1
    for year, observed in races_by_season.items():
        expected=int(coverage['season_summary'][year]['telemetry_races'])
        expected_rows=int(coverage['season_summary'][year]['total_telemetry_rows'])
        if observed != expected or rows_by_season[year] != expected_rows:
            raise RuntimeError(f'Telemetry coverage mismatch for {year}: files={observed}/{expected}, rows={rows_by_season[year]}/{expected_rows}')
    c=duckdb.connect(str(DATA/'apex_analytical.duckdb'),read_only=True)
    try:
        db_integrity={'races':c.execute('SELECT COUNT(*) FROM races').fetchone()[0],
            'laps':c.execute("SELECT COUNT(*) FROM laps WHERE session_code='R'").fetchone()[0],
            'results':c.execute("SELECT COUNT(*) FROM session_results WHERE session_code='R'").fetchone()[0]}
    finally:c.close()
    import sqlite3
    with sqlite3.connect(str(DATA/'apex_ops.db')) as s:
        sqlite_integrity=s.execute('PRAGMA integrity_check').fetchone()[0]
    if sqlite_integrity!='ok':raise RuntimeError(f'SQLite integrity check failed: {sqlite_integrity}')
    diagnostics=json.loads((REGISTRY/'audit_diagnostics_report.json').read_text())
    from apex.api.main import app
    openapi=app.openapi()
    report={'generated_at_utc':datetime.now(timezone.utc).isoformat(),
        'checkpoint_kind':'BACKEND_RELEASE_CANDIDATE_FOR_INDEPENDENT_REVIEW',
        'independent_approval':'NOT_GRANTED','final_audit_holdout':'SEALED_NOT_QUERIED_BY_DEVELOPMENT_EXPORT',
        'historical_coverage':coverage['season_summary'],
        'telemetry_parquet_races_by_season':races_by_season,'telemetry_parquet_rows_by_season':rows_by_season,
        'analytical_db_counts':db_integrity,'sqlite_integrity':sqlite_integrity,
        'telemetry_missingness':{k:v for k,v in diagnostics['telemetry_missingness_summary'].items() if k!='per_race'},
        'model_validation':{k:{'recommended_state':v.get('recommended_state',v.get('status')),'test_rows':v['test_rows'],'test_races':v['test_races'],'baseline_comparisons':v.get('baseline_comparisons',v.get('race_clustered_comparison')),'calibration':v.get('calibration',{'ece_model':v.get('ece_model'),'ece_baseline':v.get('ece_baseline')})} for k,v in models.items()},
        'validation_scope':models and 'Development 2025 R12-R22 only; independent final holdout untouched',
        'regression':{'passed':int(matches[-1][0]),'warnings':int(matches[-1][1] or 0)},
        'openapi_path_count':len(openapi.get('paths',{})),'api_benchmark_ms':benchmark,
        'limitations':['Gemini frozen independent criteria directly applied only to next-lap family; single-target overtake and top-10 outputs have no matching frozen schema.','No independent final-holdout review or operational predictive approval.','Provider provenance verified by local ingestion records, not independent FIA adjudication of each event.'],
        'pipeline_state':{k:state['steps'][k]['status'] for k in required}}
    with sqlite3.connect(str(DATA/'development_validation/holdout_exposure.sqlite')) as ledger:
        report['development_holdout_exposures']=ledger.execute('SELECT COUNT(*) FROM holdout_touch_ledger').fetchone()[0]
    with sqlite3.connect(str(DATA/'development_validation/promotion_registry.sqlite')) as registry_db:
        prior=registry_db.execute("SELECT promotion_state, report_json FROM model_validation_registry WHERE model_id='dev-lap-hgb-v1' ORDER BY rowid").fetchall()
    clean=[(state,json.loads(payload)) for state,payload in prior if not any(d['defect_id']=='ADV-02D' for d in json.loads(payload)['defects'])]
    if clean:
        report['model_validation']['next_lap_time']['last_pre_reuse_state']=clean[-1][0]
    if report['development_holdout_exposures']>3:
        report['limitations'].append('Release automation repeated the development evaluation beyond the persistent three-touch cap; latest validation is FAILED_VALIDATION by ADV-02D. Earlier pre-cap next-lap assessment was RESEARCH_ONLY. Ledger retained; no holdout reset.')
    report['automation_incident']='launchctl submit restarted the finalizer repeatedly, creating redundant checkpoint commits; service removed and finalizer made idempotent.'
    out=REGISTRY/'backend_release_candidate.json'
    out.write_text(json.dumps(report,indent=2,default=str)+'\n')
    completion_path=REGISTRY/'backend_takeover_completion.json'
    completion=json.loads(completion_path.read_text())
    completion['updated_at_utc']=report['generated_at_utc']
    completion['completed'].append('Final acquisition, analytical processing, telemetry integrity, regression completed; review package generation queued')
    completion['pending']=['Independent review of sealed final holdout and release approval']
    completion['historical_coverage']={'final':coverage['season_summary'],'telemetry_races_by_season':races_by_season,'telemetry_rows_by_season':rows_by_season,'telemetry_missingness':report['telemetry_missingness']}
    completion['tests']['final_backend_pytest']=f"{report['regression']['passed']} passed"
    completion['model_validation_status']={k:{'state':v['recommended_state'],'development_test_rows':v['test_rows'],'development_test_races':v['test_races']} for k,v in report['model_validation'].items()}
    completion['active_background_jobs']=[]
    completion['blockers']=report['limitations']
    completion_path.write_text(json.dumps(completion,indent=2,default=str)+'\n')
    if args.push:
        branch=run('git','branch','--show-current').strip()
        if branch!='backend/development':raise RuntimeError(f'Wrong branch: {branch}')
        run('git','add','registry/backend_release_candidate.json','registry/backend_takeover_completion.json','registry/historical_coverage_report.json')
        run('git','diff','--cached','--check')
        run('git','commit','-m','Record final backend development validation and coverage')
        run('git','push','origin','backend/development')
    report['source_commit']=run('git','rev-parse','HEAD').strip()
    names=run('git','ls-files','backend','docs','registry','scripts','README.md','pytest.ini').splitlines()
    with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED,compresslevel=9) as z:
        for name in names:
            p=ROOT/name
            if p.is_file() and not p.suffix in {'.sqlite','.db','.pkl','.parquet'}:
                z.write(p,name)
        z.writestr('RELEASE_CANDIDATE_STATUS.json',json.dumps(report,indent=2,default=str))
    with zipfile.ZipFile(archive) as z:
        bad=z.testzip()
        if bad:raise RuntimeError(f'ZIP integrity failure: {bad}')
    receipt={'status':'REVIEW_READY_NOT_APPROVED','commit':report['source_commit'],'archive':str(archive),'archive_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'telemetry_races':sum(races_by_season.values()),'models':{k:v['recommended_state'] for k,v in report['model_validation'].items()}}
    receipt_path.write_text(json.dumps(receipt,indent=2)+'\n')
    print(json.dumps(receipt,default=str))

if __name__=='__main__':
    raise SystemExit(main())
