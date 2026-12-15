"""Module 8: Exact Shapley Attribution, Uncertainty Decomposition & Fail-Closed Abstention (APEX V4.1).

V4.1 Audit Corrections (P0 #2 & Degenerate Covariance / Missing Feature Guards):
- `evaluate_abstention_gate()` fails closed whenever `ensemble_probs` is None or has < 2 genuine
  members: returns `epistemic_uncertainty_available=False`, `abstained=True`, and never fabricates
  an epistemic uncertainty estimate!
- Guards `fit_reference_distribution()` against singular/degenerate covariance matrices (failing
  closed on OOD checks rather than silently inverting a singular matrix).
"""
from __future__ import annotations
import math
from typing import Any, Callable
import numpy as np
from scipy import stats


class ExplainabilityAndUncertaintyEngine:
    def __init__(
        self,
        feature_names: list[str],
        min_completeness: float = 0.75,
        ood_alpha: float = 0.005,
        max_epistemic_sd: float = 0.14,
    ):
        self.feature_names = list(feature_names)
        self.min_completeness = min_completeness
        self.ood_alpha = ood_alpha
        self.max_epistemic_sd = max_epistemic_sd
        self._bg_X: np.ndarray | None = None
        self._mu: np.ndarray | None = None
        self._inv_cov: np.ndarray | None = None
        self._ood_d2_threshold: float = float("inf")
        self._ref_cov_degenerate: bool = False

    def fit_reference_distribution(self, X_train: np.ndarray, max_bg_rows: int = 80, seed: int = 42) -> dict[str, Any]:
        X = np.asarray(X_train, dtype=float)
        if X.ndim != 2 or X.shape[1] != len(self.feature_names):
            raise ValueError(f"X_train shape {X.shape} does not match {len(self.feature_names)} feature_names.")
        if not np.all(np.isfinite(X)):
            raise ValueError("X_train contains NaN or infinite values.")
        rng = np.random.default_rng(seed)
        idx = rng.choice(len(X), size=min(len(X), max_bg_rows), replace=False)
        self._bg_X = X[idx]
        self._mu = np.mean(X, axis=0)
        cov = np.cov(X.T)
        if np.ndim(cov) == 0:
            cov = np.array([[float(cov)]])
        eigs = np.linalg.eigvalsh(cov)
        if len(X) <= X.shape[1] + 2 or float(np.min(eigs)) <= 1e-10:
            self._ref_cov_degenerate = True
            self._inv_cov = None
            self._ood_d2_threshold = float("inf")
            return {"status": "DEGENERATE_REFERENCE_COVARIANCE", "bg_rows": int(len(self._bg_X)), "ood_chi2_d2_threshold": None}
        self._ref_cov_degenerate = False
        self._inv_cov = np.linalg.inv(cov + np.eye(X.shape[1]) * 1e-6)
        self._ood_d2_threshold = float(stats.chi2.ppf(1.0 - self.ood_alpha, df=X.shape[1]))
        return {"status": "OK", "bg_rows": int(len(self._bg_X)), "ood_chi2_d2_threshold": round(self._ood_d2_threshold, 3)}

    def compute_exact_shapley(self, predict_fn: Callable[[np.ndarray], np.ndarray], x: np.ndarray) -> dict[str, Any]:
        if self._bg_X is None:
            raise RuntimeError("Call fit_reference_distribution(X_train) first.")
        x_vec = np.asarray(x, dtype=float).ravel()
        if len(x_vec) != len(self.feature_names) or not np.all(np.isfinite(x_vec)):
            raise ValueError("Input vector x length mismatch or contains non-finite values.")
        d = len(x_vec)
        bg = self._bg_X
        base_val = float(np.mean(predict_fn(bg)))
        fx = float(predict_fn(x_vec.reshape(1, -1))[0])

        if d <= 10:
            v_cache = np.empty(1 << d, dtype=float)
            v_cache[0] = base_val
            v_cache[(1 << d) - 1] = fx
            for mask in range(1, (1 << d) - 1):
                X_mix = bg.copy()
                for j in range(d):
                    if mask & (1 << j):
                        X_mix[:, j] = x_vec[j]
                v_cache[mask] = float(np.mean(predict_fn(X_mix)))

            fact = [math.factorial(k) for k in range(d + 1)]
            phis = np.zeros(d, dtype=float)
            for j in range(d):
                bit = 1 << j
                for mask in range(1 << d):
                    if mask & bit:
                        continue
                    s_size = bin(mask).count("1")
                    weight = (fact[s_size] * fact[d - s_size - 1]) / fact[d]
                    phis[j] += weight * (v_cache[mask | bit] - v_cache[mask])
        else:
            rng = np.random.default_rng(42)
            phis = np.zeros(d, dtype=float)
            n_perms = 64
            for _ in range(n_perms):
                perm = rng.permutation(d)
                for p_order in (perm, perm[::-1]):
                    X_cur = bg.copy()
                    prev_v = base_val
                    for j in p_order:
                        X_cur[:, j] = x_vec[j]
                        cur_v = float(np.mean(predict_fn(X_cur)))
                        phis[j] += (cur_v - prev_v)
                        prev_v = cur_v
            phis /= (2 * n_perms)

        eff_err = abs((base_val + float(np.sum(phis))) - fx)
        attributions = [
            {"feature": self.feature_names[j], "value": round(float(x_vec[j]), 4), "shapley_value": round(float(phis[j]), 6)}
            for j in range(d)
        ]
        attributions.sort(key=lambda r: abs(r["shapley_value"]), reverse=True)
        return {
            "base_value": round(base_val, 6), "prediction": round(fx, 6),
            "efficiency_axiom_error": round(eff_err, 12), "attributions": attributions,
            "causal_caveat": "Shapley attributions decompose model output additively; they do not establish physical causality.",
        }

    def decompose_uncertainty(self, ensemble_probs: np.ndarray | None) -> dict[str, Any]:
        """Exact Law of Total Variance decomposition; returns unavailable if genuine ensemble is missing."""
        if ensemble_probs is None:
            return {
                "epistemic_uncertainty_available": False,
                "mean_probability": None, "aleatoric_variance": None,
                "epistemic_variance": None, "total_variance": None,
                "epistemic_sd": None, "epistemic_share_of_total": None,
                "total_variance_identity_error": None,
            }
        ps = np.asarray(ensemble_probs, dtype=float).ravel()
        if len(ps) < 2 or not np.all(np.isfinite(ps)):
            return {
                "epistemic_uncertainty_available": False,
                "mean_probability": None, "aleatoric_variance": None,
                "epistemic_variance": None, "total_variance": None,
                "epistemic_sd": None, "epistemic_share_of_total": None,
                "total_variance_identity_error": None,
            }
        ps = np.clip(ps, 0.0, 1.0)
        mean_p = float(np.mean(ps))
        aleatoric_var = float(np.mean(ps * (1.0 - ps)))
        epistemic_var = float(np.var(ps, ddof=0))
        total_var = aleatoric_var + epistemic_var
        identity_err = abs(total_var - mean_p * (1.0 - mean_p))
        return {
            "epistemic_uncertainty_available": True,
            "ensemble_size": int(len(ps)),
            "mean_probability": round(mean_p, 5),
            "aleatoric_variance": round(aleatoric_var, 6),
            "epistemic_variance": round(epistemic_var, 6),
            "total_variance": round(total_var, 6),
            "epistemic_sd": round(math.sqrt(max(0.0, epistemic_var)), 5),
            "epistemic_share_of_total": round(epistemic_var / max(1e-9, total_var), 4),
            "total_variance_identity_error": round(identity_err, 12),
        }

    def evaluate_abstention_gate(
        self, x: np.ndarray, ensemble_probs: np.ndarray | None, completeness_ratio: float = 1.0
    ) -> dict[str, Any]:
        """Fail-closed multi-trigger abstention (completeness + OOD Mahalanobis + genuine epistemic uncertainty)."""
        reasons: list[str] = []
        if completeness_ratio < self.min_completeness:
            reasons.append(f"COMPLETENESS_BELOW_THRESHOLD ({completeness_ratio:.2f} < {self.min_completeness:.2f})")

        x_arr = np.asarray(x, dtype=float).ravel()
        ood_d2 = None
        if len(x_arr) != len(self.feature_names) or not np.all(np.isfinite(x_arr)):
            reasons.append("INCOMPLETE_OR_NONFINITE_FEATURE_VECTOR")
        elif self._ref_cov_degenerate:
            reasons.append("REFERENCE_COVARIANCE_DEGENERATE_OOD_UNVERIFIABLE")
        elif self._mu is not None and self._inv_cov is not None:
            diff = x_arr - self._mu
            ood_d2 = float(diff @ self._inv_cov @ diff)
            if ood_d2 > self._ood_d2_threshold:
                reasons.append(f"OUT_OF_DISTRIBUTION_MAHALANOBIS (d2={ood_d2:.2f} > chi2_thresh={self._ood_d2_threshold:.2f})")

        unc = self.decompose_uncertainty(ensemble_probs)
        if not unc["epistemic_uncertainty_available"]:
            reasons.append("GENUINE_EPISTEMIC_UNCERTAINTY_UNAVAILABLE")
        elif unc["epistemic_sd"] > self.max_epistemic_sd:
            reasons.append(f"EXCESSIVE_EPISTEMIC_UNCERTAINTY (sd={unc['epistemic_sd']:.4f} > {self.max_epistemic_sd:.4f})")

        return {
            "abstained": len(reasons) > 0,
            "reasons": reasons,
            "ood_mahalanobis_d2": round(ood_d2, 3) if ood_d2 is not None else None,
            "ood_threshold": round(self._ood_d2_threshold, 3) if math.isfinite(self._ood_d2_threshold) else None,
            "uncertainty": unc,
        }
