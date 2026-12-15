from __future__ import annotations

"""
Generates reproducible historical coverage matrices, telemetry missingness reports,
real-data 14-check leakage verification, model provenance, audit readiness gates,
and docs/UNIFIED_BACKEND_AUDIT_REPORT.md.
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import polars as pl

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from apex.api.main import app
from apex.config import settings
from apex.contracts import INTEGRATION_CONTRACT_REGISTRY
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.models.features import build_overtake_dataset, is_codex_audit_race
from apex.models.leakage_audit_v3 import HoldoutAuditDB, audit_no_leakage
from scripts.conformance_runner import run_closed_form_reference_checks


def compute_historical_coverage_matrix(duck: DuckStore, sqlite: SQLiteStore) -> Dict[str, Any]:
    races = duck.query_df("SELECT season, round_number, race_name, circuit_id, total_laps, status FROM races ORDER BY season, round_number")
    res_counts = duck.query_df("SELECT season, round_number, COUNT(*) AS result_rows FROM session_results WHERE session_code='R' GROUP BY season, round_number")
    lap_counts = duck.query_df("SELECT season, round_number, COUNT(*) AS lap_rows, COUNT(DISTINCT driver_code) AS lap_drivers, SUM(CASE WHEN lap_time_ms IS NOT NULL THEN 1 ELSE 0 END) AS valid_lap_times, SUM(CASE WHEN sector1_ms IS NOT NULL THEN 1 ELSE 0 END) AS valid_sectors, SUM(CASE WHEN interval_s IS NOT NULL THEN 1 ELSE 0 END) AS valid_intervals, SUM(CASE WHEN compound IS NOT NULL AND compound != 'UNKNOWN' THEN 1 ELSE 0 END) AS valid_compounds FROM laps WHERE session_code='R' GROUP BY season, round_number")
    rc_counts = duck.query_df("SELECT season, round_number, COUNT(*) AS rc_rows FROM race_control WHERE session_code='R' GROUP BY season, round_number")
    wx_counts = duck.query_df("SELECT season, round_number, COUNT(*) AS wx_rows FROM weather WHERE session_code='R' GROUP BY season, round_number")
    ovt_counts = duck.query_df("SELECT season, round_number, COUNT(*) AS ovt_rows, SUM(CASE WHEN is_genuine_on_track THEN 1 ELSE 0 END) AS genuine_ovt FROM overtakes GROUP BY season, round_number")
    enc_counts = duck.query_df("SELECT season, round_number, COUNT(*) AS enc_rows FROM competitive_encounters GROUP BY season, round_number")

    merged = races.copy()
    for tbl in (res_counts, lap_counts, rc_counts, wx_counts, ovt_counts, enc_counts):
        if not tbl.empty:
            merged = merged.merge(tbl, on=["season", "round_number"], how="left")

    matrix_rows = []
    season_summary: Dict[int, Dict[str, Any]] = {}
    missingness_samples = []

    for _, row in merged.iterrows():
        s, r = int(row["season"]), int(row["round_number"])
        tpath = duck.telemetry_path(s, r, "R")
        tel_rows = 0
        nan_speed = None
        nan_xy = None
        nan_brake = None
        if tpath.exists():
            meta_q = pl.read_parquet(
                tpath,
                columns=["speed_kmh", "x", "y", "brake", "gear", "distance_m"],
            ).to_pandas()
            tel_rows = int(len(meta_q))
            if tel_rows > 0:
                nan_speed = round(float(meta_q["speed_kmh"].isna().mean() * 100.0), 2)
                nan_xy = round(float((meta_q["x"].isna() | meta_q["y"].isna()).mean() * 100.0), 2)
                nan_brake = round(float(meta_q["brake"].isna().mean() * 100.0), 2)
                missingness_samples.append({
                    "season": s, "round_number": r, "rows": tel_rows,
                    "speed_nan_pct": nan_speed, "xy_nan_pct": nan_xy,
                    "brake_nan_pct": nan_brake, "gear_nan_pct": round(float(meta_q["gear"].isna().mean() * 100.0), 2),
                    "dist_nan_pct": round(float(meta_q["distance_m"].isna().mean() * 100.0), 2),
                })

        lap_n = int(row["lap_rows"]) if pd.notna(row.get("lap_rows")) else 0
        res_n = int(row["result_rows"]) if pd.notna(row.get("result_rows")) else 0
        rc_n = int(row["rc_rows"]) if pd.notna(row.get("rc_rows")) else 0
        wx_n = int(row["wx_rows"]) if pd.notna(row.get("wx_rows")) else 0
        ovt_n = int(row["ovt_rows"]) if pd.notna(row.get("ovt_rows")) else 0
        enc_n = int(row["enc_rows"]) if pd.notna(row.get("enc_rows")) else 0
        rec = {
            "season": s,
            "round_number": r,
            "race_name": str(row["race_name"]),
            "circuit_id": str(row["circuit_id"]),
            "scheduled_total_laps": int(row["total_laps"]) if pd.notna(row.get("total_laps")) else None,
            "is_codex_holdout": is_codex_audit_race(s, r),
            "results": res_n,
            "laps": lap_n,
            "telemetry_rows": tel_rows,
            "race_control": rc_n,
            "weather": wx_n,
            "overtakes": ovt_n,
            "encounters": enc_n,
            "valid_intervals_pct": round(float(row["valid_intervals"] / lap_n * 100.0), 1) if lap_n > 0 and pd.notna(row.get("valid_intervals")) else 0.0,
            "valid_compounds_pct": round(float(row["valid_compounds"] / lap_n * 100.0), 1) if lap_n > 0 and pd.notna(row.get("valid_compounds")) else 0.0,
            "tel_speed_nan_pct": nan_speed,
        }
        matrix_rows.append(rec)

        ss = season_summary.setdefault(s, {
            "races": 0, "results_races": 0, "lap_races": 0, "telemetry_races": 0,
            "rc_races": 0, "wx_races": 0, "total_laps": 0, "total_telemetry_rows": 0,
            "holdout_races": 0,
        })
        ss["races"] += 1
        if res_n > 0: ss["results_races"] += 1
        if lap_n > 0: ss["lap_races"] += 1
        if tel_rows > 0: ss["telemetry_races"] += 1
        if rc_n > 0: ss["rc_races"] += 1
        if wx_n > 0: ss["wx_races"] += 1
        if rec["is_codex_holdout"]: ss["holdout_races"] += 1
        ss["total_laps"] += lap_n
        ss["total_telemetry_rows"] += tel_rows

    return {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "season_summary": season_summary,
        "telemetry_missingness_per_race": missingness_samples,
        "races_matrix": matrix_rows,
    }


def run_real_data_14check_leakage(duck: DuckStore, scratch_dir: Path) -> Dict[str, Any]:
    laps = duck.query_df("SELECT season, round_number, driver_code, lap_number, position, lap_time_ms, lap_start_time_s, interval_s, compound, tyre_life, is_pit_in_lap, is_pit_out_lap, track_status FROM laps WHERE session_code='R'")
    res = duck.query_df("SELECT season, round_number, driver_code, grid_position, position FROM session_results WHERE session_code='R'")
    races = duck.query_df("SELECT season, round_number, circuit_id, total_laps FROM races")
    ovt = build_overtake_dataset(laps, res, races)
    if ovt.empty:
        return {"passed": False, "reason": "Empty overtake dataset"}
    ovt = ovt.copy()
    ovt["attacker_id"] = ovt["attacker"].astype(str)
    ovt["defender_id"] = ovt["defender"].astype(str)
    ovt["race_chronological_order"] = ovt["season"].astype(int) * 100 + ovt["round_number"].astype(int)
    ovt["forecast_ts_s"] = ovt["lap_number"].astype(float) * 90.0
    ovt["outcome_ts_s"] = ovt["forecast_ts_s"] + np.maximum(1.0, ovt["event_horizon"].astype(float)) * 90.0
    ovt["feature_computed_at_ts"] = ovt["forecast_ts_s"]
    ovt["laps_remaining"] = ovt["scheduled_total_laps"].astype(int) - ovt["lap_number"].astype(int)
    ovt["lap_progress_ratio"] = ovt["race_progress_pct"]

    # Export canonical CSV so standalone conformance_runner --encounters-csv validates real historical corpus
    csv_export = pd.DataFrame({
        "session_id": ovt["race_key"],
        "race_chronological_order": ovt["race_chronological_order"],
        "forecast_ts_s": ovt["forecast_ts_s"],
        "outcome_ts_s": ovt["outcome_ts_s"],
        "outcome_converted": ovt["target_overtake_3laps"].astype(int),
        "scheduled_total_laps": ovt["scheduled_total_laps"].astype(int),
        "actual_completed_laps": ovt["actual_completed_laps"].astype(int),
        "lap_number": ovt["lap_number"].astype(int),
        "provenance": ovt["provenance"],
        "feature_computed_at_ts": ovt["feature_computed_at_ts"],
        "gap_s": ovt["interval_s"],
        "closing_rate_mps": ovt["closing_rate_s"],
        "tyre_age_delta": ovt["tyre_age_delta"],
        "relative_pace_delta_s": ovt["pace_delta_last_lap_s"],
        "overtaking_aid_eligible": ovt["drs_eligible"],
        "lap_progress_ratio": ovt["lap_progress_ratio"],
        "attacker_id": ovt["attacker_id"],
        "defender_id": ovt["defender_id"],
    })
    csv_out_path = scratch_dir / "real_encounters_audit.csv"
    csv_export.to_csv(csv_out_path, index=False)
    from scripts.conformance_runner import audit_real_encounters_csv
    csv_audit_res = audit_real_encounters_csv(str(csv_out_path))

    dev_mask = ~np.array([is_codex_audit_race(int(s), int(r)) for s, r in zip(ovt["season"], ovt["round_number"])])
    dev_keys = ovt.loc[dev_mask, ["season", "round_number", "race_key"]].drop_duplicates().sort_values(["season", "round_number"])["race_key"].tolist()
    audit_keys = ovt.loc[~dev_mask, "race_key"].unique().tolist()
    n = len(dev_keys)
    i1, i2, i3 = int(n * 0.55), int(n * 0.72), int(n * 0.85)
    tr_k, va_k, cal_k = set(dev_keys[:i1]), set(dev_keys[i1:i2]), set(dev_keys[i2:i3])
    te_k = set(audit_keys) if audit_keys else set(dev_keys[i3:])

    tr_idx = np.where(ovt["race_key"].isin(tr_k))[0]
    va_idx = np.where(ovt["race_key"].isin(va_k))[0]
    cal_idx = np.where(ovt["race_key"].isin(cal_k))[0]
    te_idx = np.where(ovt["race_key"].isin(te_k))[0]

    hdb = HoldoutAuditDB(scratch_dir / "temp_holdout_audit_check.db")
    rep = audit_no_leakage(
        ovt,
        ["interval_s", "prev_interval_s", "closing_rate_s", "pace_delta_last_lap_s", "tyre_age_delta", "laps_remaining", "lap_progress_ratio"],
        "forecast_ts_s",
        "outcome_ts_s",
        "race_key",
        tr_idx,
        va_idx,
        te_idx,
        target_col="target_overtake_3laps",
        cal_idx=cal_idx,
        expected_provenance="OBSERVED",
        eligibility_filter_tags=["causal_lap_t_only_right_censored"],
        holdout_guard_db=hdb,
        task_name="real_historical_overtake_audit",
        model_version_id="ovt-audit-check",
        strict_require_all_14=True,
        raise_on_failure=False,
    )
    return {
        "passed": rep["passed"],
        "strict_all_verified": rep["strict_all_verified"],
        "counts": rep["counts"],
        "checks": rep["checks"],
        "rows_audited": int(len(ovt)),
        "dev_races": len(dev_keys),
        "holdout_races": len(te_k),
        "conformance_csv_audit_status": csv_audit_res.get("status"),
        "conformance_csv_passed": csv_audit_res.get("passed"),
    }


def main() -> None:
    import tempfile

    duck = DuckStore()
    sqlite = SQLiteStore()

    cov = compute_historical_coverage_matrix(duck, sqlite)
    with tempfile.TemporaryDirectory() as td:
        leak_14 = run_real_data_14check_leakage(duck, Path(td))

    ref_math = run_closed_form_reference_checks()
    models = sqlite.list_models()
    studies = sqlite.list_research_findings()

    holdout_p = settings.apex_registry_dir / "codex_audit_holdout.json"
    holdout = json.loads(holdout_p.read_text(encoding="utf-8")) if holdout_p.exists() else {}

    report_json = {
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "season_summary": cov["season_summary"],
        "telemetry_missingness_summary": {
            "telemetry_races_measured": len(cov["telemetry_missingness_per_race"]),
            "mean_speed_nan_pct": round(float(np.mean([x["speed_nan_pct"] for x in cov["telemetry_missingness_per_race"]])), 3) if cov["telemetry_missingness_per_race"] else None,
            "mean_xy_nan_pct": round(float(np.mean([x["xy_nan_pct"] for x in cov["telemetry_missingness_per_race"]])), 3) if cov["telemetry_missingness_per_race"] else None,
            "mean_brake_nan_pct": round(float(np.mean([x["brake_nan_pct"] for x in cov["telemetry_missingness_per_race"]])), 3) if cov["telemetry_missingness_per_race"] else None,
            "per_race": cov["telemetry_missingness_per_race"],
        },
        "leakage_audit_14_real_data": leak_14,
        "closed_form_math_checks": ref_math,
        "holdout_integrity": holdout,
        "trained_models": models,
        "research_findings_count": len(studies),
        "research_findings": [{"finding_id": s["finding_id"], "status": s["validation_status"], "n": s["sample_size"], "q_bh": s.get("uncertainty", {}).get("q_value_bh")} for s in studies],
        "api_contracts": {
            "schema_version": INTEGRATION_CONTRACT_REGISTRY["schema_version"],
            "domains": INTEGRATION_CONTRACT_REGISTRY["domains"],
            "openapi_path_count": len(app.openapi().get("paths", {})),
        },
    }

    (settings.apex_registry_dir / "historical_coverage_report.json").write_text(
        json.dumps({"season_summary": cov["season_summary"], "races_matrix": cov["races_matrix"]}, indent=2),
        encoding="utf-8",
    )
    (settings.apex_registry_dir / "audit_diagnostics_report.json").write_text(
        json.dumps(report_json, indent=2),
        encoding="utf-8",
    )

    print(json.dumps({
        "seasons": cov["season_summary"],
        "telemetry_races": len(cov["telemetry_missingness_per_race"]),
        "leakage_14_passed": leak_14.get("passed"),
        "leakage_14_counts": leak_14.get("counts"),
        "math_checks_all_passed": all(ref_math.values()),
        "models_count": len(models),
        "openapi_paths": report_json["api_contracts"]["openapi_path_count"],
    }, indent=2))


if __name__ == "__main__":
    main()
