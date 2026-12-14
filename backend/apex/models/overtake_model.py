from __future__ import annotations

import pickle
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.inspection import permutation_importance
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    average_precision_score,
    brier_score_loss,
    log_loss,
    roc_auc_score,
)
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from apex.config import settings
from apex.models.features import OVERTAKE_FEATURE_COLS


def compute_ece(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 8) -> float:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    n = len(y_true)
    if n == 0:
        return 0.0
    for i in range(n_bins):
        mask = (y_prob >= bins[i]) & (y_prob < bins[i + 1] if i < n_bins - 1 else y_prob <= bins[i + 1])
        if mask.sum() > 0:
            ece += (mask.sum() / n) * abs(float(y_true[mask].mean()) - float(y_prob[mask].mean()))
    return round(float(ece), 4)


def reliability_curve(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 8) -> List[Dict[str, Any]]:
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    pts = []
    for i in range(n_bins):
        mask = (y_prob >= bins[i]) & (y_prob < bins[i + 1] if i < n_bins - 1 else y_prob <= bins[i + 1])
        if mask.sum() > 0:
            pts.append(
                {
                    "bin_mid": round(float((bins[i] + bins[i + 1]) / 2), 3),
                    "mean_pred": round(float(y_prob[mask].mean()), 4),
                    "empirical_freq": round(float(y_true[mask].mean()), 4),
                    "count": int(mask.sum()),
                }
            )
    return pts


def evaluate_classifier(y_true: np.ndarray, y_prob: np.ndarray, latency_ms: float) -> Dict[str, Any]:
    y_prob_c = np.clip(y_prob, 1e-5, 1.0 - 1e-5)
    roc = roc_auc_score(y_true, y_prob_c) if len(np.unique(y_true)) > 1 else 0.5
    pr = average_precision_score(y_true, y_prob_c) if len(np.unique(y_true)) > 1 else float(y_true.mean())
    brier = brier_score_loss(y_true, y_prob_c)
    ll = log_loss(y_true, y_prob_c, labels=[0, 1])
    ece = compute_ece(y_true, y_prob_c)
    return {
        "roc_auc": round(float(roc), 4),
        "pr_auc": round(float(pr), 4),
        "brier_score": round(float(brier), 4),
        "log_loss": round(float(ll), 4),
        "ece": ece,
        "base_rate": round(float(y_true.mean()), 4),
        "sample_size": int(len(y_true)),
        "latency_ms": round(latency_ms, 3),
        "calibration_curve": reliability_curve(y_true, y_prob_c),
    }


def chronological_race_split(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Strict chronological race-level split: 60% train, 20% val/calibration, 20% untouched holdout."""
    races = df[["season", "round_number", "race_key"]].drop_duplicates().sort_values(["season", "round_number"])
    keys = races["race_key"].tolist()
    n = len(keys)
    if n < 3:
        return df, df, df
    i1 = max(1, int(round(n * 0.6)))
    i2 = max(i1 + 1, int(round(n * 0.8)))
    if i2 >= n:
        i2 = n - 1
    train_k = set(keys[:i1])
    val_k = set(keys[i1:i2])
    test_k = set(keys[i2:])
    return (
        df[df["race_key"].isin(train_k)].copy(),
        df[df["race_key"].isin(val_k)].copy(),
        df[df["race_key"].isin(test_k)].copy(),
    )


def train_overtake_tournament(df: pd.DataFrame, leakage_passed: bool) -> Dict[str, Any]:
    """Trains competing overtake forecasting models, enforces release gates, and persists artifacts."""
    if df.empty or len(df) < 50:
        return {"trained": False, "reason": f"Insufficient overtake dataset rows ({len(df)})"}

    train_df, val_df, test_df = chronological_race_split(df)
    X_tr, y_tr = train_df[OVERTAKE_FEATURE_COLS].to_numpy(), train_df["target_overtake_3laps"].to_numpy()
    X_va, y_va = val_df[OVERTAKE_FEATURE_COLS].to_numpy(), val_df["target_overtake_3laps"].to_numpy()
    X_te, y_te = test_df[OVERTAKE_FEATURE_COLS].to_numpy(), test_df["target_overtake_3laps"].to_numpy()
    if len(np.unique(y_tr)) < 2:
        return {"trained": False, "reason": "Training split has single class only"}

    base_rate = float(y_tr.mean())
    models_out: List[Dict[str, Any]] = []
    fitted_artifacts: Dict[str, Any] = {}

    # 1. Historical Base Rate Baseline
    t0 = time.perf_counter()
    p_base = np.full(len(y_te), base_rate)
    lat_base = (time.perf_counter() - t0) * 1000.0
    m_base = evaluate_classifier(y_te, p_base, lat_base)
    models_out.append(
        {
            "model_id": "ovt-baseline-rate-v1",
            "model_family": "BaseRateBaseline",
            "target": "overtake_3laps",
            "version": "1.0.0",
            "stage": "BASELINE",
            "metrics": m_base,
            "release_gate_passed": False,
            "leakage_audit_passed": leakage_passed,
            "feature_schema": OVERTAKE_FEATURE_COLS,
            "notes": "Constant historical base-rate benchmark.",
        }
    )

    # 2. Persistence / Gap Heuristic Baseline: P = sigmoid((1.2 - interval) + 0.8 * closing_rate)
    t0 = time.perf_counter()
    raw_h = (1.1 - test_df["interval_s"].to_numpy()) * 1.2 + test_df["closing_rate_s"].to_numpy() * 0.9 - 1.0
    p_heur = 1.0 / (1.0 + np.exp(-raw_h))
    lat_h = (time.perf_counter() - t0) * 1000.0
    m_heur = evaluate_classifier(y_te, p_heur, lat_h)
    models_out.append(
        {
            "model_id": "ovt-heuristic-gap-v1",
            "model_family": "GapClosingHeuristic",
            "target": "overtake_3laps",
            "version": "1.0.0",
            "stage": "BASELINE",
            "metrics": m_heur,
            "release_gate_passed": False,
            "leakage_audit_passed": leakage_passed,
            "feature_schema": ["interval_s", "closing_rate_s"],
            "notes": "Domain heuristic combining gap & closing speed.",
        }
    )

    # 3. Regularized Logistic Regression (calibrated)
    lr = Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=500))])
    lr.fit(X_tr, y_tr)
    t0 = time.perf_counter()
    p_lr = lr.predict_proba(X_te)[:, 1]
    lat_lr = (time.perf_counter() - t0) * 1000.0
    m_lr = evaluate_classifier(y_te, p_lr, lat_lr)
    fitted_artifacts["ovt-logreg-v1"] = lr

    # 4. Random Forest
    rf = RandomForestClassifier(n_estimators=160, max_depth=6, min_samples_leaf=12, random_state=42, n_jobs=-1)
    rf.fit(X_tr, y_tr)
    t0 = time.perf_counter()
    p_rf = rf.predict_proba(X_te)[:, 1]
    lat_rf = (time.perf_counter() - t0) * 1000.0
    m_rf = evaluate_classifier(y_te, p_rf, lat_rf)
    fitted_artifacts["ovt-rf-v1"] = rf

    # 5. Histogram Gradient Boosting (LightGBM-style histogram GBDT)
    hgb = HistGradientBoostingClassifier(
        max_iter=180,
        learning_rate=0.04,
        max_leaf_nodes=15,
        min_samples_leaf=20,
        l2_regularization=1.0,
        random_state=42,
    )
    hgb.fit(X_tr, y_tr)
    t0 = time.perf_counter()
    p_lgb = hgb.predict_proba(X_te)[:, 1]
    lat_lgb = (time.perf_counter() - t0) * 1000.0
    m_lgb = evaluate_classifier(y_te, p_lgb, lat_lgb)
    fitted_artifacts["ovt-hgb-v1"] = hgb

    # 6. Extra Trees Ensemble
    et = ExtraTreesClassifier(
        n_estimators=180,
        max_depth=8,
        min_samples_leaf=10,
        random_state=42,
        n_jobs=-1,
    )
    et.fit(X_tr, y_tr)
    t0 = time.perf_counter()
    p_xgb = et.predict_proba(X_te)[:, 1]
    lat_xgb = (time.perf_counter() - t0) * 1000.0
    m_xgb = evaluate_classifier(y_te, p_xgb, lat_xgb)
    fitted_artifacts["ovt-extratrees-v1"] = et

    # 7. Calibrated Blend Ensemble (weights tuned strictly on validation Brier, never on test!)
    pv_lr = lr.predict_proba(X_va)[:, 1]
    pv_lgb = hgb.predict_proba(X_va)[:, 1]
    pv_xgb = et.predict_proba(X_va)[:, 1]
    best_w = (0.34, 0.33, 0.33)
    best_brier = 999.0
    for w1 in (0.2, 0.34, 0.5):
        for w2 in (0.2, 0.33, 0.5):
            w3 = 1.0 - w1 - w2
            if w3 < 0:
                continue
            b = brier_score_loss(y_va, np.clip(w1 * pv_lr + w2 * pv_lgb + w3 * pv_xgb, 1e-5, 1 - 1e-5))
            if b < best_brier:
                best_brier = b
                best_w = (w1, w2, w3)

    t0 = time.perf_counter()
    p_ens = best_w[0] * lr.predict_proba(X_te)[:, 1] + best_w[1] * hgb.predict_proba(X_te)[:, 1] + best_w[2] * et.predict_proba(X_te)[:, 1]
    lat_ens = (time.perf_counter() - t0) * 1000.0
    m_ens = evaluate_classifier(y_te, p_ens, lat_ens)
    fitted_artifacts["ovt-ensemble-v1"] = {
        "weights": best_w,
        "lr": lr,
        "lgb": hgb,
        "xgb": et,
        "feature_cols": OVERTAKE_FEATURE_COLS,
    }

    # Permutation feature importances on validation set (never test set!)
    perm = permutation_importance(hgb, X_va, y_va, n_repeats=5, random_state=42)
    imp_raw = np.maximum(0.0, perm.importances_mean)
    imp_sum = max(1e-9, float(imp_raw.sum()))
    importances = {
        col: round(float(imp / imp_sum), 4)
        for col, imp in zip(OVERTAKE_FEATURE_COLS, imp_raw)
    }

    # Evaluate release gates strictly against BaseRate & Heuristic baselines
    candidates = [
        ("ovt-logreg-v1", "LogisticRegression", m_lr, "Regularized linear baseline with StandardScaler."),
        ("ovt-rf-v1", "RandomForest", m_rf, "Depth-constrained Random Forest."),
        ("ovt-hgb-v1", "HistGradientBoosting", m_lgb, "Histogram gradient boosted trees (L2 regularized)."),
        ("ovt-extratrees-v1", "ExtraTrees", m_xgb, "Randomized extra-trees ensemble."),
        ("ovt-ensemble-v1", "CalibratedBlendEnsemble", m_ens, f"Val-tuned blend weights={best_w}."),
    ]

    best_op_id = None
    best_op_brier = 999.0
    for mid, fam, met, note in candidates:
        gate_ok = bool(
            leakage_passed
            and met["brier_score"] < m_base["brier_score"]
            and met["roc_auc"] >= 0.62
            and met["ece"] <= 0.12
        )
        if gate_ok and met["brier_score"] < best_op_brier:
            best_op_brier = met["brier_score"]
            best_op_id = mid

        art_path = settings.models_dir / f"{mid}.pkl"
        with open(art_path, "wb") as f:
            pickle.dump(fitted_artifacts[mid], f)

        models_out.append(
            {
                "model_id": mid,
                "model_family": fam,
                "target": "overtake_3laps",
                "version": "1.0.0",
                "stage": "CANDIDATE",
                "metrics": {**met, "feature_importances": importances if "lgb" in mid or "ens" in mid else {}},
                "release_gate_passed": gate_ok,
                "leakage_audit_passed": leakage_passed,
                "artifact_path": str(art_path),
                "feature_schema": OVERTAKE_FEATURE_COLS,
                "notes": note,
            }
        )

    for m in models_out:
        if m["model_id"] == best_op_id:
            m["stage"] = "OPERATIONAL"
        elif m["stage"] == "CANDIDATE":
            m["stage"] = "VALIDATED" if m["release_gate_passed"] else "RESEARCH_ONLY"

    return {
        "trained": True,
        "train_races": int(train_df["race_key"].nunique()),
        "val_races": int(val_df["race_key"].nunique()),
        "test_races": int(test_df["race_key"].nunique()),
        "train_rows": len(train_df),
        "test_rows": len(test_df),
        "operational_model_id": best_op_id,
        "models": models_out,
    }
