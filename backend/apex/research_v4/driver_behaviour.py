"""Module 3: Laplace Empirical-Bayes Hierarchical Driver Attacking & Defending Model (APEX V4.1).

V4.1 Audit Correction (P1 #16):
- V4 used fixed ridge penalties (`l2_driver=3.0`) while calling the model hierarchical.
- V4.1 implements **genuine Empirical-Bayes Variance Component Estimation (Laplace-EM / MacKay
  evidence updates)** estimating separate group-level random-effect variances:
      sigma^2_att, sigma^2_def, sigma^2_car, sigma^2_circuit
  directly from the training data via:
      sigma^2_g^{(t+1)} = ( ||u_g||_2^2 + tr(Sigma_{gg}) ) / n_g
  where Sigma = (X^T W X + P)^{-1} is the Laplace posterior covariance!
- Explicitly supports `fit_empirical_bayes=False` (ridge fixed-effect mode, clearly labelled
  `RIDGE_FIXED_EFFECT_LOGIT` rather than hierarchical!).
- Handles unseen drivers and unseen constructors cleanly: returns prior mean 0.0 with full
  estimated random-effect prior SD `sqrt(sigma^2_g)` and `is_unseen=True` flag.
"""
from __future__ import annotations
import math
from typing import Any
import numpy as np
import pandas as pd
from scipy.optimize import minimize
from apex.research_v4.contracts import brier_score, expected_calibration_error, log_loss_binary, validate_required_columns


class HierarchicalDriverBehaviourModel:
    CONTEXT_COLS = ("gap_s", "tyre_age_delta", "relative_car_pace_s", "overtaking_aid_eligible")

    def __init__(
        self,
        l2_context: float = 0.5,
        init_var_car: float = 0.65,
        init_var_circuit: float = 0.65,
        init_var_att: float = 0.35,
        init_var_def: float = 0.35,
        fit_empirical_bayes: bool = True,
        em_iters: int = 8,
    ):
        self.l2_context = l2_context
        self.fit_empirical_bayes = fit_empirical_bayes
        self.em_iters = em_iters
        self.variance_components: dict[str, float] = {
            "car": init_var_car, "circuit": init_var_circuit,
            "driver_attack": init_var_att, "driver_defend": init_var_def,
        }
        self._drivers: list[str] = []
        self._constructors: list[str] = []
        self._circuits: list[str] = []
        self._theta: np.ndarray | None = None
        self._se: np.ndarray | None = None
        self._x_mean: np.ndarray | None = None
        self._x_std: np.ndarray | None = None
        self._context_only_theta: np.ndarray | None = None
        self._unpooled_att: dict[str, float] = {}
        self._unpooled_def: dict[str, float] = {}
        self._global_rate: float = 0.5

    def _build_design(self, df: pd.DataFrame, include_drivers: bool = True) -> np.ndarray:
        validate_required_columns(df, list(self.CONTEXT_COLS), "M3._build_design")
        for col in ("attacker_constructor", "defender_constructor", "circuit_id"):
            if col not in df.columns:
                raise KeyError(f"[M3._build_design] Missing column '{col}'.")
        if include_drivers:
            for col in ("attacker_id", "defender_id"):
                if col not in df.columns:
                    raise KeyError(f"[M3._build_design] Missing column '{col}'.")
        n = len(df)
        X_ctx = (df[list(self.CONTEXT_COLS)].values.astype(float) - self._x_mean) / self._x_std
        n_c, n_k, n_d = len(self._constructors), len(self._circuits), len(self._drivers)
        c_idx = {c: i for i, c in enumerate(self._constructors)}
        k_idx = {k: i for i, k in enumerate(self._circuits)}
        d_idx = {d: i for i, d in enumerate(self._drivers)}

        M_car = np.zeros((n, n_c), dtype=float)
        M_circ = np.zeros((n, n_k), dtype=float)
        for i, (_, r) in enumerate(df.iterrows()):
            ac, dc, ck = str(r["attacker_constructor"]), str(r["defender_constructor"]), str(r["circuit_id"])
            if ac in c_idx: M_car[i, c_idx[ac]] += 1.0
            if dc in c_idx: M_car[i, c_idx[dc]] -= 1.0
            if ck in k_idx: M_circ[i, k_idx[ck]] = 1.0

        cols = [np.ones((n, 1)), X_ctx, M_car, M_circ]
        if include_drivers:
            M_att = np.zeros((n, n_d), dtype=float)
            M_def = np.zeros((n, n_d), dtype=float)
            for i, (_, r) in enumerate(df.iterrows()):
                ad, dd = str(r["attacker_id"]), str(r["defender_id"])
                if ad in d_idx: M_att[i, d_idx[ad]] = 1.0
                if dd in d_idx: M_def[i, d_idx[dd]] = -1.0
            cols.extend([M_att, M_def])
        return np.hstack(cols)

    def _fit_laplace_mode(self, X: np.ndarray, y: np.ndarray, penalties: np.ndarray, w_init: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray]:
        def loss_and_grad(w: np.ndarray) -> tuple[float, np.ndarray]:
            z = np.clip(X @ w, -20.0, 20.0)
            p = 1.0 / (1.0 + np.exp(-z))
            nll = -np.sum(y * np.log(np.clip(p, 1e-12, 1.0)) + (1.0 - y) * np.log(np.clip(1.0 - p, 1e-12, 1.0)))
            reg = 0.5 * np.sum(penalties * (w ** 2))
            grad = X.T @ (p - y) + penalties * w
            return float(nll + reg), grad

        w0 = np.zeros(X.shape[1]) if w_init is None else w_init
        w_hat = minimize(loss_and_grad, w0, jac=True, method="L-BFGS-B", options={"maxiter": 300}).x
        z = np.clip(X @ w_hat, -20.0, 20.0)
        p = 1.0 / (1.0 + np.exp(-z))
        H = (X.T * (p * (1.0 - p))) @ X + np.diag(penalties + 1e-6)
        cov = np.linalg.inv(H)
        return w_hat, cov

    def fit(self, train_df: pd.DataFrame) -> dict[str, Any]:
        validate_required_columns(train_df, list(self.CONTEXT_COLS) + ["outcome_converted"], "M3.fit")
        self._drivers = sorted(set(train_df["attacker_id"].astype(str)) | set(train_df["defender_id"].astype(str)))
        self._constructors = sorted(set(train_df["attacker_constructor"].astype(str)) | set(train_df["defender_constructor"].astype(str)))
        self._circuits = sorted(set(train_df["circuit_id"].astype(str)))

        raw_ctx = train_df[list(self.CONTEXT_COLS)].values.astype(float)
        self._x_mean = np.mean(raw_ctx, axis=0)
        self._x_std = np.maximum(1e-6, np.std(raw_ctx, axis=0))
        y = train_df["outcome_converted"].values.astype(float)
        self._global_rate = float(np.mean(y))

        X_full = self._build_design(train_df, include_drivers=True)
        n_ctx, n_c, n_k, n_d = len(self.CONTEXT_COLS), len(self._constructors), len(self._circuits), len(self._drivers)
        s_car = slice(1 + n_ctx, 1 + n_ctx + n_c)
        s_circ = slice(s_car.stop, s_car.stop + n_k)
        s_att = slice(s_circ.stop, s_circ.stop + n_d)
        s_def = slice(s_att.stop, s_att.stop + n_d)

        vc = dict(self.variance_components)
        w_cur = np.zeros(X_full.shape[1])
        iters = self.em_iters if self.fit_empirical_bayes else 1
        cov = np.eye(X_full.shape[1])

        for _ in range(iters):
            pen = np.concatenate([
                [1e-4],
                np.full(n_ctx, self.l2_context),
                np.full(n_c, 1.0 / max(0.02, vc["car"])),
                np.full(n_k, 1.0 / max(0.02, vc["circuit"])),
                np.full(n_d, 1.0 / max(0.02, vc["driver_attack"])),
                np.full(n_d, 1.0 / max(0.02, vc["driver_defend"])),
            ])
            w_cur, cov = self._fit_laplace_mode(X_full, y, pen, w_init=w_cur)
            if self.fit_empirical_bayes:
                diag_c = np.diag(cov)
                # Laplace-EM variance component M-step: sigma^2_g = (||u_g||^2 + tr(Sigma_gg)) / n_g
                vc["car"] = float(np.clip((np.sum(w_cur[s_car] ** 2) + np.sum(diag_c[s_car])) / max(1, n_c), 0.02, 4.0))
                vc["circuit"] = float(np.clip((np.sum(w_cur[s_circ] ** 2) + np.sum(diag_c[s_circ])) / max(1, n_k), 0.02, 4.0))
                vc["driver_attack"] = float(np.clip((np.sum(w_cur[s_att] ** 2) + np.sum(diag_c[s_att])) / max(1, n_d), 0.02, 4.0))
                vc["driver_defend"] = float(np.clip((np.sum(w_cur[s_def] ** 2) + np.sum(diag_c[s_def])) / max(1, n_d), 0.02, 4.0))

        self.variance_components = {k: round(v, 5) for k, v in vc.items()}
        self._theta = w_cur
        self._se = np.sqrt(np.maximum(1e-9, np.diag(cov)))

        # Baseline A: Car + Circuit + Tyre Context-Only (using matching variance components)
        X_co = self._build_design(train_df, include_drivers=False)
        pen_co = np.concatenate([[1e-4], np.full(n_ctx, self.l2_context), np.full(n_c, 1.0 / max(0.02, vc["car"])), np.full(n_k, 1.0 / max(0.02, vc["circuit"]))])
        self._context_only_theta, _ = self._fit_laplace_mode(X_co, y, pen_co)

        # Baseline B: Unpooled raw driver conversion/retention rates
        for d in self._drivers:
            att_y = train_df.loc[train_df["attacker_id"] == d, "outcome_converted"].values
            def_y = train_df.loc[train_df["defender_id"] == d, "outcome_converted"].values
            self._unpooled_att[d] = float(np.mean(att_y)) if len(att_y) else self._global_rate
            self._unpooled_def[d] = float(1.0 - np.mean(def_y)) if len(def_y) else (1.0 - self._global_rate)

        return {
            "n_train": int(len(train_df)),
            "estimation_method": "LAPLACE_EMPIRICAL_BAYES_HIERARCHICAL_LOGIT" if self.fit_empirical_bayes else "RIDGE_FIXED_EFFECT_LOGIT",
            "estimated_variance_components": dict(self.variance_components),
            "drivers": n_d, "constructors": n_c, "circuits": n_k,
        }

    def get_driver_profile(self, driver_id: str) -> dict[str, Any]:
        """Retrieve posterior profile for seen driver OR prior-shrunk profile for unseen rookie/substitute."""
        if self._theta is None or self._se is None:
            raise RuntimeError("Model not fitted.")
        profs = self.get_driver_profiles()
        if driver_id in profs:
            return {**profs[driver_id], "is_unseen_driver": False}
        att_sd = math.sqrt(self.variance_components["driver_attack"])
        def_sd = math.sqrt(self.variance_components["driver_defend"])
        return {
            "attacking_log_odds": 0.0,
            "attacking_se": round(att_sd, 4),
            "attacking_ci95": [round(-1.96 * att_sd, 4), round(1.96 * att_sd, 4)],
            "defending_log_odds": 0.0,
            "defending_se": round(def_sd, 4),
            "defending_ci95": [round(-1.96 * def_sd, 4), round(1.96 * def_sd, 4)],
            "net_racecraft_index": 0.0,
            "is_unseen_driver": True,
        }

    def get_driver_profiles(self) -> dict[str, dict[str, Any]]:
        if self._theta is None or self._se is None:
            raise RuntimeError("Model not fitted.")
        offset = 1 + len(self.CONTEXT_COLS) + len(self._constructors) + len(self._circuits)
        n_d = len(self._drivers)
        profiles = {}
        for i, d in enumerate(self._drivers):
            a_hat, a_se = float(self._theta[offset + i]), float(self._se[offset + i])
            d_hat, d_se = float(self._theta[offset + n_d + i]), float(self._se[offset + n_d + i])
            profiles[d] = {
                "attacking_log_odds": round(a_hat, 4),
                "attacking_se": round(a_se, 4),
                "attacking_ci95": [round(a_hat - 1.96 * a_se, 4), round(a_hat + 1.96 * a_se, 4)],
                "defending_log_odds": round(d_hat, 4),
                "defending_se": round(d_se, 4),
                "defending_ci95": [round(d_hat - 1.96 * d_se, 4), round(d_hat + 1.96 * d_se, 4)],
                "net_racecraft_index": round(a_hat + d_hat, 4),
            }
        return profiles

    def predict_proba(self, df: pd.DataFrame) -> np.ndarray:
        X = self._build_design(df, include_drivers=True)
        return 1.0 / (1.0 + np.exp(-np.clip(X @ self._theta, -20.0, 20.0)))

    def benchmark_vs_baselines(self, test_df: pd.DataFrame) -> dict[str, Any]:
        y = test_df["outcome_converted"].values.astype(float)
        p_full = self.predict_proba(test_df)
        X_co = self._build_design(test_df, include_drivers=False)
        p_ctx = 1.0 / (1.0 + np.exp(-np.clip(X_co @ self._context_only_theta, -20.0, 20.0)))
        p_unp = np.array([
            0.5 * self._unpooled_att.get(str(r["attacker_id"]), self._global_rate)
            + 0.5 * (1.0 - self._unpooled_def.get(str(r["defender_id"]), 1.0 - self._global_rate))
            for _, r in test_df.iterrows()
        ])
        b_full, b_ctx, b_unp = brier_score(y, p_full), brier_score(y, p_ctx), brier_score(y, p_unp)
        return {
            "test_n": int(len(y)),
            "estimation_method": "LAPLACE_EMPIRICAL_BAYES_HIERARCHICAL_LOGIT" if self.fit_empirical_bayes else "RIDGE_FIXED_EFFECT_LOGIT",
            "estimated_variance_components": dict(self.variance_components),
            "hierarchical_driver_brier": round(b_full, 4),
            "context_car_circuit_only_brier": round(b_ctx, 4),
            "unpooled_raw_driver_brier": round(b_unp, 4),
            "hierarchical_log_loss": round(log_loss_binary(y, p_full), 4),
            "context_only_log_loss": round(log_loss_binary(y, p_ctx), 4),
            "hierarchical_ece": expected_calibration_error(y, p_full),
            "beats_context_only": bool(b_full < b_ctx),
            "beats_unpooled": bool(b_full < b_unp),
        }


# Explicit descriptive alias reflecting exact estimation method
LaplaceEmpiricalBayesDriverModel = HierarchicalDriverBehaviourModel
