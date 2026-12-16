"""
PKG-04: Student-t Switching State-Space Filter with Strict Domain Validation,
Elapsed-Lap Variance Scaling, and Exact Mixture Quantiles.
"""
from __future__ import annotations
from dataclasses import dataclass, field
from typing import List, Optional, Tuple
import numpy as np
from scipy.optimize import brentq
from scipy.stats import t as student_t

VALID_COHORTS = {"CONDITIONAL_GREEN", "UNCONDITIONAL"}
VALID_TRACK_STATUSES = {"GREEN", "YELLOW", "VSC", "SC", "RED"}


def _is_int(v: object) -> bool:
    return isinstance(v, (int, np.integer)) and not isinstance(v, bool)


@dataclass(frozen=True)
class LapObs:
    lap_number: int
    position: int
    lap_time_s: float
    interval_ahead_s: Optional[float]
    track_status: str = "GREEN"
    is_pit_out_lap: bool = False
    expected_drift_s: float = 0.0


@dataclass(frozen=True)
class LapPred:
    cohort: str
    abstained: bool
    abstention_reasons: List[str] = field(default_factory=list)
    median_s: Optional[float] = None
    pi80_s: Optional[Tuple[float, float]] = None
    traffic_penalty_s: Optional[float] = None
    latent_clean_s: Optional[float] = None
    last_kappa: Optional[float] = None


def _mixture_student_t_quantile(q: float, w_pit: float, mu_g: float, s_g: float, mu_p: float, s_p: float, df: float) -> float:
    def cdf(y: float) -> float:
        return (1.0 - w_pit) * float(student_t.cdf(y, df=df, loc=mu_g, scale=s_g)) + w_pit * float(student_t.cdf(y, df=df, loc=mu_p, scale=s_p))
    lo = min(student_t.ppf(q, df=df, loc=mu_g, scale=s_g), student_t.ppf(q, df=df, loc=mu_p, scale=s_p)) - 1.0
    hi = max(student_t.ppf(q, df=df, loc=mu_g, scale=s_g), student_t.ppf(q, df=df, loc=mu_p, scale=s_p)) + 1.0
    return float(brentq(lambda y: cdf(y) - q, lo, hi, xtol=1e-7))


class StudentTSwitchingPaceFilter:
    def __init__(self, alpha_dirty: float = 0.55, lambda_g: float = 1.2, alpha_tow: float = 0.10, q_stable: float = 0.025, q_trans: float = 2.5, r_obs: float = 0.09, df_nu: float = 4.0):
        self.alpha_dirty, self.lambda_g, self.alpha_tow = float(alpha_dirty), float(lambda_g), float(alpha_tow)
        self.q_stable, self.q_trans, self.r_obs, self.df_nu = float(q_stable), float(q_trans), float(r_obs), float(df_nu)
        self.x_mean: Optional[float] = None
        self.p_var: float = 1.0
        self.last_kappa: float = 1.0
        self.last_green_lap_: Optional[int] = None
        self.last_seen_lap_: Optional[int] = None

    def traffic_penalty(self, pos: int, gap: Optional[float]) -> Optional[float]:
        if not _is_int(pos) or pos < 1:
            return None
        if pos == 1:
            return 0.0
        if gap is None or not isinstance(gap, (int, float, np.number)) or isinstance(gap, bool) or not np.isfinite(gap) or gap <= 0.0:
            return None
        dirty = self.alpha_dirty * float(np.exp(-gap / self.lambda_g))
        tow = self.alpha_tow if gap <= 1.0 else 0.0
        return max(0.0, dirty - tow)

    def update(self, obs: LapObs) -> bool:
        """
        Validates observation and updates filter state.
        Returns True if state was updated, False if skipped/rejected.
        Raises ValueError on temporal ordering violation (lap_number <= last_seen_lap).
        """
        if not _is_int(obs.lap_number) or obs.lap_number < 1:
            return False
        if self.last_seen_lap_ is not None and obs.lap_number <= self.last_seen_lap_:
            raise ValueError(f"Temporal ordering violation: lap {obs.lap_number} <= last seen lap {self.last_seen_lap_}.")
        self.last_seen_lap_ = int(obs.lap_number)

        if obs.track_status not in VALID_TRACK_STATUSES or obs.track_status != "GREEN":
            return False
        if not _is_int(obs.position) or obs.position < 1:
            return False
        if not np.isfinite(obs.lap_time_s) or obs.lap_time_s <= 0.0 or not np.isfinite(obs.expected_drift_s):
            return False

        traf = self.traffic_penalty(obs.position, obs.interval_ahead_s)
        if traf is None:
            return False

        y = obs.lap_time_s - traf
        if self.x_mean is None or self.last_green_lap_ is None:
            self.x_mean, self.p_var, self.last_kappa = y, self.r_obs, 1.0
            self.last_green_lap_ = int(obs.lap_number)
            return True

        elapsed = max(1, int(obs.lap_number) - self.last_green_lap_)
        q = self.q_trans if obs.is_pit_out_lap else (self.q_stable * elapsed)
        xp, pp = self.x_mean + obs.expected_drift_s * elapsed, self.p_var + q
        inn = y - xp
        sv = pp + self.r_obs
        kappa = (self.df_nu + 1.0) / (self.df_nu + (inn ** 2) / max(sv, 1e-9))
        k = pp / (pp + self.r_obs / max(kappa, 1e-6))
        self.x_mean, self.p_var, self.last_kappa = xp + k * inn, (1.0 - k) * pp, float(kappa)
        self.last_green_lap_ = int(obs.lap_number)
        return True

    def predict_next(
        self,
        pos: int,
        gap: Optional[float],
        drift: float = 0.0,
        cohort: str = "CONDITIONAL_GREEN",
        pit_prob: float = 0.0,
        pit_loss: float = 21.0,
        pit_loss_std: float = 1.5,
    ) -> LapPred:
        if cohort not in VALID_COHORTS:
            raise ValueError(f"Invalid cohort '{cohort}'. Must be one of {sorted(VALID_COHORTS)}.")
        if not np.isfinite(pit_prob) or not (0.0 <= pit_prob <= 1.0):
            raise ValueError("pit_prob must be finite and in [0, 1].")
        if not np.isfinite(pit_loss) or pit_loss < 0.0 or not np.isfinite(pit_loss_std) or pit_loss_std < 0.0 or not np.isfinite(drift):
            raise ValueError("pit_loss, pit_loss_std must be non-negative finite; drift must be finite.")

        reasons: List[str] = []
        if self.x_mean is None:
            reasons.append("NO_GREEN_BASELINE")
        if not _is_int(pos) or pos < 1:
            reasons.append("INVALID_POSITION")
        else:
            traf = self.traffic_penalty(pos, gap)
            if traf is None:
                reasons.append("MISSING_FOLLOWER_INTERVAL")

        if reasons:
            return LapPred(cohort=cohort, abstained=True, abstention_reasons=reasons)

        assert self.x_mean is not None
        traf = self.traffic_penalty(pos, gap)
        assert traf is not None
        xn = self.x_mean + drift
        sc = float(np.sqrt(self.p_var + self.q_stable + self.r_obs))
        mg = xn + traf
        if mg <= 0.0:
            return LapPred(cohort=cohort, abstained=True, abstention_reasons=["NON_POSITIVE_PACE_STATE"])

        if cohort == "UNCONDITIONAL" and pit_prob > 0.0:
            s_pit = float(np.sqrt(sc ** 2 + pit_loss_std ** 2))
            q10 = _mixture_student_t_quantile(0.10, pit_prob, mg, sc, mg + pit_loss, s_pit, self.df_nu)
            med = _mixture_student_t_quantile(0.50, pit_prob, mg, sc, mg + pit_loss, s_pit, self.df_nu)
            q90 = _mixture_student_t_quantile(0.90, pit_prob, mg, sc, mg + pit_loss, s_pit, self.df_nu)
        else:
            q10, med, q90 = [float(v) for v in student_t.ppf([0.10, 0.50, 0.90], df=self.df_nu, loc=mg, scale=sc)]

        return LapPred(
            cohort=cohort, abstained=False, abstention_reasons=[],
            median_s=med, pi80_s=(q10, q90),
            traffic_penalty_s=float(traf), latent_clean_s=float(xn), last_kappa=self.last_kappa,
        )
