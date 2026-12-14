from __future__ import annotations

import pickle
import time
from typing import Any, Dict, List

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, root_mean_squared_error
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from apex.config import settings
from apex.models.features import LAPTIME_FEATURE_COLS
from apex.models.overtake_model import chronological_race_split


def evaluate_regressor(
    y_true: np.ndarray,
    y_pred: np.ndarray,
    ci_lo: np.ndarray,
    ci_hi: np.ndarray,
    latency_ms: float,
) -> Dict[str, Any]:
    mae = mean_absolute_error(y_true, y_pred)
    rmse = root_mean_squared_error(y_true, y_pred)
    cov = float(np.mean((y_true >= ci_lo) & (y_true <= ci_hi)))
    width = float(np.mean(ci_hi - ci_lo))
    return {
        "mae_ms": round(float(mae), 1),
        "rmse_ms": round(float(rmse), 1),
        "pi80_coverage": round(cov, 4),
        "pi80_width_ms": round(width, 1),
        "sample_size": int(len(y_true)),
        "latency_ms": round(latency_ms, 3),
    }


def train_laptime_tournament(df: pd.DataFrame, leakage_passed: bool) -> Dict[str, Any]:
    """
    Trains causal residualized lap-time models.
    Conformal calibration AND champion selection occur strictly on VAL_CALIBRATION (never TEST).
    """
    if df.empty or len(df) < 100:
        return {"trained": False, "reason": f"Insufficient laptime dataset rows ({len(df)})"}

    train_df, val_df, test_df = chronological_race_split(df)
    X_tr = train_df[LAPTIME_FEATURE_COLS].to_numpy()
    X_va = val_df[LAPTIME_FEATURE_COLS].to_numpy()
    X_te = test_df[LAPTIME_FEATURE_COLS].to_numpy()
    prev_tr = train_df["prev_lap_ms"].to_numpy()
    prev_va = val_df["prev_lap_ms"].to_numpy()
    prev_te = test_df["prev_lap_ms"].to_numpy()
    y_tr_abs = train_df["target_next_lap_ms"].to_numpy()
    y_va_abs = val_df["target_next_lap_ms"].to_numpy()
    y_te = test_df["target_next_lap_ms"].to_numpy()

    y_tr_delta = y_tr_abs - prev_tr
    models_out: List[Dict[str, Any]] = []

    # 1. Persistence Baseline: next_lap = prev_lap
    t0 = time.perf_counter()
    p_pers_te = prev_te
    lat_p = (time.perf_counter() - t0) * 1000.0
    res_std = float(np.std(y_va_abs - prev_va))
    m_pers_va = evaluate_regressor(y_va_abs, prev_va, prev_va - 1.28 * res_std, prev_va + 1.28 * res_std, 0.0)
    m_pers = evaluate_regressor(y_te, p_pers_te, p_pers_te - 1.28 * res_std, p_pers_te + 1.28 * res_std, lat_p)
    models_out.append(
        {
            "model_id": "lap-persistence-v1",
            "model_family": "PersistenceBaseline",
            "target": "next_lap_ms",
            "version": "1.1.0",
            "stage": "BASELINE",
            "metrics": m_pers,
            "release_gate_passed": False,
            "leakage_audit_passed": leakage_passed,
            "feature_schema": ["prev_lap_ms"],
            "notes": "Naive previous-lap persistence.",
        }
    )

    # 2. Rolling-3 Median Baseline
    t0 = time.perf_counter()
    p_r3_te = test_df["rolling3_median_ms"].to_numpy()
    lat_r3 = (time.perf_counter() - t0) * 1000.0
    r3_std = float(np.std(y_va_abs - val_df["rolling3_median_ms"].to_numpy()))
    m_r3 = evaluate_regressor(y_te, p_r3_te, p_r3_te - 1.28 * r3_std, p_r3_te + 1.28 * r3_std, lat_r3)
    models_out.append(
        {
            "model_id": "lap-rolling3-v1",
            "model_family": "Rolling3MedianBaseline",
            "target": "next_lap_ms",
            "version": "1.1.0",
            "stage": "BASELINE",
            "metrics": m_r3,
            "release_gate_passed": False,
            "leakage_audit_passed": leakage_passed,
            "feature_schema": ["rolling3_median_ms"],
            "notes": "3-lap causal median pace baseline.",
        }
    )

    # 3. Residualized Ridge + Split-Conformal 80% Interval (calibrated on VAL)
    ridge = Pipeline([("scaler", StandardScaler()), ("reg", Ridge(alpha=25.0))])
    ridge.fit(X_tr, y_tr_delta)
    pv_ridge = prev_va + ridge.predict(X_va)
    q_ridge = float(np.quantile(np.abs(y_va_abs - pv_ridge), 0.80))
    mv_ridge = evaluate_regressor(y_va_abs, pv_ridge, pv_ridge - q_ridge, pv_ridge + q_ridge, 0.0)
    t0 = time.perf_counter()
    p_ridge = prev_te + ridge.predict(X_te)
    lat_ridge = (time.perf_counter() - t0) * 1000.0
    m_ridge = evaluate_regressor(y_te, p_ridge, p_ridge - q_ridge, p_ridge + q_ridge, lat_ridge)

    # 4. Residualized HistGradientBoosting Point (L1 MAE) + Quantile Models
    lgb_med = HistGradientBoostingRegressor(
        loss="absolute_error", max_iter=180, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=25, l2_regularization=2.0, random_state=42
    )
    lgb_lo = HistGradientBoostingRegressor(
        loss="quantile", quantile=0.10, max_iter=150, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=25, random_state=42
    )
    lgb_hi = HistGradientBoostingRegressor(
        loss="quantile", quantile=0.90, max_iter=150, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=25, random_state=42
    )
    lgb_med.fit(X_tr, y_tr_delta)
    lgb_lo.fit(X_tr, y_tr_delta)
    lgb_hi.fit(X_tr, y_tr_delta)

    pv_lgb = prev_va + lgb_med.predict(X_va)
    pv_lo = prev_va + lgb_lo.predict(X_va)
    pv_hi = prev_va + lgb_hi.predict(X_va)
    mv_lgb = evaluate_regressor(y_va_abs, pv_lgb, np.minimum(pv_lo, pv_lgb), np.maximum(pv_hi, pv_lgb), 0.0)

    t0 = time.perf_counter()
    p_lgb = prev_te + lgb_med.predict(X_te)
    p_lo = prev_te + lgb_lo.predict(X_te)
    p_hi = prev_te + lgb_hi.predict(X_te)
    lat_lgb = (time.perf_counter() - t0) * 1000.0
    m_lgb = evaluate_regressor(y_te, p_lgb, np.minimum(p_lo, p_lgb), np.maximum(p_hi, p_lgb), lat_lgb)

    artifacts = {
        "lap-ridge-v1": {"model": ridge, "conformal_q80": q_ridge, "residual": True, "feature_cols": LAPTIME_FEATURE_COLS},
        "lap-hgb-quantile-v1": {
            "med": lgb_med,
            "lo": lgb_lo,
            "hi": lgb_hi,
            "residual": True,
            "feature_cols": LAPTIME_FEATURE_COLS,
        },
    }
    candidates = [
        ("lap-ridge-v1", "RidgeConformal", mv_ridge, m_ridge, "Regularized linear pace model with split-conformal 80% interval."),
        ("lap-hgb-quantile-v1", "HistGBQuantile", mv_lgb, m_lgb, "Histogram GBDT point + 10th/90th quantile interval regressor."),
    ]

    # Select winner strictly on VALIDATION set MAE
    best_id = None
    best_val_mae = 1e9
    for mid, fam, mv, met_te, note in candidates:
        gate_val = bool(leakage_passed and mv["mae_ms"] < m_pers_va["mae_ms"])
        if gate_val and mv["mae_ms"] < best_val_mae:
            best_val_mae = mv["mae_ms"]
            best_id = mid

        gate_ok = bool(gate_val and met_te["mae_ms"] < m_pers["mae_ms"])
        art_path = settings.models_dir / f"{mid}.pkl"
        with open(art_path, "wb") as f:
            pickle.dump(artifacts[mid], f)
        models_out.append(
            {
                "model_id": mid,
                "model_family": fam,
                "target": "next_lap_ms",
                "version": "1.1.0",
                "stage": "CANDIDATE",
                "metrics": {**met_te, "val_mae_ms": mv["mae_ms"]},
                "release_gate_passed": gate_ok,
                "leakage_audit_passed": leakage_passed,
                "artifact_path": str(art_path),
                "feature_schema": LAPTIME_FEATURE_COLS,
                "notes": note,
            }
        )

    for m in models_out:
        if m["model_id"] == best_id:
            m["stage"] = "OPERATIONAL"
        elif m["stage"] == "CANDIDATE":
            m["stage"] = "VALIDATED" if m["release_gate_passed"] else "RESEARCH_ONLY"

    return {
        "trained": True,
        "train_races": int(train_df["race_key"].nunique()),
        "val_races": int(val_df["race_key"].nunique()),
        "test_races": int(test_df["race_key"].nunique()),
        "operational_model_id": best_id,
        "models": models_out,
    }
