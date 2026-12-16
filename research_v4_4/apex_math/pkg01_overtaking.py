"""
PKG-01: Discrete-Time 6-Cause Competing-Risks Overtaking Model.
Strict input domain validation, fail-closed AbstentionGate, and frozen FIXED_COVARIATE mode.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np
from scipy.optimize import minimize

NUM_CAUSES = 6  # 1:Pass, 2:Defended, 3:DefPit, 4:AttPit, 5:SC/VSC, 6:Retirement
VALID_TRACK_STATUSES = {"GREEN", "YELLOW", "VSC", "SC", "RED"}
VALID_DISTANCE_SOURCES = {"DB_RACES_TOTAL_LAPS", "PRERACE_SEASON_CIRCUIT_TABLE", "SYNTHETIC_FIXTURE", "MISSING"}


def _is_int(v: object) -> bool:
    return isinstance(v, (int, np.integer)) and not isinstance(v, bool)


@dataclass(frozen=True)
class EncounterState:
    race_id: str
    lap_number: int
    scheduled_total_laps: Optional[int]
    scheduled_distance_source: str
    interval_s: float
    closing_rate_s: float
    pace_delta_rolling3_s: float
    tyre_age_attacker: float
    tyre_age_defender: float
    compound_adv_s: float
    drs_eligible: bool
    encounter_duration_laps: int
    track_status: str = "GREEN"
    regulation_era: str = "2022_2025_DRS"
    pit_in_or_out: bool = False


@dataclass(frozen=True)
class HorizonCIF:
    horizon_laps: int
    cifs: Tuple[float, float, float, float, float, float]
    survival_unresolved: float
    cif_pass_ci90: Tuple[float, float]


@dataclass(frozen=True)
class OvertakeForecast:
    abstained: bool
    abstention_reasons: List[str]
    mode: str
    effective_horizon_laps: int
    administratively_censored: bool
    readiness_status: str = "RESEARCH_ONLY"
    horizons: List[HorizonCIF] = field(default_factory=list)


class AbstentionGate:
    def __init__(self, trained_eras: Sequence[str] = ("2022_2025_DRS",), max_interval_s: float = 3.5):
        self.trained_eras = set(trained_eras)
        self.max_interval_s = float(max_interval_s)

    def check(self, st: EncounterState) -> List[str]:
        reasons: List[str] = []
        if st.scheduled_distance_source not in VALID_DISTANCE_SOURCES or st.scheduled_distance_source == "MISSING":
            reasons.append("MISSING_SCHEDULED_DISTANCE")
        if st.scheduled_total_laps is None or not _is_int(st.scheduled_total_laps) or st.scheduled_total_laps <= 0:
            reasons.append("MISSING_SCHEDULED_DISTANCE")
        elif not _is_int(st.lap_number) or st.lap_number < 3 or st.lap_number >= st.scheduled_total_laps:
            reasons.append("MISSING_CRITICAL_FEATURE")

        if st.track_status not in VALID_TRACK_STATUSES:
            reasons.append("INVALID_TRACK_STATUS")
        elif st.track_status != "GREEN" or st.pit_in_or_out:
            reasons.append("RED_FLAG_OR_SC_ACTIVE")

        if st.regulation_era not in self.trained_eras:
            reasons.append("OOD_REGULATION_ERA")

        if not _is_int(st.encounter_duration_laps) or st.encounter_duration_laps < 1:
            reasons.append("MISSING_CRITICAL_FEATURE")

        numeric_fields = (
            st.interval_s, st.closing_rate_s, st.pace_delta_rolling3_s,
            st.tyre_age_attacker, st.tyre_age_defender, st.compound_adv_s,
        )
        if not all(isinstance(v, (int, float, np.number)) and not isinstance(v, bool) and np.isfinite(v) for v in numeric_fields):
            reasons.append("MISSING_CRITICAL_FEATURE")
        else:
            if st.interval_s <= 0.0:
                reasons.append("MISSING_CRITICAL_FEATURE")
            elif st.interval_s > self.max_interval_s:
                reasons.append("UNSAFE_EXTRAPOLATION")
            if st.tyre_age_attacker < 0.0 or st.tyre_age_defender < 0.0:
                reasons.append("MISSING_CRITICAL_FEATURE")

        return sorted(set(reasons))


def build_feature_vector(
    st: EncounterState,
    step_offset: int = 0,
    dyn_interval_s: Optional[float] = None,
    freeze_covariates: bool = False,
) -> np.ndarray:
    assert st.scheduled_total_laps is not None and st.scheduled_total_laps > 0
    eff_offset = 0 if freeze_covariates else step_offset
    interval = st.interval_s if (freeze_covariates or dyn_interval_s is None) else dyn_interval_s
    prog = np.clip((st.lap_number + eff_offset) / float(st.scheduled_total_laps), 0.0, 1.0)
    tyre_diff = (st.tyre_age_defender + eff_offset) - (st.tyre_age_attacker + eff_offset)
    drs = 1.0 if (st.drs_eligible and interval <= 1.0) else 0.0
    return np.array([
        1.0, interval, st.closing_rate_s, st.pace_delta_rolling3_s,
        tyre_diff, st.tyre_age_attacker + eff_offset, st.compound_adv_s,
        drs, prog, np.log1p(float(st.encounter_duration_laps + eff_offset)),
    ], dtype=np.float64)


class CompetingRiskOvertakeModel:
    def __init__(self, l2_reg: float = 1.0, n_bootstrap: int = 20, random_state: int = 42):
        if l2_reg < 0.0 or not np.isfinite(l2_reg):
            raise ValueError("l2_reg must be finite and non-negative.")
        if not _is_int(n_bootstrap) or n_bootstrap < 0:
            raise ValueError("n_bootstrap must be a non-negative integer.")
        self.l2_reg = float(l2_reg)
        self.n_bootstrap = int(n_bootstrap)
        self.random_state = int(random_state)
        self.weights_: Optional[np.ndarray] = None
        self.boot_weights_: Optional[np.ndarray] = None

    @staticmethod
    def _probs(X: np.ndarray, W: np.ndarray) -> np.ndarray:
        logits = np.hstack([np.zeros((X.shape[0], 1)), X @ W.T])
        logits -= np.max(logits, axis=1, keepdims=True)
        e = np.exp(logits)
        return e / np.sum(e, axis=1, keepdims=True)

    def nll_and_grad(self, w_flat: np.ndarray, X: np.ndarray, y_eff: np.ndarray) -> Tuple[float, np.ndarray]:
        n, d = X.shape
        W = w_flat.reshape(NUM_CAUSES, d)
        P = self._probs(X, W)
        p_true = np.clip(P[np.arange(n), y_eff], 1e-15, 1.0)
        nll = -np.mean(np.log(p_true))
        reg = 0.5 * self.l2_reg * np.sum(W[:, 1:] ** 2) / n
        Y_oh = np.zeros_like(P)
        Y_oh[np.arange(n), y_eff] = 1.0
        grad = ((P[:, 1:] - Y_oh[:, 1:]) / n).T @ X
        grad[:, 1:] += (self.l2_reg / n) * W[:, 1:]
        return float(nll + reg), grad.ravel()

    def _fit_single(self, X: np.ndarray, y: np.ndarray, is_cens: np.ndarray) -> np.ndarray:
        y_eff = np.where(is_cens, 0, y)
        res = minimize(self.nll_and_grad, np.zeros(NUM_CAUSES * X.shape[1]), args=(X, y_eff), jac=True, method="L-BFGS-B")
        return res.x.reshape(NUM_CAUSES, X.shape[1])

    def fit(self, X: np.ndarray, y: np.ndarray, race_ids: np.ndarray, is_cens: Optional[np.ndarray] = None) -> "CompetingRiskOvertakeModel":
        X = np.asarray(X, dtype=np.float64)
        y = np.asarray(y, dtype=np.int64)
        race_ids = np.asarray(race_ids)
        if X.ndim != 2 or X.shape[0] == 0 or not np.all(np.isfinite(X)):
            raise ValueError("X must be a non-empty finite 2D array.")
        if y.ndim != 1 or len(y) != X.shape[0] or not np.all(np.isin(y, list(range(NUM_CAUSES + 1)))):
            raise ValueError(f"y must be 1D with values in 0..{NUM_CAUSES}.")
        if len(race_ids) != X.shape[0]:
            raise ValueError("race_ids length must match X.")
        if is_cens is None:
            is_cens = np.zeros(len(y), dtype=bool)
        else:
            is_cens = np.asarray(is_cens, dtype=bool)
            if len(is_cens) != len(y):
                raise ValueError("is_cens length must match y.")

        self.weights_ = self._fit_single(X, y, is_cens)
        rng = np.random.default_rng(self.random_state)
        uniq = np.unique(race_ids)
        boots = []
        for _ in range(self.n_bootstrap):
            samp = rng.choice(uniq, size=len(uniq), replace=True)
            idx = np.concatenate([np.where(race_ids == r)[0] for r in samp])
            boots.append(self._fit_single(X[idx], y[idx], is_cens[idx]))
        self.boot_weights_ = np.stack(boots, axis=0) if boots else self.weights_[None, :, :]
        return self

    def _rollout(self, st: EncounterState, max_h: int, W: np.ndarray, mode: str, pace_delta: Optional[float]) -> Dict[int, np.ndarray]:
        if mode not in ("FIXED_COVARIATE", "DYNAMIC_EVOLVING"):
            raise ValueError(f"Unsupported mode: {mode}")
        surv = 1.0
        cifs = np.zeros(NUM_CAUSES, dtype=np.float64)
        out = {}
        curr_int = st.interval_s
        delta = st.closing_rate_s if pace_delta is None else pace_delta
        freeze = (mode == "FIXED_COVARIATE")

        for u in range(1, max_h + 1):
            if mode == "DYNAMIC_EVOLVING" and u > 1:
                curr_int = float(np.clip(curr_int - delta, 0.05, 5.0))
            x_u = build_feature_vector(st, u - 1, curr_int, freeze_covariates=freeze).reshape(1, -1)
            probs = self._probs(x_u, W)[0]
            cifs = cifs + surv * probs[1:]
            surv = surv * probs[0]
            out[u] = np.append(cifs.copy(), surv)
        return out

    def predict(self, st: EncounterState, horizons: Sequence[int] = (1, 3, 5), mode: str = "FIXED_COVARIATE", pace_delta: Optional[float] = None, gate: Optional[AbstentionGate] = None) -> OvertakeForecast:
        if self.weights_ is None or self.boot_weights_ is None:
            raise RuntimeError("Model must be fitted before calling predict().")
        if mode not in ("FIXED_COVARIATE", "DYNAMIC_EVOLVING"):
            raise ValueError(f"Unsupported mode: {mode}")
        if not horizons or not all(_is_int(h) and h >= 1 for h in horizons):
            raise ValueError("horizons must be a non-empty sequence of positive integers.")
        if pace_delta is not None and not np.isfinite(pace_delta):
            raise ValueError("pace_delta must be finite when provided.")

        gate = gate or AbstentionGate()
        reasons = gate.check(st)
        if reasons:
            return OvertakeForecast(True, reasons, mode, 0, False)
        assert st.scheduled_total_laps is not None
        rem = st.scheduled_total_laps - st.lap_number
        eff_h = min(max(horizons), rem)
        admin_cens = max(horizons) > rem
        valid_h = sorted({h for h in horizons if h <= eff_h} | ({eff_h} if eff_h > 0 else set()))
        pt = self._rollout(st, eff_h, self.weights_, mode, pace_delta)
        bp_map = {h: [] for h in valid_h}
        for b in range(self.boot_weights_.shape[0]):
            br = self._rollout(st, eff_h, self.boot_weights_[b], mode, pace_delta)
            for h in valid_h:
                bp_map[h].append(float(br[h][0]))
        h_list = []
        for h in valid_h:
            v = pt[h]
            lo, hi = np.percentile(bp_map[h], [5.0, 95.0])
            h_list.append(HorizonCIF(h, tuple(float(x) for x in v[:NUM_CAUSES]), float(v[NUM_CAUSES]), (float(lo), float(hi))))
        return OvertakeForecast(False, [], mode, eff_h, admin_cens, horizons=h_list)
