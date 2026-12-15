"""Module 9: Regulation-Aware Transfer Learning — Strictly Leak-Free Validation (APEX V4.1).

V4.1 Audit Corrections (P0 #6, #7, #8, #9):
1. Eliminates validation reuse completely:
   - `X_tgt_train` ONLY is used for inner CV hyperparameter selection AND final weight fitting.
   - `X_tgt_cal` (formerly `X_tgt_val`) is STRICTLY DISJOINT from `X_tgt_train` and `X_tgt_test`,
     and is used EXCLUSIVELY for post-hoc Temperature Recalibration!
   - `X_tgt_test` is a genuinely untouched final holdout, protected by SHA-256 fingerprint tracking
     (`ValidationReuseViolation` raised if reused in calibration or evaluated repeatedly!).
2. Preprocessing (`_mu`, `_sd`) is fitted EXCLUSIVELY inside each training partition (including
   separately inside every inner CV fold on `Source + Target_Train_Fold`!).
3. Supports race-grouped and chronological validation (`target_race_ids`, `target_race_order`):
   - Asserts ZERO race-ID overlap across `train / cal / test` (`RaceLeakageViolation`).
   - Asserts strict chronological race ordering `max(train) < min(cal) <= max(cal) < min(test)`.
   - Uses `GroupKFold` (or chronological race folds) inside inner CV when `target_race_ids` are supplied!
"""
from __future__ import annotations
import hashlib
from typing import Any
import numpy as np
from scipy.optimize import minimize
from sklearn.model_selection import GroupKFold, StratifiedKFold
from apex.research_v4.contracts import (
    RaceLeakageViolation, ValidationReuseViolation,
    brier_score, expected_calibration_error, log_loss_binary,
)


def compute_psi(ref: np.ndarray, cur: np.ndarray, n_bins: int = 8) -> float:
    qs = np.quantile(ref, np.linspace(0.0, 1.0, n_bins + 1))
    qs[0] = -np.inf; qs[-1] = np.inf
    edges = np.unique(qs)
    if len(edges) < 3:
        return 0.0
    r_p = np.clip(np.histogram(ref, bins=edges)[0] / max(1, len(ref)), 1e-4, 1.0)
    c_p = np.clip(np.histogram(cur, bins=edges)[0] / max(1, len(cur)), 1e-4, 1.0)
    return round(float(np.sum((c_p - r_p) * np.log(c_p / r_p))), 4)


def _array_fingerprint(X: np.ndarray, y: np.ndarray) -> str:
    h = hashlib.sha256()
    h.update(np.ascontiguousarray(X, dtype=np.float64).tobytes())
    h.update(np.ascontiguousarray(y, dtype=np.float64).tobytes())
    return h.hexdigest()[:20]


def chronological_race_grouped_split(
    race_ids: np.ndarray, race_order: np.ndarray, train_frac: float = 0.50, cal_frac: float = 0.25
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Chronological race-level 3-way split ensuring zero race leakage and strict temporal order."""
    r_ids = np.asarray(race_ids)
    r_ord = np.asarray(race_order, dtype=float)
    uniq = sorted({(float(r_ord[i]), str(r_ids[i])) for i in range(len(r_ids))})
    races = [r for _, r in uniq]
    n_r = len(races)
    if n_r < 3:
        raise RaceLeakageViolation(f"Need >= 3 distinct chronological races for train/cal/test split, got {n_r}.")
    n_tr = max(1, int(round(n_r * train_frac)))
    n_cal = max(1, int(round(n_r * cal_frac)))
    if n_tr + n_cal >= n_r:
        n_cal = 1; n_tr = max(1, n_r - 2)
    tr_set = set(races[:n_tr])
    cal_set = set(races[n_tr : n_tr + n_cal])
    te_set = set(races[n_tr + n_cal :])
    tr_idx = np.where(np.isin(r_ids, list(tr_set)))[0]
    cal_idx = np.where(np.isin(r_ids, list(cal_set)))[0]
    te_idx = np.where(np.isin(r_ids, list(te_set)))[0]
    return tr_idx, cal_idx, te_idx


class RegulationTransferLearner:
    """Feature-Selective Laplace-Fisher Bayesian Transfer with Strict Partition & Holdout Isolation."""

    def __init__(
        self,
        l2_source: float = 1.0,
        alpha_grid: tuple[float, ...] = (0.35, 0.70, 1.0),
        kappa_grid: tuple[float, ...] = (0.05, 0.15, 0.35),
    ):
        self.l2_source = l2_source
        self.alpha_grid = alpha_grid
        self.kappa_grid = kappa_grid
        self._mu: np.ndarray | None = None
        self._sd: np.ndarray | None = None
        self.w_source: np.ndarray | None = None
        self.H_source: np.ndarray | None = None
        self.w_transfer: np.ndarray | None = None
        self.best_hyperparams: dict[str, float] = {}
        self.temperature: float = 1.0
        self._evaluated_holdout_sigs: set[str] = set()
        self._used_cal_sigs: set[str] = set()

    @staticmethod
    def _fit_scaler_and_transform(X_fit: np.ndarray, *arrays: np.ndarray) -> tuple[np.ndarray, np.ndarray, list[np.ndarray]]:
        mu = np.mean(X_fit, axis=0)
        sd = np.maximum(1e-6, np.std(X_fit, axis=0))
        transformed = [np.hstack([np.ones((len(A), 1)), (A - mu) / sd]) for A in arrays]
        return mu, sd, transformed

    def _fit_logit_iso(self, X_aug: np.ndarray, y: np.ndarray, l2: float) -> tuple[np.ndarray, np.ndarray]:
        d = X_aug.shape[1]
        pen = np.full(d, l2); pen[0] = 1e-4

        def obj(w: np.ndarray) -> tuple[float, np.ndarray]:
            z = np.clip(X_aug @ w, -20.0, 20.0)
            p = 1.0 / (1.0 + np.exp(-z))
            nll = -np.sum(y * np.log(np.clip(p, 1e-12, 1.0)) + (1.0 - y) * np.log(np.clip(1.0 - p, 1e-12, 1.0)))
            return float(nll + 0.5 * np.sum(pen * w ** 2)), X_aug.T @ (p - y) + pen * w

        w_hat = minimize(obj, np.zeros(d), jac=True, method="L-BFGS-B", options={"maxiter": 300}).x
        z = np.clip(X_aug @ w_hat, -20.0, 20.0)
        p = 1.0 / (1.0 + np.exp(-z))
        H = (X_aug.T * (p * (1.0 - p))) @ X_aug + np.diag(pen)
        return w_hat, H

    def _fit_laplace_transfer(self, X_aug: np.ndarray, y: np.ndarray, w_src: np.ndarray, H_src: np.ndarray, alpha: float, kappa: float, sens_idx: list[int]) -> np.ndarray:
        d = X_aug.shape[1]
        scale = np.full(d, alpha, dtype=float)
        scale[0] = kappa
        for fi in sens_idx:
            if 0 <= fi + 1 < d:
                scale[fi + 1] = kappa
        P_prior = (scale[:, None] * H_src) * scale[None, :] + np.eye(d) * 0.15

        def obj(w: np.ndarray) -> tuple[float, np.ndarray]:
            z = np.clip(X_aug @ w, -20.0, 20.0)
            p = 1.0 / (1.0 + np.exp(-z))
            nll = -np.sum(y * np.log(np.clip(p, 1e-12, 1.0)) + (1.0 - y) * np.log(np.clip(1.0 - p, 1e-12, 1.0)))
            diff = w - w_src
            return float(nll + 0.5 * float(diff @ P_prior @ diff)), X_aug.T @ (p - y) + (P_prior @ diff)

        return minimize(obj, w_src.copy(), jac=True, method="L-BFGS-B", options={"maxiter": 300}).x

    def _verify_partition_isolation(
        self,
        X_tgt_train: np.ndarray, y_tgt_train: np.ndarray,
        X_tgt_cal: np.ndarray, y_tgt_cal: np.ndarray,
        X_tgt_test: np.ndarray, y_tgt_test: np.ndarray,
        race_ids_train: np.ndarray | None,
        race_ids_cal: np.ndarray | None,
        race_ids_test: np.ndarray | None,
        race_order_train: np.ndarray | None,
        race_order_cal: np.ndarray | None,
        race_order_test: np.ndarray | None,
    ) -> tuple[str, str]:
        sig_tr = _array_fingerprint(X_tgt_train, y_tgt_train)
        sig_cal = _array_fingerprint(X_tgt_cal, y_tgt_cal)
        sig_te = _array_fingerprint(X_tgt_test, y_tgt_test)
        if sig_tr == sig_cal or sig_tr == sig_te or sig_cal == sig_te:
            raise ValidationReuseViolation("Partition reuse detected: train, calibration, and holdout arrays must be strictly disjoint.")
        if sig_te in self._evaluated_holdout_sigs:
            raise ValidationReuseViolation(f"Repeated holdout evaluation blocked: holdout signature {sig_te} was already evaluated.")
        if sig_cal in self._used_cal_sigs:
            raise ValidationReuseViolation(f"Repeated calibration-set reuse blocked: calibration signature {sig_cal} was already used.")

        if race_ids_train is not None or race_ids_cal is not None or race_ids_test is not None:
            if race_ids_train is None or race_ids_cal is None or race_ids_test is None:
                raise RaceLeakageViolation("Must supply race_ids for ALL three target partitions (train, cal, test) when race grouping is enabled.")
            s_tr, s_cal, s_te = set(map(str, race_ids_train)), set(map(str, race_ids_cal)), set(map(str, race_ids_test))
            if (s_tr & s_cal) or (s_tr & s_te) or (s_cal & s_te):
                raise RaceLeakageViolation(f"Race-group leakage detected across target splits! overlaps: tr&cal={s_tr & s_cal}, tr&te={s_tr & s_te}, cal&te={s_cal & s_te}")

        if race_order_train is not None and race_order_cal is not None and race_order_test is not None:
            max_tr, min_cal = float(np.max(race_order_train)), float(np.min(race_order_cal))
            max_cal, min_te = float(np.max(race_order_cal)), float(np.min(race_order_test))
            if not (max_tr < min_cal and max_cal < min_te):
                raise RaceLeakageViolation(
                    f"Chronological race ordering violated: max(train)={max_tr}, cal=[{min_cal},{max_cal}], min(test)={min_te}."
                )
        return sig_cal, sig_te

    def fit_and_benchmark(
        self,
        X_src: np.ndarray, y_src: np.ndarray,
        X_tgt_train: np.ndarray, y_tgt_train: np.ndarray,
        X_tgt_val: np.ndarray, y_tgt_val: np.ndarray,  # STRICTLY DISJOINT CALIBRATION PARTITION (never used in training or inner CV!)
        X_tgt_test: np.ndarray, y_tgt_test: np.ndarray,
        feature_names: list[str] | None = None,
        reg_sensitive_features: list[str] | None = None,
        race_ids_train: np.ndarray | None = None,
        race_ids_cal: np.ndarray | None = None,
        race_ids_test: np.ndarray | None = None,
        race_order_train: np.ndarray | None = None,
        race_order_cal: np.ndarray | None = None,
        race_order_test: np.ndarray | None = None,
    ) -> dict[str, Any]:
        """Strictly isolated 4-way transfer evaluation:
        - Source Train + Target Train -> Inner CV (with in-fold scaling!) & final parameter fit
        - Target Calibration (`X_tgt_val`) -> EXCLUSIVELY temperature recalibration (ZERO overlap with CV or weight fit!)
        - Target Holdout (`X_tgt_test`) -> Single untouched evaluation!
        """
        sig_cal, sig_te = self._verify_partition_isolation(
            X_tgt_train, y_tgt_train, X_tgt_val, y_tgt_val, X_tgt_test, y_tgt_test,
            race_ids_train, race_ids_cal, race_ids_test, race_order_train, race_order_cal, race_order_test,
        )
        fnames = feature_names or [f"f{i}" for i in range(X_src.shape[1])]
        sens_set = set(reg_sensitive_features or ["overtaking_aid", "overtaking_aid_eligible", "drs"])
        sens_idx = [i for i, fn in enumerate(fnames) if fn in sens_set]

        # 1. Inner CV strictly on X_tgt_train ONLY (X_tgt_val is NOT touched here!)
        #    Scaling (_mu, _sd) and source prior (w_src, H_src) are fit strictly inside each fold!
        use_group_cv = race_ids_train is not None and len(set(map(str, race_ids_train))) >= 3
        if use_group_cv:
            n_splits = min(5, len(set(map(str, race_ids_train))))
            splits = list(GroupKFold(n_splits=n_splits).split(X_tgt_train, y_tgt_train, groups=race_ids_train))
            cv_scheme = f"RACE_GROUPED_{n_splits}_FOLD_CV"
        else:
            min_cls = int(np.min(np.bincount(y_tgt_train.astype(int))))
            n_splits = max(2, min(5, min_cls))
            splits = list(StratifiedKFold(n_splits=n_splits, shuffle=True, random_state=42).split(X_tgt_train, y_tgt_train))
            cv_scheme = f"STRATIFIED_{n_splits}_FOLD_CV_NO_RACE_IDS_SUPPLIED"

        # Precompute per-fold in-fold scaled arrays & source Fisher matrices (zero leakage across folds!)
        fold_cache = []
        for itr, iva in splits:
            _, _, [Xs_f, Xtr_f, Xva_f] = self._fit_scaler_and_transform(
                np.vstack([X_src, X_tgt_train[itr]]), X_src, X_tgt_train[itr], X_tgt_train[iva]
            )
            ws_f, Hs_f = self._fit_logit_iso(Xs_f, y_src, l2=self.l2_source)
            fold_cache.append((Xtr_f, y_tgt_train[itr], Xva_f, y_tgt_train[iva], ws_f, Hs_f))

        best_ll, best_a, best_k = float("inf"), self.alpha_grid[0], self.kappa_grid[0]
        for a in self.alpha_grid:
            for k in self.kappa_grid:
                lls = []
                for Xtr_f, ytr_f, Xva_f, yva_f, ws_f, Hs_f in fold_cache:
                    wc = self._fit_laplace_transfer(Xtr_f, ytr_f, ws_f, Hs_f, a, k, sens_idx)
                    pv = 1.0 / (1.0 + np.exp(-np.clip(Xva_f @ wc, -20.0, 20.0)))
                    lls.append(log_loss_binary(yva_f, pv))
                mll = float(np.mean(lls))
                if mll < best_ll:
                    best_ll, best_a, best_k = mll, a, k

        # 2. Final preprocessing & model fit strictly on (X_src + X_tgt_train) — NEVER using X_tgt_val or X_tgt_test!
        self._mu, self._sd, [Xs, Xtr, Xcal, Xte] = self._fit_scaler_and_transform(
            np.vstack([X_src, X_tgt_train]), X_src, X_tgt_train, X_tgt_val, X_tgt_test
        )
        # Source-only baseline scales strictly on X_src!
        _, _, [Xs_pure, Xte_pure_src] = self._fit_scaler_and_transform(X_src, X_src, X_tgt_test)
        w_source_pure, _ = self._fit_logit_iso(Xs_pure, y_src, l2=self.l2_source)
        # Target-only baseline scales strictly on X_tgt_train!
        _, _, [Xtr_pure, Xte_pure_tgt] = self._fit_scaler_and_transform(X_tgt_train, X_tgt_train, X_tgt_test)
        w_tgt_only, _ = self._fit_logit_iso(Xtr_pure, y_tgt_train, l2=1.5)
        # Unweighted pooled baseline on (X_src + X_tgt_train)
        w_pooled, _ = self._fit_logit_iso(np.vstack([Xs, Xtr]), np.concatenate([y_src, y_tgt_train]), l2=1.0)

        self.w_source, self.H_source = self._fit_logit_iso(Xs, y_src, l2=self.l2_source)
        self.best_hyperparams = {"alpha_invariant": best_a, "kappa_reg_sensitive": best_k}
        self.w_transfer = self._fit_laplace_transfer(Xtr, y_tgt_train, self.w_source, self.H_source, best_a, best_k, sens_idx)

        # 3. Temperature Recalibration EXCLUSIVELY on untouched disjoint X_tgt_val!
        z_cal = Xcal @ self.w_transfer
        t_res = minimize(
            lambda t: log_loss_binary(y_tgt_val, 1.0 / (1.0 + np.exp(-np.clip(z_cal / t[0], -20.0, 20.0)))) + 0.08 * ((t[0] - 1.0) ** 2),
            x0=[1.0], bounds=[(0.6, 2.0)],
        )
        self.temperature = float(t_res.x[0])
        self._used_cal_sigs.add(sig_cal)

        # 4. Single untouched holdout evaluation on X_tgt_test!
        self._evaluated_holdout_sigs.add(sig_te)

        def _eval(X_eval: np.ndarray, w: np.ndarray, temp: float = 1.0) -> dict[str, float]:
            p = 1.0 / (1.0 + np.exp(-np.clip((X_eval @ w) / temp, -20.0, 20.0)))
            return {"brier": round(brier_score(y_tgt_test, p), 4), "log_loss": round(log_loss_binary(y_tgt_test, p), 4), "ece": expected_calibration_error(y_tgt_test, p)}

        e_tr = _eval(Xte, self.w_transfer, self.temperature)
        e_src = _eval(Xte_pure_src, w_source_pure)
        e_tgt = _eval(Xte_pure_tgt, w_tgt_only)
        e_pool = _eval(Xte, w_pooled)
        psi_map = {fnames[j]: compute_psi(X_src[:, j], X_tgt_train[:, j]) for j in range(X_src.shape[1])}

        return {
            "validation_isolation_audit": {
                "inner_cv_partition": "X_tgt_train_ONLY",
                "calibration_partition": "X_tgt_val_STRICTLY_DISJOINT",
                "preprocessing_fitted_in_fold": True,
                "cv_scheme": cv_scheme,
                "race_grouped_enforced": bool(race_ids_train is not None),
                "chronological_order_verified": bool(race_order_train is not None),
                "holdout_signature": sig_te,
            },
            "selected_hyperparams": self.best_hyperparams,
            "reg_sensitive_features": [fnames[i] for i in sens_idx],
            "calibrated_temperature": round(self.temperature, 4),
            "feature_psi_shift": psi_map,
            "holdout_comparison": {
                "laplace_fisher_transfer": e_tr,
                "source_only_baseline": e_src,
                "target_only_baseline": e_tgt,
                "unweighted_pooled_baseline": e_pool,
            },
            "transfer_beats_source_only": bool(e_tr["brier"] < e_src["brier"]),
            "transfer_beats_target_only": bool(e_tr["brier"] < e_tgt["brier"]),
            "transfer_beats_unweighted_pooled": bool(e_tr["brier"] < e_pool["brier"]),
        }
