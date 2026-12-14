from __future__ import annotations

import pickle
import time
from typing import Any, Dict, List

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from apex.config import settings
from apex.models.features import OUTCOME_FEATURE_COLS
from apex.models.overtake_model import chronological_race_split, evaluate_classifier


def train_outcome_tournament(df: pd.DataFrame, leakage_passed: bool) -> Dict[str, Any]:
    """Trains dynamic in-race Top-10 points probability models."""
    if df.empty or len(df) < 100:
        return {"trained": False, "reason": f"Insufficient outcome rows ({len(df)})"}

    train_df, val_df, test_df = chronological_race_split(df)
    X_tr, y_tr = train_df[OUTCOME_FEATURE_COLS].to_numpy(), train_df["target_top10"].to_numpy()
    X_te, y_te = test_df[OUTCOME_FEATURE_COLS].to_numpy(), test_df["target_top10"].to_numpy()
    if len(np.unique(y_tr)) < 2:
        return {"trained": False, "reason": "Outcome training split has single class only", "models": []}

    models_out: List[Dict[str, Any]] = []

    # 1. Current Position Persistence Baseline
    t0 = time.perf_counter()
    pos_te = test_df["current_position"].to_numpy()
    p_base = 1.0 / (1.0 + np.exp((pos_te - 10.5) * 0.8))
    lat_b = (time.perf_counter() - t0) * 1000.0
    m_base = evaluate_classifier(y_te, p_base, lat_b)
    models_out.append(
        {
            "model_id": "out-pos-baseline-v1",
            "model_family": "PositionPersistenceBaseline",
            "target": "top10_finish",
            "version": "1.0.0",
            "stage": "BASELINE",
            "metrics": m_base,
            "release_gate_passed": False,
            "leakage_audit_passed": leakage_passed,
            "feature_schema": ["current_position"],
            "notes": "Logistic transform of current running position.",
        }
    )

    # 2. Logistic Regression
    lr = Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=500))])
    lr.fit(X_tr, y_tr)
    t0 = time.perf_counter()
    p_lr = lr.predict_proba(X_te)[:, 1]
    lat_lr = (time.perf_counter() - t0) * 1000.0
    m_lr = evaluate_classifier(y_te, p_lr, lat_lr)

    # 3. HistGradientBoosting
    lgb = HistGradientBoostingClassifier(max_iter=160, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=25, random_state=42)
    lgb.fit(X_tr, y_tr)
    t0 = time.perf_counter()
    p_lgb = lgb.predict_proba(X_te)[:, 1]
    lat_lr2 = (time.perf_counter() - t0) * 1000.0
    m_lgb = evaluate_classifier(y_te, p_lgb, lat_lr2)

    best_id = None
    best_brier = 999.0
    for mid, fam, mod, met, note in [
        ("out-logreg-v1", "LogisticRegression", lr, m_lr, "Regularized logistic race-state Top-10 predictor."),
        ("out-hgb-v1", "HistGradientBoosting", lgb, m_lgb, "Histogram GBDT dynamic race-state Top-10 predictor."),
    ]:
        gate_ok = bool(leakage_passed and met["brier_score"] <= m_base["brier_score"] and met["roc_auc"] >= 0.72)
        if gate_ok and met["brier_score"] < best_brier:
            best_brier = met["brier_score"]
            best_id = mid
        art_path = settings.models_dir / f"{mid}.pkl"
        with open(art_path, "wb") as f:
            pickle.dump(mod, f)
        models_out.append(
            {
                "model_id": mid,
                "model_family": fam,
                "target": "top10_finish",
                "version": "1.0.0",
                "stage": "CANDIDATE",
                "metrics": met,
                "release_gate_passed": gate_ok,
                "leakage_audit_passed": leakage_passed,
                "artifact_path": str(art_path),
                "feature_schema": OUTCOME_FEATURE_COLS,
                "notes": note,
            }
        )

    for m in models_out:
        if m["model_id"] == best_id:
            m["stage"] = "OPERATIONAL"
        elif m["stage"] == "CANDIDATE":
            m["stage"] = "VALIDATED" if m["release_gate_passed"] else "RESEARCH_ONLY"

    return {"trained": True, "operational_model_id": best_id, "models": models_out}
