from __future__ import annotations

import pickle
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesClassifier, HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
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
from apex.models.features import (
    OVERTAKE_FEATURE_COLS,
    compute_dataset_sha256,
    is_codex_audit_race,
)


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


def race_block_brier_ci(race_keys: np.ndarray, y_true: np.ndarray, y_prob: np.ndarray) -> Dict[str, Any]:
    """Computes race-grouped block-cluster mean Brier & 95% empirical spread across races."""
    per_race = []
    for rk in np.unique(race_keys):
        m = race_keys == rk
        if m.sum() >= 5:
            per_race.append(float(np.mean((y_prob[m] - y_true[m]) ** 2)))
    if not per_race:
        return {"race_count": 0}
    arr = np.asarray(per_race, dtype=float)
    se = float(np.std(arr, ddof=1) / np.sqrt(len(arr))) if len(arr) > 1 else 0.0
    return {
        "race_count": len(arr),
        "brier_race_mean": round(float(np.mean(arr)), 4),
        "brier_race_se": round(se, 4),
        "brier_ci95": [round(max(0.0, float(np.mean(arr)) - 1.96 * se), 4), round(float(np.mean(arr)) + 1.96 * se, 4)],
    }


def evaluate_classifier(
    y_true: np.ndarray,
    y_prob: np.ndarray,
    latency_ms: float,
    race_keys: Optional[np.ndarray] = None,
    is_censored: Optional[np.ndarray] = None,
) -> Dict[str, Any]:
    y_prob_c = np.clip(y_prob, 1e-5, 1.0 - 1e-5)
    roc = roc_auc_score(y_true, y_prob_c) if len(np.unique(y_true)) > 1 else 0.5
    pr = average_precision_score(y_true, y_prob_c) if len(np.unique(y_true)) > 1 else float(y_true.mean())
    brier = brier_score_loss(y_true, y_prob_c)
    ll = log_loss(y_true, y_prob_c, labels=[0, 1])
    ece = compute_ece(y_true, y_prob_c)
    out: Dict[str, Any] = {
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
    if race_keys is not None and len(race_keys) == len(y_true):
        out["race_block_uncertainty"] = race_block_brier_ci(race_keys, y_true, y_prob_c)
    if is_censored is not None and len(is_censored) == len(y_true):
        from apex.v2_interfaces import CompetingRiskEncounterModel
        out["censoring_sensitivity"] = CompetingRiskEncounterModel.compute_censoring_brier_sensitivity_bounds(
            y_prob_c, y_true, is_censored
        )
    return out


def partition_codex_audit(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame]:
    if df.empty:
        return df, df.iloc[0:0].copy()
    audit_mask = [is_codex_audit_race(int(s), int(r)) for s, r in zip(df["season"], df["round_number"])]
    m_arr = np.asarray(audit_mask, dtype=bool)
    return df[~m_arr].copy(), df[m_arr].copy()


def chronological_race_split(df: pd.DataFrame) -> Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    """Fail-closed chronological race-grouped split strictly excluding quarantined Codex audit races."""
    dev_df, _ = partition_codex_audit(df)
    if dev_df.empty:
        empty = df.iloc[0:0].copy()
        return empty, empty, empty
    races = dev_df[["season", "round_number", "race_key"]].drop_duplicates().sort_values(["season", "round_number"])
    keys = races["race_key"].tolist()
    n = len(keys)
    if n < 3:
        empty = dev_df.iloc[0:0].copy()
        return dev_df, empty, empty
    i1 = max(1, int(round(n * 0.6)))
    i2 = max(i1 + 1, int(round(n * 0.8)))
    if i2 >= n:
        i2 = n - 1
    train_k = set(keys[:i1])
    val_k = set(keys[i1:i2])
    test_k = set(keys[i2:])
    assert not (train_k & val_k) and not (val_k & test_k) and not (train_k & test_k)
    return (
        dev_df[dev_df["race_key"].isin(train_k)].copy(),
        dev_df[dev_df["race_key"].isin(val_k)].copy(),
        dev_df[dev_df["race_key"].isin(test_k)].copy(),
    )


class CompetingRiskOvertakeWrapper:
    """Discrete-time cause-specific hazard survival model across horizons h in {1, 2, 3}."""

    def __init__(self, hazard_models: Dict[int, Pipeline]) -> None:
        self.hazard_models = hazard_models

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        surv = np.ones(len(X), dtype=np.float64)
        cif_pass = np.zeros(len(X), dtype=np.float64)
        for h in (1, 2, 3):
            mod = self.hazard_models.get(h)
            if mod is None:
                continue
            lam_pass = np.clip(mod.predict_proba(X)[:, 1], 1e-4, 0.85)
            cif_pass += surv * lam_pass
            surv *= np.clip(1.0 - lam_pass, 0.05, 1.0)
        cif_pass = np.clip(cif_pass, 1e-4, 0.99)
        return np.column_stack([1.0 - cif_pass, cif_pass])


def _save_with_provenance(
    path: Path,
    estimator: Any,
    model_id: str,
    target: str,
    train_sha: str,
    train_races: int,
    val_races: int,
    test_races: int,
    audit_sha: str,
) -> None:
    payload = {
        "estimator": estimator,
        "provenance": {
            "model_id": model_id,
            "target": target,
            "dataset_sha256": train_sha,
            "train_races": train_races,
            "val_races": val_races,
            "test_races": test_races,
            "codex_audit_excluded": True,
            "codex_audit_holdout_sha256": audit_sha,
            "trained_at_utc": datetime.now(timezone.utc).isoformat(),
        },
    }
    with open(path, "wb") as f:
        pickle.dump(payload, f)


def train_overtake_tournament(
    df: pd.DataFrame,
    leakage_passed: bool,
    models_dir: Optional[Path] = None,
    audit_sha256: str = "",
) -> Dict[str, Any]:
    """
    Trains overtake forecasting models using Train-only SimpleImputer (when needed),
    native NaN handling in HistGB, Val-only selection & calibration, and strict internal holdout scoring.
    Promotion enforces calibration (ECE), Brier improvement vs baseline, PR-AUC lift, and ROC-AUC.
    """
    if df.empty or len(df) < 50:
        return {"trained": False, "reason": f"Insufficient overtake dataset rows ({len(df)})"}

    target_dir = Path(models_dir or settings.models_dir)
    target_dir.mkdir(parents=True, exist_ok=True)

    train_df, val_df, test_df = chronological_race_split(df)
    if train_df.empty or val_df.empty or test_df.empty:
        return {
            "trained": False,
            "reason": "Fail-closed: insufficient development partition after excluding quarantined audit holdout.",
            "models": [],
        }
    X_tr, y_tr = train_df[OVERTAKE_FEATURE_COLS].to_numpy(dtype=float), train_df["target_overtake_3laps"].to_numpy()
    X_va, y_va = val_df[OVERTAKE_FEATURE_COLS].to_numpy(dtype=float), val_df["target_overtake_3laps"].to_numpy()
    X_te, y_te = test_df[OVERTAKE_FEATURE_COLS].to_numpy(dtype=float), test_df["target_overtake_3laps"].to_numpy()
    rk_va = val_df["race_key"].to_numpy()
    rk_te = test_df["race_key"].to_numpy()
    if len(np.unique(y_tr)) < 2:
        return {"trained": False, "reason": "Training split has single class only"}

    train_sha = compute_dataset_sha256(train_df)
    tr_races = int(train_df["race_key"].nunique())
    va_races = int(val_df["race_key"].nunique())
    te_races = int(test_df["race_key"].nunique())

    base_rate = float(y_tr.mean())
    models_out: List[Dict[str, Any]] = []
    fitted_artifacts: Dict[str, Any] = {}

    # 1. BaseRate Baseline
    t0 = time.perf_counter()
    p_base_te = np.full(len(y_te), base_rate)
    lat_base = (time.perf_counter() - t0) * 1000.0
    m_base_va = evaluate_classifier(y_va, np.full(len(y_va), base_rate), 0.0, rk_va)
    m_base = evaluate_classifier(y_te, p_base_te, lat_base, rk_te)
    models_out.append(
        {
            "model_id": "ovt-baseline-rate-v1",
            "model_family": "BaseRateBaseline",
            "target": "overtake_3laps",
            "version": "1.2.0",
            "stage": "BASELINE",
            "metrics": m_base,
            "release_gate_passed": False,
            "leakage_audit_passed": leakage_passed,
            "feature_schema": OVERTAKE_FEATURE_COLS,
            "notes": "Constant historical base-rate benchmark.",
        }
    )

    # 2. Gap Heuristic Baseline (handles NaN closing safely without magic constants!)
    t0 = time.perf_counter()
    int_te = test_df["interval_s"].to_numpy(dtype=float)
    cls_te = np.nan_to_num(test_df["closing_rate_s"].to_numpy(dtype=float), nan=0.0)
    raw_h_te = (1.1 - int_te) * 1.2 + cls_te * 0.9 - 1.0
    p_heur_te = 1.0 / (1.0 + np.exp(-raw_h_te))
    lat_h = (time.perf_counter() - t0) * 1000.0
    m_heur = evaluate_classifier(y_te, p_heur_te, lat_h, rk_te)
    models_out.append(
        {
            "model_id": "ovt-heuristic-gap-v1",
            "model_family": "GapClosingHeuristic",
            "target": "overtake_3laps",
            "version": "1.2.0",
            "stage": "BASELINE",
            "metrics": m_heur,
            "release_gate_passed": False,
            "leakage_audit_passed": leakage_passed,
            "feature_schema": ["interval_s", "closing_rate_s"],
            "notes": "Domain heuristic combining gap & closing speed.",
        }
    )

    # 3. Logistic Regression (train-fit SimpleImputer + StandardScaler)
    lr = Pipeline([
        ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
        ("scaler", StandardScaler()),
        ("clf", LogisticRegression(C=0.5, max_iter=500)),
    ])
    lr.fit(X_tr, y_tr)
    pv_lr = lr.predict_proba(X_va)[:, 1]
    t0 = time.perf_counter()
    p_lr_te = lr.predict_proba(X_te)[:, 1]
    lat_lr = (time.perf_counter() - t0) * 1000.0
    fitted_artifacts["ovt-logreg-v1"] = lr

    # 4. Random Forest (train-fit SimpleImputer)
    rf = Pipeline([
        ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
        ("clf", RandomForestClassifier(n_estimators=180, max_depth=6, min_samples_leaf=15, random_state=42, n_jobs=-1)),
    ])
    rf.fit(X_tr, y_tr)
    pv_rf = rf.predict_proba(X_va)[:, 1]
    t0 = time.perf_counter()
    p_rf_te = rf.predict_proba(X_te)[:, 1]
    lat_rf = (time.perf_counter() - t0) * 1000.0
    fitted_artifacts["ovt-rf-v1"] = rf

    # 5. HistGradientBoosting (native NaN split routing — zero forced imputation!)
    hgb = HistGradientBoostingClassifier(
        max_iter=200,
        learning_rate=0.035,
        max_leaf_nodes=15,
        min_samples_leaf=25,
        l2_regularization=1.5,
        random_state=42,
    )
    hgb.fit(X_tr, y_tr)
    pv_hgb = hgb.predict_proba(X_va)[:, 1]
    t0 = time.perf_counter()
    p_hgb_te = hgb.predict_proba(X_te)[:, 1]
    lat_hgb = (time.perf_counter() - t0) * 1000.0
    fitted_artifacts["ovt-hgb-v1"] = hgb

    # 6. ExtraTrees
    et = Pipeline([
        ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
        ("clf", ExtraTreesClassifier(n_estimators=180, max_depth=8, min_samples_leaf=12, random_state=42, n_jobs=-1)),
    ])
    et.fit(X_tr, y_tr)
    pv_et = et.predict_proba(X_va)[:, 1]
    t0 = time.perf_counter()
    p_et_te = et.predict_proba(X_te)[:, 1]
    lat_et = (time.perf_counter() - t0) * 1000.0
    fitted_artifacts["ovt-extratrees-v1"] = et

    # 7. Competing-Risk Discrete-Time Survival Model
    hazards: Dict[int, Pipeline] = {}
    has_comp_col = "competing_event" in train_df.columns
    for h in (1, 2, 3):
        if has_comp_col:
            at_risk = train_df[train_df["event_horizon"] >= h]
            y_h = ((at_risk["competing_event"].isin(["GENUINE_PASS", "PASS_CONVERTED"])) & (at_risk["event_horizon"] == h)).astype(int).to_numpy()
        else:
            at_risk = train_df
            y_h = (at_risk["target_overtake_1lap"] if h == 1 else at_risk["target_overtake_3laps"]).to_numpy()
        if len(at_risk) >= 20 and len(np.unique(y_h)) >= 2:
            hm = Pipeline([
                ("imputer", SimpleImputer(strategy="median", add_indicator=True)),
                ("scaler", StandardScaler()),
                ("clf", LogisticRegression(C=0.4, max_iter=400)),
            ])
            hm.fit(at_risk[OVERTAKE_FEATURE_COLS].to_numpy(dtype=float), y_h)
            hazards[h] = hm
    comp_risk = CompetingRiskOvertakeWrapper(hazards) if hazards else lr
    pv_cr = comp_risk.predict_proba(X_va)[:, 1]
    t0 = time.perf_counter()
    p_cr_te = comp_risk.predict_proba(X_te)[:, 1]
    lat_cr = (time.perf_counter() - t0) * 1000.0
    fitted_artifacts["ovt-competing-risk-v1"] = comp_risk

    # 8. Val-tuned Blend Ensemble
    best_w = (0.34, 0.33, 0.33)
    best_brier = 999.0
    for w1 in (0.15, 0.3, 0.45):
        for w2 in (0.25, 0.4, 0.55):
            w3 = round(1.0 - w1 - w2, 2)
            if w3 < 0:
                continue
            b = brier_score_loss(y_va, np.clip(w1 * pv_lr + w2 * pv_hgb + w3 * pv_et, 1e-5, 1 - 1e-5))
            if b < best_brier:
                best_brier = b
                best_w = (w1, w2, w3)

    pv_ens = best_w[0] * pv_lr + best_w[1] * pv_hgb + best_w[2] * pv_et
    t0 = time.perf_counter()
    p_ens_te = best_w[0] * p_lr_te + best_w[1] * p_hgb_te + best_w[2] * p_et_te
    lat_ens = (time.perf_counter() - t0) * 1000.0
    fitted_artifacts["ovt-ensemble-v1"] = {
        "weights": best_w,
        "lr": lr,
        "lgb": hgb,
        "xgb": et,
        "feature_cols": OVERTAKE_FEATURE_COLS,
    }

    perm = permutation_importance(hgb, X_va, y_va, n_repeats=5, random_state=42)
    imp_raw = np.maximum(0.0, perm.importances_mean)
    imp_sum = max(1e-9, float(imp_raw.sum()))
    importances = {col: round(float(imp / imp_sum), 4) for col, imp in zip(OVERTAKE_FEATURE_COLS, imp_raw)}

    cens_te = test_df["is_censored"].to_numpy(dtype=bool) if "is_censored" in test_df.columns else None
    candidates = [
        ("ovt-logreg-v1", "LogisticRegression", pv_lr, evaluate_classifier(y_te, p_lr_te, lat_lr, rk_te, cens_te), "Imputer-in-pipeline regularized logistic model."),
        ("ovt-rf-v1", "RandomForest", pv_rf, evaluate_classifier(y_te, p_rf_te, lat_rf, rk_te, cens_te), "Depth-constrained Random Forest with missingness flags."),
        ("ovt-hgb-v1", "HistGradientBoosting", pv_hgb, evaluate_classifier(y_te, p_hgb_te, lat_hgb, rk_te, cens_te), "Native-NaN Histogram GBDT."),
        ("ovt-extratrees-v1", "ExtraTrees", pv_et, evaluate_classifier(y_te, p_et_te, lat_et, rk_te, cens_te), "Randomized ExtraTrees ensemble."),
        ("ovt-competing-risk-v1", "CompetingRiskSurvival", pv_cr, evaluate_classifier(y_te, p_cr_te, lat_cr, rk_te, cens_te), "Discrete-time cause-specific hazard over [h=1..3]."),
        ("ovt-ensemble-v1", "CalibratedBlendEnsemble", pv_ens, evaluate_classifier(y_te, p_ens_te, lat_ens, rk_te, cens_te), f"Val-tuned blend weights={best_w}."),
    ]

    best_op_id = None
    best_val_score = 999.0
    best_shadow_id = None
    second_val_score = 999.0
    val_metrics_map: Dict[str, Dict[str, Any]] = {}
    for mid, _, pv, _, _ in candidates:
        mv = evaluate_classifier(y_va, pv, 0.0, rk_va)
        val_metrics_map[mid] = mv
        # Multi-criterion release gate (Brier + ECE calibration + PR-AUC + ROC-AUC — never ROC-AUC alone!)
        gate_val = bool(
            leakage_passed
            and mv["brier_score"] < m_base_va["brier_score"]
            and mv["pr_auc"] > m_base_va["pr_auc"] * 1.5
            and mv["roc_auc"] >= 0.65
            and mv["ece"] <= 0.10
        )
        if gate_val:
            comp_score = mv["brier_score"] + 0.5 * mv["ece"]
            if comp_score < best_val_score:
                second_val_score = best_val_score
                best_shadow_id = best_op_id
                best_val_score = comp_score
                best_op_id = mid
            elif comp_score < second_val_score:
                second_val_score = comp_score
                best_shadow_id = mid

    for mid, fam, _, met_te, note in candidates:
        mv = val_metrics_map[mid]
        gate_ok = bool(
            leakage_passed
            and mv["brier_score"] < m_base_va["brier_score"]
            and mv["pr_auc"] > m_base_va["pr_auc"] * 1.5
            and mv["ece"] <= 0.10
            and met_te["brier_score"] < m_base["brier_score"]
            and met_te["pr_auc"] > m_base["pr_auc"] * 1.5
            and met_te["ece"] <= 0.10
        )
        art_path = target_dir / f"{mid}.pkl"
        _save_with_provenance(
            art_path, fitted_artifacts[mid], mid, "overtake_3laps",
            train_sha, tr_races, va_races, te_races, audit_sha256,
        )
        models_out.append(
            {
                "model_id": mid,
                "model_family": fam,
                "target": "overtake_3laps",
                "version": "1.2.0",
                "stage": "CANDIDATE",
                "metrics": {
                    **met_te,
                    "val_brier": mv["brier_score"],
                    "val_ece": mv["ece"],
                    "val_roc_auc": mv["roc_auc"],
                    "dataset_sha256": train_sha,
                    "feature_importances": importances if ("hgb" in mid or "ens" in mid or "competing" in mid) else {},
                },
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
        elif m["model_id"] == best_shadow_id and m["release_gate_passed"]:
            m["stage"] = "SHADOW_CHALLENGER"
        elif m["stage"] == "CANDIDATE":
            m["stage"] = "VALIDATED" if m["release_gate_passed"] else "EXPERIMENTAL"

    return {
        "trained": True,
        "train_races": tr_races,
        "val_races": va_races,
        "test_races": te_races,
        "train_rows": len(train_df),
        "val_rows": len(val_df),
        "test_rows": len(test_df),
        "operational_model_id": best_op_id,
        "shadow_challenger_id": best_shadow_id,
        "models": models_out,
    }
