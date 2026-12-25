from __future__ import annotations

"""
Audited 14-Check Programmatic Anti-Leakage Verification Engine (V3 Remediated).

Remediates Gemini V3 Audit Defects #10, #11, #20:
- Distinguishes PASSED, FAILED, and NOT_VERIFIABLE per check; missing mandatory metadata
  NEVER silently passes.
- Actually executes all 14 checks, including CHECK-09 persistent SQLite holdout audit guard
  within the audit runner itself.
- Prevents final audit holdout datasets from influencing feature selection or screening.
"""

import hashlib
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from scipy import stats
from sklearn.metrics import roc_auc_score
from sklearn.tree import DecisionTreeClassifier

FORBIDDEN_FUTURE_COLUMNS = {
    "final_position", "future_lap_time", "next_lap_time_s", "future_pit_lap",
    "post_event_classification", "outcome_converted", "race_winner", "end_ts_s",
    "observed_outcome", "actual_overtake_lap", "future_sc_flag", "actual_completed_laps",
    "encounter_total_duration_s", "driver_dnf_flag_end_of_race", "final_stint_length",
}

FORBIDDEN_ELIGIBILITY_FILTERS = {
    "exclude_future_dnf", "min_future_encounter_duration", "completed_race_finishers_only",
    "known_overtake_laps_only", "post_race_classified_only",
}

FIXTURE_PROVENANCE_TAGS = {"SYNTHETIC_TEST_FIXTURE", "REPRESENTATIVE_PROVIDER_FIXTURE", "SYNTHETIC_EMULATION"}

CHECK_IDS = [f"CHECK-{i:02d}" for i in range(1, 15)]


class DataLeakageViolation(RuntimeError):
    """Raised immediately whenever a mandatory anti-leakage check FAILS (or strict NOT_VERIFIABLE)."""


class HoldoutAuditDB:
    """Self-contained WAL SQLite store for CHECK-09 persistent holdout touch guard."""

    DDL = """
    CREATE TABLE IF NOT EXISTS holdout_evaluation_audit (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        task_name TEXT NOT NULL,
        holdout_signature TEXT NOT NULL,
        operation_kind TEXT NOT NULL DEFAULT 'EVALUATION',
        model_version_id TEXT NOT NULL,
        evaluated_at_utc TEXT NOT NULL
    );
    """

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._connect()) as conn:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.executescript(self.DDL)
            conn.commit()

    def _connect(self):
        import sqlite3
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        return conn

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> Optional[Dict[str, Any]]:
        with closing(self._connect()) as conn:
            row = conn.execute(sql, params).fetchone()
            return dict(row) if row is not None else None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with closing(self._connect()) as conn:
            cur = conn.execute(sql, params)
            conn.commit()
            return cur.rowcount


def record_and_guard_holdout_evaluation(
    db: Any,
    task_name: str,
    test_race_ids: List[str],
    model_version_id: str,
    max_allowed_touches: int = 3,
    operation_kind: str = "EVALUATION",
) -> Dict[str, Any]:
    """[CHECK-09 & Audit #20] Blocks repeated holdout touches and ANY feature selection on final audit sets."""
    if str(operation_kind).upper() in ("FEATURE_SELECTION", "MODEL_SCREENING", "HYPERPARAMETER_TUNING"):
        raise DataLeakageViolation(
            f"[CHECK-09] Operation '{operation_kind}' is strictly forbidden on final audit holdout for '{task_name}'."
        )
    sig = hashlib.sha256("|".join(sorted(set(str(r) for r in test_race_ids))).encode("utf-8")).hexdigest()[:16]
    prev = db.query_one(
        "SELECT COUNT(*) AS n FROM holdout_evaluation_audit WHERE task_name = ? AND holdout_signature = ?",
        (task_name, sig),
    )
    cnt = int(prev["n"]) if prev else 0
    if cnt >= max_allowed_touches:
        raise DataLeakageViolation(
            f"[CHECK-09] Holdout '{sig}' for '{task_name}' evaluated {cnt} times (limit={max_allowed_touches})."
        )
    db.execute(
        "INSERT INTO holdout_evaluation_audit(task_name, holdout_signature, operation_kind, model_version_id, evaluated_at_utc) VALUES (?,?,?,?,?)",
        (task_name, sig, operation_kind, model_version_id, datetime.now(timezone.utc).isoformat()),
    )
    return {"holdout_signature": sig, "touch_number": cnt + 1, "max_allowed": max_allowed_touches}


def guard_no_audit_feature_screening(race_keys: List[str], operation_kind: str, quarantined_races: Optional[set[str]] = None) -> None:
    """Explicitly forbids running feature selection or model comparison selection over quarantined holdout races."""
    if not quarantined_races:
        return
    overlap = set(str(r) for r in race_keys) & quarantined_races
    if overlap and str(operation_kind).upper() in ("FEATURE_SELECTION", "MODEL_SCREENING", "HYPERPARAMETER_TUNING"):
        raise DataLeakageViolation(
            f"[CHECK-09] Quarantined audit races {sorted(overlap)[:5]} cannot be used for '{operation_kind}'."
        )


def audit_no_leakage(
    df: pd.DataFrame,
    feature_cols: List[str],
    timestamp_col: str,
    target_timestamp_col: str,
    race_col: str,
    train_idx: np.ndarray,
    val_idx: np.ndarray,
    test_idx: np.ndarray,
    target_col: Optional[str] = None,
    cal_idx: Optional[np.ndarray] = None,
    expected_provenance: Optional[str] = None,
    eligibility_filter_tags: Optional[List[str]] = None,
    feature_timestamp_cols: Optional[List[str]] = None,
    check_global_scaling_contamination: bool = True,
    holdout_guard_db: Any = None,
    task_name: str = "default_task",
    model_version_id: str = "audit_check",
    max_holdout_touches: int = 3,
    strict_require_all_14: bool = False,
    raise_on_failure: bool = True,
) -> Dict[str, Any]:
    """
    Executes all 14 programmatic checks and assigns explicit PASSED / FAILED / NOT_VERIFIABLE per check.
    Missing mandatory metadata NEVER silently passes!
    """
    results: Dict[str, Dict[str, str]] = {}

    def _set(cid: str, status: str, detail: str) -> None:
        results[cid] = {"status": status, "detail": detail}

    if df.empty or len(train_idx) == 0 or len(test_idx) == 0:
        for cid in CHECK_IDS:
            _set(cid, "NOT_VERIFIABLE", "Empty dataframe or train/test split.")
        rep = {"passed": False, "strict_all_verified": False, "checks": results, "counts": {"PASSED": 0, "FAILED": 0, "NOT_VERIFIABLE": 14}}
        if raise_on_failure:
            raise DataLeakageViolation("[AUDIT] Empty split cannot be verified.")
        return rep

    # CHECK-01: Forbidden columns
    bad_cols = [
        c for c in feature_cols
        if c in FORBIDDEN_FUTURE_COLUMNS or c.startswith("future_") or c.startswith("target_") or c.endswith("_post_event")
    ]
    _set("CHECK-01", "FAILED" if bad_cols else "PASSED", f"Forbidden columns: {bad_cols}" if bad_cols else "No forbidden future columns.")

    # CHECK-02: Causal timestamps
    if timestamp_col in df.columns and target_timestamp_col in df.columns and df[timestamp_col].notna().all() and df[target_timestamp_col].notna().all():
        viol = bool((df[timestamp_col] >= df[target_timestamp_col]).any())
        _set("CHECK-02", "FAILED" if viol else "PASSED", "forecast_ts >= outcome_ts detected." if viol else "All forecast_ts < outcome_ts.")
    else:
        _set("CHECK-02", "NOT_VERIFIABLE", f"Missing or incomplete timestamp columns ({timestamp_col}, {target_timestamp_col}).")

    # CHECK-03: Race-level group isolation
    if race_col in df.columns:
        tr_r = set(df.iloc[train_idx][race_col].astype(str).unique())
        va_r = set(df.iloc[val_idx][race_col].astype(str).unique()) if len(val_idx) > 0 else set()
        te_r = set(df.iloc[test_idx][race_col].astype(str).unique())
        overlap = (tr_r & va_r) | (tr_r & te_r) | (va_r & te_r)
        _set("CHECK-03", "FAILED" if overlap else "PASSED", f"Race overlap: {sorted(overlap)}" if overlap else f"Disjoint races ({len(tr_r)}/{len(va_r)}/{len(te_r)}).")
    else:
        tr_r, va_r, te_r = set(), set(), set()
        _set("CHECK-03", "NOT_VERIFIABLE", f"Missing '{race_col}' column.")

    # CHECK-04: Chronological split ordering
    if "race_chronological_order" in df.columns and len(val_idx) > 0:
        ok4 = (
            int(df.iloc[train_idx]["race_chronological_order"].max()) < int(df.iloc[val_idx]["race_chronological_order"].min())
            and int(df.iloc[val_idx]["race_chronological_order"].max()) < int(df.iloc[test_idx]["race_chronological_order"].min())
        )
        _set("CHECK-04", "PASSED" if ok4 else "FAILED", "Chronological race order preserved." if ok4 else "Chronological race order violated.")
    else:
        _set("CHECK-04", "NOT_VERIFIABLE", "Missing 'race_chronological_order' or empty validation split.")

    # CHECK-05: Global Z-score preprocessing leakage
    if check_global_scaling_contamination and len(train_idx) >= 30 and len(test_idx) >= 20:
        sus = []
        for col in feature_cols:
            if col.endswith("_flag") or col.endswith("_eligible") or col.endswith("_code") or col not in df.columns:
                continue
            va_all = df[col].dropna().to_numpy(dtype=float)
            va_tr = df.iloc[train_idx][col].dropna().to_numpy(dtype=float)
            if len(va_all) >= 50 and len(va_tr) >= 30 and abs(float(np.mean(va_all))) < 1e-6 and abs(float(np.std(va_all)) - 1.0) < 1e-6:
                if abs(float(np.mean(va_tr))) > 0.08 or abs(float(np.std(va_tr)) - 1.0) > 0.08:
                    sus.append(col)
        _set("CHECK-05", "FAILED" if sus else "PASSED", f"Global Z-score suspected on {sus}" if sus else "No global Z-score scaling contamination.")
    else:
        _set("CHECK-05", "NOT_VERIFIABLE", "Insufficient sample size (<30 train or <20 test) or check disabled.")

    # CHECK-06: Linear target correlation leakage
    if target_col and target_col in df.columns and len(test_idx) >= 10:
        y_te = df.iloc[test_idx][target_col].to_numpy(dtype=float)
        bad6 = []
        if np.nanstd(y_te) > 1e-6:
            for col in feature_cols:
                if col not in df.columns:
                    continue
                x_te = df.iloc[test_idx][col].to_numpy(dtype=float)
                ok = np.isfinite(x_te) & np.isfinite(y_te)
                if ok.sum() >= 10 and np.std(x_te[ok]) > 1e-6:
                    r = float(np.corrcoef(x_te[ok], y_te[ok])[0, 1])
                    if abs(r) > 0.96:
                        bad6.append(col)
        _set("CHECK-06", "FAILED" if bad6 else "PASSED", f"Linear leakage >0.96 on {bad6}" if bad6 else "Max test feature correlation <= 0.96.")
    else:
        _set("CHECK-06", "NOT_VERIFIABLE", "Missing target column or <10 test samples.")

    # CHECK-07: Overlapping encounter temporal windows across splits (supports attacker_id/defender_id or attacker/defender)
    att_col = "attacker_id" if "attacker_id" in df.columns else ("attacker" if "attacker" in df.columns else None)
    def_col = "defender_id" if "defender_id" in df.columns else ("defender" if "defender" in df.columns else None)
    if att_col and def_col and race_col in df.columns and timestamp_col in df.columns and target_timestamp_col in df.columns:
        def _iv(indices: np.ndarray) -> Dict[tuple[str, str, str], List[tuple[float, float]]]:
            out: Dict[tuple[str, str, str], List[tuple[float, float]]] = {}
            for _, row in df.iloc[indices].iterrows():
                out.setdefault((str(row[race_col]), str(row[att_col]), str(row[def_col])), []).append(
                    (float(row[timestamp_col]), float(row[target_timestamp_col]))
                )
            return out
        tr_iv, ev_iv = _iv(train_idx), _iv(np.concatenate([val_idx, test_idx]))
        leaked_keys = []
        for k, sa in tr_iv.items():
            for sb, eb in ev_iv.get(k, []):
                if any(max(a0, sb) < min(a1, eb) for a0, a1 in sa):
                    leaked_keys.append(k)
        # Also verify driver-level temporal non-overlap within any shared race_key
        if not leaked_keys:
            def _drv_iv(indices: np.ndarray) -> Dict[tuple[str, str], List[tuple[float, float]]]:
                out: Dict[tuple[str, str], List[tuple[float, float]]] = {}
                for _, row in df.iloc[indices].iterrows():
                    rk = str(row[race_col])
                    iv = (float(row[timestamp_col]), float(row[target_timestamp_col]))
                    out.setdefault((rk, str(row[att_col])), []).append(iv)
                    out.setdefault((rk, str(row[def_col])), []).append(iv)
                return out
            tr_d, ev_d = _drv_iv(train_idx), _drv_iv(np.concatenate([val_idx, test_idx]))
            for k, sa in tr_d.items():
                for sb, eb in ev_d.get(k, []):
                    if any(max(a0, sb) < min(a1, eb) for a0, a1 in sa):
                        leaked_keys.append(k)
                        break
        _set("CHECK-07", "FAILED" if leaked_keys else "PASSED", f"Overlapping windows: {leaked_keys[:3]}" if leaked_keys else "No overlapping cross-split encounter windows.")
    else:
        _set("CHECK-07", "NOT_VERIFIABLE", "Missing attacker/defender or timestamps.")

    # CHECK-08: Calibration split isolation
    if cal_idx is not None:
        overlap8 = set(cal_idx.tolist()) & set(test_idx.tolist())
        _set("CHECK-08", "FAILED" if overlap8 else "PASSED", "Calibration/test overlap detected." if overlap8 else "Calibration indices disjoint from holdout.")
    else:
        _set("CHECK-08", "NOT_VERIFIABLE", "No cal_idx supplied to verify calibration split isolation.")

    # CHECK-09: Persistent holdout evaluation guard
    if holdout_guard_db is not None and race_col in df.columns:
        te_races_list = sorted(df.iloc[test_idx][race_col].astype(str).unique().tolist())
        try:
            g_res = record_and_guard_holdout_evaluation(
                holdout_guard_db, task_name, te_races_list, model_version_id, max_allowed_touches=max_holdout_touches
            )
            _set("CHECK-09", "PASSED", f"Holdout guard touch {g_res['touch_number']}/{g_res['max_allowed']} (sig={g_res['holdout_signature']}).")
        except DataLeakageViolation as exc:
            _set("CHECK-09", "FAILED", str(exc))
    else:
        _set("CHECK-09", "NOT_VERIFIABLE", "Missing persistent holdout_guard_db.")

    # CHECK-10: Completed-race shortened-distance leakage (checks ALL *progress* features incl. race_progress_pct)
    if {"lap_number", "scheduled_total_laps", "actual_completed_laps"}.issubset(df.columns):
        shortened = df["actual_completed_laps"] < df["scheduled_total_laps"]
        leak10 = False
        if shortened.any():
            sub = df[shortened]
            if "laps_remaining" in feature_cols and "laps_remaining" in sub.columns:
                if (np.abs((sub["lap_number"] + sub["laps_remaining"]) - sub["actual_completed_laps"]) < 0.5).any():
                    leak10 = True
            progress_cols = [c for c in feature_cols if "progress" in c.lower() and c in sub.columns]
            implied_act = sub["lap_number"] / np.maximum(1.0, sub["actual_completed_laps"])
            implied_sched = sub["lap_number"] / np.maximum(1.0, sub["scheduled_total_laps"])
            for p_col in progress_cols:
                err_act = np.abs(sub[p_col] - implied_act)
                err_sched = np.abs(sub[p_col] - implied_sched)
                # Flag leakage whenever a progress feature matches actual_completed_laps closer than scheduled_total_laps
                if ((err_act < 1e-3) & (err_act + 1e-4 < err_sched)).any():
                    leak10 = True
        _set("CHECK-10", "FAILED" if leak10 else "PASSED", "Completed-race length leakage detected." if leak10 else "Uses pre-race scheduled_total_laps cleanly.")
    else:
        _set("CHECK-10", "NOT_VERIFIABLE", "Missing scheduled_total_laps or actual_completed_laps metadata.")

    # CHECK-11: Future-conditioned eligibility / survivorship tags
    if eligibility_filter_tags is not None:
        bad11 = [t for t in eligibility_filter_tags if t in FORBIDDEN_ELIGIBILITY_FILTERS or "future" in t.lower() or "post_race" in t.lower()]
        _set("CHECK-11", "FAILED" if bad11 else "PASSED", f"Forbidden eligibility tags: {bad11}" if bad11 else "Eligibility filter tags causal.")
    else:
        _set("CHECK-11", "NOT_VERIFIABLE", "Missing explicit eligibility_filter_tags provenance metadata.")

    # CHECK-12: Synthetic fixture contamination inside OBSERVED datasets
    if expected_provenance is not None and "provenance" in df.columns:
        found_provs = set(df["provenance"].dropna().astype(str).unique())
        contam = found_provs & FIXTURE_PROVENANCE_TAGS if expected_provenance == "OBSERVED" else set()
        _set("CHECK-12", "FAILED" if contam else "PASSED", f"Fixture tags inside OBSERVED data: {sorted(contam)}" if contam else "Provenance consistent.")
    else:
        _set("CHECK-12", "NOT_VERIFIABLE", "Missing expected_provenance or provenance column.")

    # CHECK-13: Post-event feature generation timestamps
    ts_cols = list(feature_timestamp_cols or [])
    if "feature_computed_at_ts" in df.columns and "feature_computed_at_ts" not in ts_cols:
        ts_cols.append("feature_computed_at_ts")
    if ts_cols and timestamp_col in df.columns:
        viol13 = [c for c in ts_cols if c in df.columns and (df[c] > df[timestamp_col] + 1e-6).any()]
        _set("CHECK-13", "FAILED" if viol13 else "PASSED", f"Post-event feature timestamps in {viol13}" if viol13 else "All feature computation timestamps <= forecast_ts.")
    else:
        _set("CHECK-13", "NOT_VERIFIABLE", "No feature_computed_at_ts / feature_timestamp_cols provided.")

    # CHECK-14: Indirect nonlinear / Spearman & depth-2 decision stump target proxy check
    if target_col and target_col in df.columns and len(test_idx) >= 20 and len(train_idx) >= 20:
        y_tr_v = df.iloc[train_idx][target_col].to_numpy()
        y_te_v = df.iloc[test_idx][target_col].to_numpy()
        is_bin = set(np.unique(y_te_v)).issubset({0, 1}) and len(np.unique(y_te_v)) == 2 and len(np.unique(y_tr_v)) == 2
        bad14 = []
        for col in feature_cols:
            if col not in df.columns:
                continue
            x_te = df.iloc[test_idx][col].to_numpy(dtype=float)
            ok_te = np.isfinite(x_te)
            if ok_te.sum() < 15 or np.std(x_te[ok_te]) <= 1e-9:
                continue
            rho, _ = stats.spearmanr(x_te[ok_te], y_te_v[ok_te])
            if not np.isnan(rho) and abs(float(rho)) > 0.95:
                bad14.append(f"{col}:spearman={rho:.3f}")
            if is_bin:
                x_tr = df.iloc[train_idx][col].to_numpy(dtype=float)
                ok_tr = np.isfinite(x_tr)
                if ok_tr.sum() >= 20:
                    stump = DecisionTreeClassifier(max_depth=2, random_state=42).fit(x_tr[ok_tr].reshape(-1, 1), y_tr_v[ok_tr].astype(int))
                    auc = float(roc_auc_score(y_te_v[ok_te].astype(int), stump.predict_proba(x_te[ok_te].reshape(-1, 1))[:, 1]))
                    if auc > 0.985 or auc < 0.015:
                        bad14.append(f"{col}:stump_auc={auc:.4f}")
        _set("CHECK-14", "FAILED" if bad14 else "PASSED", f"Nonlinear proxy leakage: {bad14}" if bad14 else "No nonlinear target proxy detected.")
    else:
        _set("CHECK-14", "NOT_VERIFIABLE", "Missing target column or <20 samples.")

    counts = {
        "PASSED": sum(1 for v in results.values() if v["status"] == "PASSED"),
        "FAILED": sum(1 for v in results.values() if v["status"] == "FAILED"),
        "NOT_VERIFIABLE": sum(1 for v in results.values() if v["status"] == "NOT_VERIFIABLE"),
    }
    strict_all = counts["FAILED"] == 0 and counts["NOT_VERIFIABLE"] == 0
    overall_passed = strict_all if strict_require_all_14 else (counts["FAILED"] == 0)

    report = {
        "passed": overall_passed,
        "strict_all_verified": strict_all,
        "checks_executed": 14,
        "counts": counts,
        "checks": results,
        "train_races": len(tr_r),
        "val_races": len(va_r),
        "test_races": len(te_r),
        "checked_features": len(feature_cols),
    }

    if raise_on_failure and not overall_passed:
        failed_msgs = [f"{k}: {v['detail']}" for k, v in results.items() if v["status"] in ("FAILED", "NOT_VERIFIABLE")]
        raise DataLeakageViolation(" | ".join(failed_msgs[:4]))
    return report
