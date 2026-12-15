"""Module 2: Defensive Retention & Competing Encounter Outcomes (APEX V4.1).

V4.1 Audit Corrections (P0 #1, P0 #2, P0 #4, P0 #5, P1 #14):
1. Includes BOTH `attacker_skill_index` and `defender_skill_index` (backward-compatible if
   `attacker_skill_index` is absent from legacy synthetic training data; defaults to 0.0 only
   when explicitly omitted from `feature_cols`).
2. Fits a genuine **Bootstrap Parameter Ensemble** (`n_boot_ensemble`, race-clustered when
   `race_id` column is present) so `UnifiedApexPredictor` receives genuine epistemic uncertainty
   instead of fabricated ±0.03 offsets!
3. Corrects **IPCW Calibration Evaluation** (`evaluate_ipcw_vs_aalen_johansen`):
   - Uses **IPCW-weighted ECE** (`weighted_expected_calibration_error`) instead of unweighted ECE!
   - Uses exact discrete-time convention: at each step t in 1..T, competing events precede
     right-censoring; Kaplan-Meier censoring survival G(t) = P(C > t) is estimated on the
     evaluation cohort (or training cohort when `censoring_km_source="train"`), with explicit
     documentation of the non-informative censoring assumption C _|_ T.
   - Properly treats censoring at EVERY horizon step t in {1, ..., T}:
       * Censored at t < T: status at T is unobserved -> IPCW weight = 0.
       * Event of cause k at t <= T: observed -> IPCW weight = 1 / G(t - 1), y = I(k == target).
       * Censored at t == T (after surviving all T steps without an event): observed to have
         experienced NO event through step T -> IPCW weight = 1 / G(T - 1), y = 0.
4. Documents the IIA proportional-rescaling approximation of `external_pit_hazard_override`.
"""
from __future__ import annotations
from typing import Any
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from apex.research_v4.contracts import validate_required_columns, weighted_expected_calibration_error


class DefensiveCompetingRiskModel:
    CAUSES = ("PASS_CONVERTED", "DEFENDED_RETAINED", "PIT_STOP_ABORT", "SC_OR_INCIDENT_ABORT")
    CENSORED_LABEL = "CENSORED"
    DEFAULT_FEATURES = (
        "gap_s", "closing_rate_mps", "tyre_age_delta", "defender_tyre_age",
        "overtaking_aid_eligible", "attacker_skill_index", "defender_skill_index",
    )
    STEP_LABELS = ("next_corner", "next_sector", "next_lap", "next_3_laps")

    def __init__(self, max_steps: int = 4, c_reg: float = 1.0, n_boot_ensemble: int = 15, seed: int = 42):
        self.max_steps = max_steps
        self.c_reg = c_reg
        self.n_boot_ensemble = max(0, int(n_boot_ensemble))
        self.seed = seed
        self._model: Pipeline | None = None
        self._boot_models: list[Pipeline] = []
        self._feature_cols: list[str] = list(self.DEFAULT_FEATURES)
        self._aj_marginal_cif: dict[str, list[float]] = {}
        self._km_censor_g_train: dict[int, float] = {}

    def _expand(self, df: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
        validate_required_columns(df, self._feature_cols + ["duration_steps"], "M2._expand")
        if "event_cause" not in df.columns:
            raise KeyError("[M2._expand] Missing required column 'event_cause'.")
        Xr, yr = [], []
        for _, row in df.iterrows():
            dur = max(1, min(self.max_steps, int(row["duration_steps"])))
            cause = str(row["event_cause"])
            if cause == self.CENSORED_LABEL:
                final_code = 0
            elif cause in self.CAUSES:
                final_code = self.CAUSES.index(cause) + 1
            else:
                raise ValueError(f"Unknown encounter cause: {cause}")
            bf = [float(row[c]) for c in self._feature_cols]
            for s in range(1, dur + 1):
                Xr.append(bf + [float(s), float(s * s)])
                yr.append(final_code if s == dur else 0)
        return np.array(Xr, dtype=float), np.array(yr, dtype=int)

    def _fit_km_censoring_survival(self, df: pd.DataFrame) -> dict[int, float]:
        """Discrete-time Kaplan-Meier G(t) = P(C > t) under convention: events at step t precede censoring at step t.

        At step t, subjects still at risk for censoring AFTER events at step t are:
            R_cens(t) = {i : dur_i > t} U {i : dur_i == t and cause_i == CENSORED}
        Wait: any subject who had an event at step t exited BEFORE censoring at step t!
        """
        g = 1.0
        out = {0: 1.0}
        durs = df["duration_steps"].values.astype(int)
        causes = df["event_cause"].astype(str).values
        for t in range(1, self.max_steps + 1):
            at_risk_cens = int(np.sum((durs > t) | ((durs == t) & (causes == self.CENSORED_LABEL))))
            cens_t = int(np.sum((durs == t) & (causes == self.CENSORED_LABEL)))
            if at_risk_cens > 0:
                g *= (1.0 - cens_t / at_risk_cens)
            out[t] = max(0.05, g)
        return out

    def fit(self, train_df: pd.DataFrame, feature_cols: list[str] | None = None, race_col: str | None = None) -> dict[str, Any]:
        if feature_cols is not None:
            self._feature_cols = list(feature_cols)
        else:
            # Backward compatibility: if legacy caller omitted attacker_skill_index from DataFrame, keep only present default features
            self._feature_cols = [c for c in self.DEFAULT_FEATURES if c in train_df.columns]
            req_core = [c for c in self.DEFAULT_FEATURES if c != "attacker_skill_index"]
            validate_required_columns(train_df, req_core, "M2.fit")

        Xp, yp = self._expand(train_df)
        self._model = Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(C=self.c_reg, max_iter=500)),
        ]).fit(Xp, yp)

        # Fit genuine bootstrap ensemble for epistemic uncertainty estimation (race-clustered if race_col given!)
        self._boot_models = []
        if self.n_boot_ensemble > 0 and len(train_df) >= 20:
            rng = np.random.default_rng(self.seed)
            use_clusters = race_col is not None and race_col in train_df.columns and train_df[race_col].nunique() >= 2
            if use_clusters:
                uniq_r = train_df[race_col].unique()
                r_groups = {r: train_df[train_df[race_col] == r] for r in uniq_r}
            for _ in range(self.n_boot_ensemble):
                if use_clusters:
                    drawn = rng.choice(uniq_r, size=len(uniq_r), replace=True)
                    bdf = pd.concat([r_groups[r] for r in drawn], ignore_index=True)
                else:
                    idx = rng.integers(0, len(train_df), size=len(train_df))
                    bdf = train_df.iloc[idx].reset_index(drop=True)
                Xb, yb = self._expand(bdf)
                if len(np.unique(yb)) >= 2:
                    bm = Pipeline([
                        ("scaler", StandardScaler()),
                        ("clf", LogisticRegression(C=self.c_reg, max_iter=400)),
                    ]).fit(Xb, yb)
                    self._boot_models.append(bm)

        self._km_censor_g_train = self._fit_km_censoring_survival(train_df)

        # Non-parametric Aalen-Johansen baseline CIF
        surv = 1.0
        run = {c: 0.0 for c in self.CAUSES}
        self._aj_marginal_cif = {c: [] for c in self.CAUSES}
        for t in range(1, self.max_steps + 1):
            ar = int(np.sum(train_df["duration_steps"] >= t))
            hs = 0.0
            for c in self.CAUSES:
                ev = int(np.sum((train_df["duration_steps"] == t) & (train_df["event_cause"] == c)))
                h_ct = (ev / ar) if ar > 0 else 0.0
                run[c] += surv * h_ct
                self._aj_marginal_cif[c].append(round(run[c], 6))
                hs += h_ct
            surv = max(0.0, surv * (1.0 - min(1.0, hs)))

        return {
            "person_period_rows": int(len(yp)),
            "features_fitted": list(self._feature_cols),
            "bootstrap_ensemble_members": len(self._boot_models),
            "censoring_rate": round(float(np.mean(train_df["event_cause"] == self.CENSORED_LABEL)), 4),
            "aalen_johansen_cif": self._aj_marginal_cif,
        }

    def _predict_single_pipeline(
        self, pipe: Pipeline, bf: list[float], external_pit_hazard_override: list[float] | None = None
    ) -> tuple[dict[str, list[float]], float, list[float], list[float], float]:
        classes = list(pipe.named_steps["clf"].classes_)
        surv = 1.0
        run = {c: 0.0 for c in self.CAUSES}
        cif = {c: [] for c in self.CAUSES}
        retention_marginal, retention_track_cond = [], []
        max_err = 0.0

        for s in range(1, self.max_steps + 1):
            probs = pipe.predict_proba(np.array([bf + [float(s), float(s * s)]]))[0]
            pm = {cls: float(pr) for cls, pr in zip(classes, probs)}
            h_map = {c: pm.get(idx, 0.0) for idx, c in enumerate(self.CAUSES, start=1)}
            h_stay = pm.get(0, max(0.0, 1.0 - sum(h_map.values())))

            if external_pit_hazard_override is not None and (s - 1) < len(external_pit_hazard_override):
                h_pit_new = max(0.0, min(0.95, float(external_pit_hazard_override[s - 1])))
                other_sum = h_stay + h_map["PASS_CONVERTED"] + h_map["DEFENDED_RETAINED"] + h_map["SC_OR_INCIDENT_ABORT"]
                scale = (1.0 - h_pit_new) / max(1e-9, other_sum)
                h_map["PIT_STOP_ABORT"] = h_pit_new
                h_map["PASS_CONVERTED"] *= scale
                h_map["DEFENDED_RETAINED"] *= scale
                h_map["SC_OR_INCIDENT_ABORT"] *= scale

            h_sum = sum(h_map.values())
            for c in self.CAUSES:
                run[c] += surv * h_map[c]
                cif[c].append(round(run[c], 6))
            surv = surv * max(0.0, 1.0 - h_sum)
            max_err = max(max_err, abs(sum(run.values()) + surv - 1.0))

            retention_marginal.append(round(1.0 - run["PASS_CONVERTED"], 6))
            non_abort = max(1e-6, 1.0 - run["PIT_STOP_ABORT"] - run["SC_OR_INCIDENT_ABORT"])
            retention_track_cond.append(round(min(1.0, (run["DEFENDED_RETAINED"] + surv) / non_abort), 6))

        return cif, surv, retention_marginal, retention_track_cond, max_err

    def predict_outcomes(
        self,
        features: dict[str, Any],
        external_pit_hazard_override: list[float] | None = None,
        return_ensemble: bool = False,
    ) -> dict[str, Any]:
        if self._model is None:
            raise RuntimeError("DefensiveCompetingRiskModel not fitted.")
        validate_required_columns(features, self._feature_cols, "M2.predict_outcomes")
        bf = [float(features[c]) for c in self._feature_cols]
        cif, surv, ret_m, ret_c, max_err = self._predict_single_pipeline(self._model, bf, external_pit_hazard_override)

        out: dict[str, Any] = {
            "steps": list(range(1, self.max_steps + 1)),
            "step_labels": list(self.STEP_LABELS[: self.max_steps]),
            "cumulative_incidence": cif,
            "ongoing_survival_prob": round(surv, 6),
            "defensive_retention_marginal": ret_m,
            "defensive_retention_conditional_on_track_battle": ret_c,
            "max_simplex_conservation_error": round(max_err, 9),
            "pit_override_applied": bool(external_pit_hazard_override is not None),
            "pit_override_method": (
                "PROPORTIONAL_SIMPLEX_IIA_GRAFTING_APPROXIMATION"
                if external_pit_hazard_override is not None
                else "INTERNAL_MULTINOMIAL_HAZARD"
            ),
        }

        if return_ensemble:
            if len(self._boot_models) >= 5:
                ens_pass = [
                    self._predict_single_pipeline(bm, bf, external_pit_hazard_override)[0]["PASS_CONVERTED"][-1]
                    for bm in self._boot_models
                ]
                out["genuine_bootstrap_pass_ensemble"] = [round(float(v), 6) for v in ens_pass]
                out["epistemic_ensemble_available"] = True
            else:
                out["genuine_bootstrap_pass_ensemble"] = None
                out["epistemic_ensemble_available"] = False
        return out

    def evaluate_ipcw_vs_aalen_johansen(
        self, test_df: pd.DataFrame, censoring_km_source: str = "test"
    ) -> dict[str, Any]:
        """IPCW-weighted Brier & IPCW-weighted ECE across all 4 competing causes.

        Assumptions explicitly documented:
        - Discrete-time ordering: at step t, competing events precede right-censoring.
        - Non-informative censoring: censoring time C is independent of event time & cause (C _|_ (T, K)).
          If censoring depends on covariates X in real F1 data (e.g., race-ending laps), replace
          marginal KM G(t) with covariate-conditional G(t|X).
        - Weighting rule at evaluation horizon T = max_steps:
            * Event of any cause at t <= T: weight = 1 / G(t - 1), y = I(cause == c).
            * Censored at t < T: unobserved at T -> weight = 0.
            * Censored at t == T (survived all T steps without event): observed event-free through T -> weight = 1 / G(T - 1), y = 0.
        """
        validate_required_columns(test_df, self._feature_cols + ["duration_steps"], "M2.evaluate_ipcw")
        km_g = self._fit_km_censoring_survival(test_df) if censoring_km_source == "test" else self._km_censor_g_train

        preds = {c: [] for c in self.CAUSES}
        for _, row in test_df.iterrows():
            out = self.predict_outcomes(row.to_dict())
            for c in self.CAUSES:
                preds[c].append(out["cumulative_incidence"][c][-1])

        report: dict[str, Any] = {
            "_ipcw_assumptions": {
                "censoring_km_source": censoring_km_source,
                "km_censoring_survival_G": {str(k): round(v, 5) for k, v in km_g.items()},
                "non_informative_censoring_assumed": True,
                "ece_weighting": "IPCW_WEIGHTED_ECE",
            }
        }
        for c in self.CAUSES:
            pm = np.array(preds[c], dtype=float)
            pb = np.full(len(test_df), self._aj_marginal_cif[c][-1], dtype=float)
            ws, ys = [], []
            for _, row in test_df.iterrows():
                dur = max(1, min(self.max_steps, int(row["duration_steps"])))
                cause = str(row["event_cause"])
                if cause == self.CENSORED_LABEL and dur < self.max_steps:
                    ws.append(0.0); ys.append(0.0)
                elif cause == c:
                    ws.append(1.0 / km_g.get(dur - 1, 1.0)); ys.append(1.0)
                else:
                    # Competing cause at dur <= T OR survived through step T (censored at T after surviving step T)
                    ws.append(1.0 / km_g.get(dur - 1, 1.0)); ys.append(0.0)
            w, y = np.array(ws, dtype=float), np.array(ys, dtype=float)
            m = w > 0
            if not np.any(m):
                report[c] = {"ipcw_n": 0, "ipcw_brier": None, "ipcw_ece": None, "beats_baseline": False}
                continue
            bm = float(np.sum(w[m] * (pm[m] - y[m]) ** 2) / np.sum(w[m]))
            bb = float(np.sum(w[m] * (pb[m] - y[m]) ** 2) / np.sum(w[m]))
            w_ece = weighted_expected_calibration_error(y[m], pm[m], w[m])
            report[c] = {
                "ipcw_n": int(np.sum(m)),
                "ipcw_weight_sum": round(float(np.sum(w[m])), 2),
                "ipcw_brier": round(bm, 4),
                "aalen_johansen_brier": round(bb, 4),
                "bss_vs_aj": round(1.0 - bm / max(1e-6, bb), 4),
                "ipcw_ece": w_ece,
                "beats_baseline": bool(bm < bb),
            }
        return report
