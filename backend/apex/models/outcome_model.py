from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

from apex.config import settings
from apex.models.features import OUTCOME_FEATURE_COLS, compute_dataset_sha256
from apex.models.overtake_model import _save_with_provenance, chronological_race_split, evaluate_classifier


def train_outcome_tournament(
    df: pd.DataFrame,
    leakage_passed: bool,
    models_dir: Optional[Path] = None,
    audit_sha256: str = "",
) -> Dict[str, Any]:
    """
    Trains dynamic in-race Top-10 points probability models with missingness indicators,
    Val-only winner selection, multi-criterion release gates (Brier+ECE+ROC), and artifact provenance.
    """
    if df.empty or len(df) < 100:
        return {"trained": False, "reason": f"Insufficient outcome rows ({len(df)})"}

    target_dir = Path(models_dir or settings.models_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    train_df, val_df, test_df = chronological_race_split(df)
    if train_df.empty or val_df.empty or test_df.empty:
        return {"trained": False, "reason": "Fail-closed: insufficient development split after audit holdout quarantine.", "models": []}
    X_tr, y_tr = train_df[OUTCOME_FEATURE_COLS].to_numpy(dtype=float), train_df["target_top10"].to_numpy()
    X_va, y_va = val_df[OUTCOME_FEATURE_COLS].to_numpy(dtype=float), val_df["target_top10"].to_numpy()
    X_te, y_te = test_df[OUTCOME_FEATURE_COLS].to_numpy(dtype=float), test_df["target_top10"].to_numpy()
    rk_va, rk_te = val_df["race_key"].to_numpy(), test_df["race_key"].to_numpy()
    if len(np.unique(y_tr)) < 2:
        return {"trained": False, "reason": "Outcome training split has single class only", "models": []}

    train_sha = compute_dataset_sha256(train_df)
    tr_races = int(train_df["race_key"].nunique())
    va_races = int(val_df["race_key"].nunique())
    te_races = int(test_df["race_key"].nunique())

    models_out: List[Dict[str, Any]] = []

    # 1. Position Persistence Baseline
    p_base_va = 1.0 / (1.0 + np.exp((val_df["current_position"].to_numpy(dtype=float) - 10.5) * 0.8))
    m_base_va = evaluate_classifier(y_va, p_base_va, 0.0, rk_va)

    t0 = time.perf_counter()
    pos_te = test_df["current_position"].to_numpy(dtype=float)
    p_base = 1.0 / (1.0 + np.exp((pos_te - 10.5) * 0.8))
    lat_b = (time.perf_counter() - t0) * 1000.0
    m_base = evaluate_classifier(y_te, p_base, lat_b, rk_te)
    models_out.append(
        {
            "model_id": "out-pos-baseline-v1",
            "model_family": "PositionPersistenceBaseline",
            "target": "top10_finish",
            "version": "1.2.0",
            "stage": "BASELINE",
            "metrics": m_base,
            "release_gate_passed": False,
            "leakage_audit_passed": leakage_passed,
            "feature_schema": ["current_position"],
            "notes": "Logistic transform of current running position.",
        }
    )

    # 2. Logistic Regression (train-fit SimpleImputer)
    lr = Pipeline([
        ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
        ("scaler", StandardScaler()),
        ("clf", LogisticRegression(C=0.5, max_iter=500)),
    ])
    lr.fit(X_tr, y_tr)
    pv_lr = lr.predict_proba(X_va)[:, 1]
    t0 = time.perf_counter()
    p_lr = lr.predict_proba(X_te)[:, 1]
    lat_lr = (time.perf_counter() - t0) * 1000.0

    # 3. HistGradientBoosting (native NaN split routing)
    lgb = HistGradientBoostingClassifier(
        max_iter=160, learning_rate=0.04, max_leaf_nodes=15, min_samples_leaf=25, l2_regularization=1.5, random_state=42
    )
    lgb.fit(X_tr, y_tr)
    pv_lgb = lgb.predict_proba(X_va)[:, 1]
    t0 = time.perf_counter()
    p_lgb = lgb.predict_proba(X_te)[:, 1]
    lat_lr2 = (time.perf_counter() - t0) * 1000.0

    best_id = None
    best_val_brier = 999.0
    for mid, fam, mod, pv, pt, lat in [
        ("out-logreg-v1", "LogisticRegression", lr, pv_lr, p_lr, lat_lr),
        ("out-hgb-v1", "HistGradientBoosting", lgb, pv_lgb, p_lgb, lat_lr2),
    ]:
        mv = evaluate_classifier(y_va, pv, 0.0, rk_va)
        mt = evaluate_classifier(y_te, pt, lat, rk_te)
        gate_val = bool(
            leakage_passed
            and mv["brier_score"] <= m_base_va["brier_score"]
            and mv["ece"] <= 0.10
            and mv["roc_auc"] >= 0.72
        )
        if gate_val and mv["brier_score"] < best_val_brier:
            best_val_brier = mv["brier_score"]
            best_id = mid
        gate_ok = bool(
            gate_val
            and mt["brier_score"] <= m_base["brier_score"]
            and mt["ece"] <= 0.10
            and mt["roc_auc"] >= 0.72
        )
        art_path = target_dir / f"{mid}.pkl"
        _save_with_provenance(
            art_path, mod, mid, "top10_finish",
            train_sha, tr_races, va_races, te_races, audit_sha256,
        )
        models_out.append(
            {
                "model_id": mid,
                "model_family": fam,
                "target": "top10_finish",
                "version": "1.2.0",
                "stage": "CANDIDATE",
                "metrics": {**mt, "val_brier": mv["brier_score"], "val_ece": mv["ece"], "dataset_sha256": train_sha},
                "release_gate_passed": gate_ok,
                "leakage_audit_passed": leakage_passed,
                "artifact_path": str(art_path),
                "feature_schema": OUTCOME_FEATURE_COLS,
                "notes": f"Dynamic race-state Top-10 predictor ({fam}).",
            }
        )

    for m in models_out:
        if m["model_id"] == best_id:
            m["stage"] = "OPERATIONAL"
        elif m["stage"] == "CANDIDATE":
            m["stage"] = "SHADOW_CHALLENGER" if m["release_gate_passed"] else "EXPERIMENTAL"

    return {
        "trained": True,
        "train_races": tr_races,
        "val_races": va_races,
        "test_races": te_races,
        "operational_model_id": best_id,
        "models": models_out,
    }
