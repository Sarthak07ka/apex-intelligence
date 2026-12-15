"""Module 1: Coherent Standalone Multi-Horizon Overtaking Forecaster (APEX V4.1).

Role Clarification (Audit P0 #4):
- M1 models the MARGINAL cause-ignoring discrete-time overtaking hazard across 4 nested horizons
  (next_corner, next_sector, next_lap, next_3_laps), where non-pass terminations (pit stops, SC)
  are treated as right-censoring rather than explicit competing risks.
- In `UnifiedApexPredictor` (M10), primary multi-horizon probabilities come from M2
  (`DefensiveCompetingRiskModel`) when competing pit/SC risks are modeled jointly, while M1 can
  be attached explicitly as a standalone diagnostic comparator (`standalone_m1_diagnostic`).
- Enforces deep recursive causal boundary & required-column validation.
"""
from __future__ import annotations
from typing import Any
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from apex.research_v4.contracts import (
    ForecastContext, brier_score, enforce_deep_causal_boundary,
    expected_calibration_error, log_loss_binary, validate_required_columns,
)

HORIZON_NAMES = ("next_corner", "next_sector", "next_lap", "next_3_laps")


class CoherentMultiHorizonOvertakeModel:
    """Discrete-time conditional-hazard survival forecaster guaranteeing strict horizon monotonicity."""

    FEATURE_COLS = (
        "gap_s", "closing_rate_mps", "tyre_age_delta", "relative_pace_delta_s",
        "overtaking_aid_eligible", "corner_exit_speed_delta_kph",
        "passing_zone_ahead_score", "traffic_ahead_flag", "wet_track_flag",
    )

    def __init__(self, c_reg: float = 1.0):
        self.c_reg = c_reg
        self._hazard_model: Pipeline | None = None
        self._indep_baselines: dict[str, Pipeline] = {}
        self._marginal_rates: dict[str, float] = {}
        self._feature_cols: list[str] = list(self.FEATURE_COLS)

    def _expand_person_period(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        validate_required_columns(df, self._feature_cols + ["event_horizon_step"], "M1._expand_person_period")
        X_rows, y_rows = [], []
        for _, row in df.iterrows():
            ev_step = int(row["event_horizon_step"])
            cens_step = int(row.get("censored_after_step", 4))
            max_u = ev_step if (1 <= ev_step <= 4) else min(4, max(1, cens_step))
            base = [float(row[c]) for c in self._feature_cols]
            for u in range(1, max_u + 1):
                one_hot_u = [1.0 if u == k else 0.0 for k in (1, 2, 3, 4)]
                inter = [float(row["gap_s"]) * (u == 1), float(row["relative_pace_delta_s"]) * float(u)]
                X_rows.append(base + one_hot_u + inter)
                y_rows.append(1 if (ev_step == u) else 0)
        return np.array(X_rows, dtype=float), np.array(y_rows, dtype=int)

    def fit(self, train_df: pd.DataFrame, feature_cols: list[str] | None = None) -> dict[str, Any]:
        if feature_cols:
            self._feature_cols = list(feature_cols)
        X_pp, y_pp = self._expand_person_period(train_df)
        self._hazard_model = Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(C=self.c_reg, max_iter=500)),
        ]).fit(X_pp, y_pp)

        X_base = train_df[self._feature_cols].values.astype(float)
        self._indep_baselines = {}
        self._marginal_rates = {}
        for h_idx, h_name in enumerate(HORIZON_NAMES, start=1):
            elig = (train_df["event_horizon_step"].between(1, h_idx)) | (train_df.get("censored_after_step", pd.Series(4, index=train_df.index)) >= h_idx)
            sub_X = X_base[elig]
            sub_y = ((train_df.loc[elig, "event_horizon_step"] >= 1) & (train_df.loc[elig, "event_horizon_step"] <= h_idx)).astype(int).values
            self._marginal_rates[h_name] = float(np.mean(sub_y)) if len(sub_y) else 0.0
            if len(np.unique(sub_y)) == 2:
                self._indep_baselines[h_name] = Pipeline([
                    ("scaler", StandardScaler()),
                    ("clf", LogisticRegression(C=self.c_reg, max_iter=400)),
                ]).fit(sub_X, sub_y)
        return {
            "person_period_rows": int(len(y_pp)),
            "positive_hazards": int(np.sum(y_pp)),
            "marginal_rates": {k: round(v, 4) for k, v in self._marginal_rates.items()},
        }

    def predict_horizons(self, features: dict[str, Any], ctx: ForecastContext | None = None, require_timestamps: bool = True) -> dict[str, Any]:
        if self._hazard_model is None:
            raise RuntimeError("CoherentMultiHorizonOvertakeModel not fitted.")
        if ctx is not None:
            enforce_deep_causal_boundary(features, ctx, require_timestamps=require_timestamps)
        validate_required_columns(features, self._feature_cols, "M1.predict_horizons")
        base = [float(features[c]) for c in self._feature_cols]
        surv = 1.0
        horizons: dict[str, float] = {}
        cond_hazards: dict[str, float] = {}
        for u, h_name in enumerate(HORIZON_NAMES, start=1):
            one_hot_u = [1.0 if u == k else 0.0 for k in (1, 2, 3, 4)]
            inter = [float(features["gap_s"]) * (u == 1), float(features["relative_pace_delta_s"]) * float(u)]
            h_u = float(np.clip(self._hazard_model.predict_proba(np.array([base + one_hot_u + inter]))[0, 1], 1e-5, 1.0 - 1e-5))
            surv *= (1.0 - h_u)
            cond_hazards[h_name] = round(h_u, 5)
            horizons[h_name] = round(1.0 - surv, 5)
        return {
            "model_role": "STANDALONE_MARGINAL_OVERTAKE_HAZARD_M1",
            "horizons": horizons,
            "conditional_interval_hazards": cond_hazards,
            "prob_no_pass_within_3_laps": round(surv, 5),
            "monotonicity_guaranteed": True,
        }

    def benchmark_vs_baselines(self, test_df: pd.DataFrame) -> dict[str, Any]:
        validate_required_columns(test_df, self._feature_cols + ["event_horizon_step"], "M1.benchmark")
        X_te = test_df[self._feature_cols].values.astype(float)
        coh_preds = {h: [] for h in HORIZON_NAMES}
        ind_preds = {h: [] for h in HORIZON_NAMES}
        for i, (_, row) in enumerate(test_df.iterrows()):
            p = self.predict_horizons(row.to_dict())["horizons"]
            for h in HORIZON_NAMES:
                coh_preds[h].append(p[h])
                if h in self._indep_baselines:
                    ind_preds[h].append(float(self._indep_baselines[h].predict_proba(X_te[i : i + 1])[0, 1]))
                else:
                    ind_preds[h].append(self._marginal_rates[h])

        coh_mat = np.column_stack([coh_preds[h] for h in HORIZON_NAMES])
        ind_mat = np.column_stack([ind_preds[h] for h in HORIZON_NAMES])
        coh_violations = int(np.sum(np.any(np.diff(coh_mat, axis=1) < -1e-9, axis=1)))
        ind_violations = int(np.sum(np.any(np.diff(ind_mat, axis=1) < -1e-9, axis=1)))

        per_horizon = {}
        for h_idx, h in enumerate(HORIZON_NAMES, start=1):
            elig = (test_df["event_horizon_step"].between(1, h_idx)) | (test_df.get("censored_after_step", pd.Series(4, index=test_df.index)) >= h_idx)
            mask = elig.values
            y_h = ((test_df.loc[elig, "event_horizon_step"] >= 1) & (test_df.loc[elig, "event_horizon_step"] <= h_idx)).astype(int).values
            p_coh = np.array(coh_preds[h])[mask]
            p_ind = np.array(ind_preds[h])[mask]
            p_clim = np.full(len(y_h), self._marginal_rates[h])
            b_coh, b_ind, b_clim = brier_score(y_h, p_coh), brier_score(y_h, p_ind), brier_score(y_h, p_clim)
            per_horizon[h] = {
                "n": int(len(y_h)),
                "coherent_survival_brier": round(b_coh, 4),
                "indep_logit_brier": round(b_ind, 4),
                "climatology_brier": round(b_clim, 4),
                "coherent_bss_vs_clim": round(1.0 - b_coh / max(1e-6, b_clim), 4),
                "coherent_ece": expected_calibration_error(y_h, p_coh),
                "coherent_log_loss": round(log_loss_binary(y_h, p_coh), 4),
            }
        return {
            "test_n": int(len(test_df)),
            "coherent_model_monotonicity_violations": coh_violations,
            "independent_logit_monotonicity_violations": ind_violations,
            "per_horizon": per_horizon,
        }
