"""Build race-grouped development predictions; never reads sealed 2025 R23+ or 2026.

Outputs stay in ignored data/development_validation. The independent final audit set is not queried.
"""
from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from apex.config import settings
from apex.models.features import (LAPTIME_FEATURE_COLS, OVERTAKE_FEATURE_COLS, OUTCOME_FEATURE_COLS,
    build_laptime_dataset, build_overtake_dataset, build_outcome_dataset, is_codex_audit_race)
from apex.validation.metrics_and_stats import paired_race_clustered_comparison, weighted_expected_calibration_error
from apex.validation.historical_splits import HoldoutIsolationLedger
from apex.validation.model_evaluators import validate_model_predictions
from apex.validation.promotion_registry import ModelPromotionRegistry
from apex.validation.schemas import build_observed_data_attestation, FROZEN_CRITERIA_SHA256

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / 'data' / 'development_validation'


def split(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    assert not any(is_codex_audit_race(int(s), int(r)) for s, r in df[['season', 'round_number']].drop_duplicates().itertuples(index=False, name=None))
    tr = df[df.season <= 2024].copy()
    cal = df[(df.season == 2025) & (df.round_number <= 11)].copy()
    te = df[(df.season == 2025) & (df.round_number.between(12, 22))].copy()
    for part in (tr, cal, te):
        if part.empty or part.race_key.nunique() < 5:
            raise RuntimeError('Insufficient chronological race-grouped development partition')
    return tr, cal, te


def row_digest(df: pd.DataFrame) -> str:
    return hashlib.sha256(pd.util.hash_pandas_object(df, index=False).values.tobytes()).hexdigest()


def binary_export(label: str, data: pd.DataFrame, cols: list[str], target: str, baseline: str) -> dict:
    tr, cal, te = split(data)
    xtr, xte = tr[cols].to_numpy(float), te[cols].to_numpy(float)
    ytr, yte = tr[target].to_numpy(int), te[target].to_numpy(int)
    if len(np.unique(ytr)) != 2:
        raise RuntimeError(f'{label}: training target has one class')
    model = make_pipeline(SimpleImputer(strategy='median', add_indicator=True), StandardScaler(), LogisticRegression(max_iter=500, C=0.5, random_state=42))
    model.fit(xtr, ytr)
    pred = model.predict_proba(xte)[:, 1]
    base = np.full(len(te), float(np.mean(ytr))) if baseline == 'rate' else 1/(1+np.exp((te.current_position.to_numpy(float)-10.5)*0.8))
    obs = te[['season','round_number','race_key','lap_number']].copy()
    obs['y_true'], obs['p_model'], obs['p_baseline'] = yte, pred, base
    path = OUT / f'{label}_development_predictions.csv'; obs.to_csv(path,index=False)
    race = te.race_key.to_numpy(str)
    cmp = paired_race_clustered_comparison(race,(yte-pred)**2,(yte-base)**2)
    return {'model_family':label,'status':'RESEARCH_ONLY','reason':'No matching frozen Gemini acceptance schema for this single-target predictor; development split only.','train_races':tr.race_key.nunique(),'cal_races':cal.race_key.nunique(),'test_races':te.race_key.nunique(),'test_rows':len(te),'brier_model':round(float(np.mean((yte-pred)**2)),6),'brier_baseline':round(float(np.mean((yte-base)**2)),6),'ece_model':weighted_expected_calibration_error(yte,pred),'ece_baseline':weighted_expected_calibration_error(yte,base),'race_clustered_comparison':cmp,'export_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}


def lap_export(data: pd.DataFrame) -> dict:
    tr, cal, te = split(data)
    xtr,xcal,xte=(p[LAPTIME_FEATURE_COLS].to_numpy(float) for p in (tr,cal,te))
    ytr,ycal,yte=(p.target_next_lap_ms.to_numpy(float) for p in (tr,cal,te))
    prevtr,prevcal,prevte=(p.prev_lap_ms.to_numpy(float) for p in (tr,cal,te))
    model=HistGradientBoostingRegressor(loss='absolute_error',max_iter=180,learning_rate=0.04,max_leaf_nodes=15,min_samples_leaf=25,l2_regularization=2.0,random_state=42)
    model.fit(xtr,ytr-prevtr)
    pcal=prevcal+model.predict(xcal);pte=prevte+model.predict(xte)
    q=float(np.quantile(np.abs(ycal-pcal),0.90,method='higher'))
    # Train-only fuel trend and linear baseline; no calibration/test outcomes enter fitting.
    fuel=LinearRegression().fit(tr[['race_progress_pct']].to_numpy(float),ytr-prevtr)
    base_p=prevte+fuel.predict(te[['race_progress_pct']].to_numpy(float))
    ols=make_pipeline(SimpleImputer(strategy='median'),StandardScaler(),LinearRegression())
    ols.fit(tr[['prev_lap_ms','race_progress_pct','tyre_life']].to_numpy(float),ytr)
    base_o=ols.predict(te[['prev_lap_ms','race_progress_pct','tyre_life']].to_numpy(float))
    out=te[['season','round_number','race_key','lap_number','driver_code']].copy()
    out['race_id']=te.race_key.to_numpy(str)
    out['circuit_id']=te.circuit_id.to_numpy(str)
    out['forecast_ts_s']=te.lap_number.to_numpy(float)
    out['outcome_ts_s']=out['forecast_ts_s']+1.0
    out['feature_computed_at_ts']=out['forecast_ts_s']
    out['y_lap_time_s']=yte/1000;out['pred_lap_time_s']=pte/1000
    out['pi90_low_s']=(pte-q)/1000;out['pi90_high_s']=(pte+q)/1000
    out['base_persistence_s']=base_p/1000;out['base_ols_s']=base_o/1000
    out['provenance']='OBSERVED'
    out['race_chronological_order']=te.season.to_numpy(int)*100+te.round_number.to_numpy(int)
    out=out.reset_index(drop=True)
    path=OUT/'next_lap_time_development_predictions.csv';out.to_csv(path,index=False)
    # Source verification is limited to local ingestion records and cross-source race metadata.
    source_ok=bool((te.source.astype(str).str.lower()=='openf1').all())
    metadata={'observed_data_attestation':build_observed_data_attestation(out,'OPENF1',datetime.now(timezone.utc).isoformat(),source_manifest_ref='local DuckDB laps source=openf1; Jolpica race metadata',independent_source_verified=source_ok),
              'train_races':sorted(tr.race_key.astype(str).unique().tolist()),'cal_races':sorted(cal.race_key.astype(str).unique().tolist()),'feature_cols':LAPTIME_FEATURE_COLS,'filter_tags':['causal_lap_t'],'development_only':True}
    # CSV roundtrip is the exact artifact independently validated by the CLI.
    out=pd.read_csv(path)
    metadata['observed_data_attestation']=build_observed_data_attestation(out,'OPENF1',datetime.now(timezone.utc).isoformat(),source_manifest_ref='local DuckDB laps source=openf1; Jolpica race metadata',independent_source_verified=source_ok)
    (OUT/'next_lap_time_metadata.json').write_text(json.dumps(metadata,indent=2))
    ledger=HoldoutIsolationLedger(OUT/'holdout_exposure.sqlite')
    report=validate_model_predictions('next_lap_time',out,'dev-lap-hgb-v1','1.0','OBSERVED',metadata=metadata,holdout_ledger=ledger)
    receipt=ModelPromotionRegistry(OUT/'promotion_registry.sqlite').register_report(report)
    (OUT/'next_lap_time_validation.json').write_text(json.dumps(report.to_dict(),indent=2))
    return {'model_family':'next_lap_time','frozen_criteria_sha256':FROZEN_CRITERIA_SHA256,'recommended_state':report.recommended_state,'release_state':'RESEARCH_ONLY_PENDING_FINAL_INDEPENDENT_AUDIT','defects':report.defects,'gate_checks':report.gate_checks,'train_races':tr.race_key.nunique(),'cal_races':cal.race_key.nunique(),'test_races':te.race_key.nunique(),'test_rows':len(te),'metrics':report.metrics,'baseline_comparisons':report.baseline_comparisons,'calibration':report.calibration,'registry_receipt':receipt,'export_sha256':hashlib.sha256(path.read_bytes()).hexdigest()}


def main() -> None:
    OUT.mkdir(parents=True,exist_ok=True)
    c=duckdb.connect(str(settings.duckdb_path),read_only=True)
    try:
        filt='season <= 2024 OR (season = 2025 AND round_number <= 22)'
        laps=c.execute(f"SELECT * FROM laps WHERE session_code='R' AND ({filt})").df()
        results=c.execute(f"SELECT * FROM session_results WHERE session_code='R' AND ({filt})").df()
        races=c.execute(f"SELECT * FROM races WHERE ({filt})").df()
    finally:c.close()
    if any(x.empty for x in (laps,results,races)):raise RuntimeError('Missing observed development inputs')
    input_hashes={'laps':row_digest(laps),'results':row_digest(results),'races':row_digest(races)}
    previous_path=OUT/'summary.json'
    if previous_path.exists():
        previous=json.loads(previous_path.read_text())
        if previous.get('input_sha256')==input_hashes:
            print(json.dumps({'status':'unchanged_inputs','recommended_states':{k:v.get('recommended_state') or v.get('status') for k,v in previous['models'].items()}}))
            return
        ledger_path=OUT/'holdout_exposure.sqlite'
        if ledger_path.exists():
            import sqlite3
            with sqlite3.connect(str(ledger_path)) as ledger:
                touches=ledger.execute('SELECT COUNT(*) FROM holdout_touch_ledger').fetchone()[0]
            if touches>=3:
                raise RuntimeError('Development holdout touch cap exhausted; changed inputs require a new preregistered evaluation set')
    lap=build_laptime_dataset(laps,races,mode='unconditional')
    ovt=build_overtake_dataset(laps,results,races)
    outcome=build_outcome_dataset(laps,results,races)
    # Add authoritative circuit IDs; no lookup on the sealed final holdout.
    circuits=races[['season','round_number','circuit_id']].drop_duplicates()
    lap=lap.merge(circuits,on=['season','round_number'],how='left',suffixes=('','_race'))
    summary={'generated_at_utc':datetime.now(timezone.utc).isoformat(),'data_scope':'Development only: 2022-2024 train, 2025 R01-R11 calibration, 2025 R12-R22 test; 2025 R23+ and all 2026 never queried','input_rows':{'laps':len(laps),'results':len(results),'races':len(races)},'input_sha256':input_hashes,'models':{}}
    summary['models']['next_lap_time']=lap_export(lap)
    summary['models']['overtake_3laps']=binary_export('overtake_3laps',ovt,OVERTAKE_FEATURE_COLS,'target_overtake_3laps','rate')
    summary['models']['top10_finish']=binary_export('top10_finish',outcome,OUTCOME_FEATURE_COLS,'target_top10','position')
    (OUT/'summary.json').write_text(json.dumps(summary,indent=2,default=str))
    print(json.dumps({'test_rows':{k:v['test_rows'] for k,v in summary['models'].items()},'recommended_states':{k:v.get('recommended_state') or v.get('status') for k,v in summary['models'].items()}},default=str))

if __name__=='__main__':main()
