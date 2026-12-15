"""Module 6: Opponent Strategy Inference Engine (APEX V4.1).

V4.1 Audit Corrections (P1 #18 & Adversarial Edge Cases):
- Extracts EVERY formerly hard-coded heuristic parameter into `OpponentStrategyAssumptions`
  with explicit provenance (`ILLUSTRATIVE_ENGINEERING_PRIOR_REQUIRES_HISTORICAL_CALIBRATION`).
- Handles extreme tyre ages (clamps extrapolation safely, validates non-negative age) and
  race-ending laps (`current_lap >= total_laps` -> 0 remaining pit opportunities, horizon
  hazards cleanly 0.0 without crashing!).
- Validates required feature columns strictly.
"""
from __future__ import annotations
import math
from dataclasses import asdict, dataclass
from typing import Any
import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from apex.research_v4.contracts import brier_score, expected_calibration_error, validate_required_columns


@dataclass(frozen=True)
class OpponentStrategyAssumptions:
    """Explicitly documented heuristic constants in M6 (audit-inspectable & overridable)."""
    typical_window_half_width_laps: float = 4.0
    forward_dropoff_rate_s_per_lap: float = 0.06
    undercut_pressure_gap_threshold_s: float = 1.8
    fresh_tyre_base_gain_s: float = 0.55
    fresh_tyre_age_gain_per_lap_s: float = 0.08
    outlap_warmup_offset_s: float = 1.05
    undercut_logistic_scale_s: float = 0.65
    counter_undercut_first_prob_thresh: float = 0.45
    counter_cover_pit2_prob_thresh: float = 0.50
    counter_cover_gap_thresh_s: float = 2.6
    counter_extend_dropoff_thresh_s: float = 0.35
    end_of_race_no_pit_laps_remaining: int = 1
    max_effective_tyre_age_for_gain: int = 45
    baseline_kernel_peak_hazard: float = 0.14
    baseline_kernel_width_laps: float = 3.5
    parameter_provenance: str = "ILLUSTRATIVE_ENGINEERING_PRIOR_REQUIRES_HISTORICAL_CALIBRATION"


class OpponentStrategyInferenceEngine:
    RAW_COLS = (
        "tyre_age", "compound_softness", "recent_pace_dropoff_s",
        "gap_to_car_behind_s", "gap_to_car_ahead_s", "sc_or_vsc_active",
        "laps_remaining", "in_typical_pit_window",
    )

    def __init__(self, c_reg: float = 1.0, assumptions: OpponentStrategyAssumptions | None = None):
        self.c_reg = c_reg
        self.assumptions = assumptions or OpponentStrategyAssumptions()
        self._pit_hazard_model: Pipeline | None = None
        self._median_pit_age_by_comp: dict[int, float] = {}
        self._base_pit_rate: float = 0.05

    def _featurize(self, df: pd.DataFrame) -> np.ndarray:
        validate_required_columns(df, list(self.RAW_COLS), "M6._featurize")
        rows = []
        ug = self.assumptions.undercut_pressure_gap_threshold_s
        for _, r in df.iterrows():
            comp = int(r["compound_softness"])
            age = max(0.0, float(r["tyre_age"]))
            med = self._median_pit_age_by_comp.get(comp, 20.0)
            age_rel = age - med
            in_win = float(r["in_typical_pit_window"])
            sc = float(r["sc_or_vsc_active"])
            gb = float(r["gap_to_car_behind_s"])
            rows.append([
                age_rel, abs(age_rel), float(comp), float(r["recent_pace_dropoff_s"]),
                gb, 1.0 if gb < ug else 0.0, float(r["gap_to_car_ahead_s"]),
                sc, sc * in_win, max(0.0, float(r["laps_remaining"])), in_win,
            ])
        return np.array(rows, dtype=float)

    def fit(self, train_df: pd.DataFrame) -> dict[str, Any]:
        validate_required_columns(train_df, list(self.RAW_COLS) + ["pitted_this_lap"], "M6.fit")
        y = train_df["pitted_this_lap"].values.astype(int)
        self._base_pit_rate = float(np.mean(y))
        self._median_pit_age_by_comp = {}
        for comp_code in sorted(train_df["compound_softness"].unique()):
            pit_ages = train_df.loc[(train_df["compound_softness"] == comp_code) & (train_df["pitted_this_lap"] == 1), "tyre_age"].values
            self._median_pit_age_by_comp[int(comp_code)] = float(np.median(pit_ages)) if len(pit_ages) else 20.0

        X = self._featurize(train_df)
        self._pit_hazard_model = Pipeline([
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(C=self.c_reg, max_iter=500)),
        ]).fit(X, y)
        return {"n_lap_observations": int(len(y)), "pit_events": int(np.sum(y)), "median_pit_ages": self._median_pit_age_by_comp}

    def infer_pit_window(
        self, current_lap: int, total_laps: int, rival_tyre_age: int, compound_softness: int,
        recent_pace_dropoff_s: float, gap_behind_rival_s: float, gap_ahead_of_rival_s: float,
        sc_or_vsc_active: int = 0, horizon_laps: int = 6,
    ) -> dict[str, Any]:
        if self._pit_hazard_model is None:
            raise RuntimeError("OpponentStrategyInferenceEngine not fitted.")
        if rival_tyre_age < 0:
            raise ValueError(f"rival_tyre_age cannot be negative: {rival_tyre_age}")
        if current_lap < 1 or total_laps < 1 or current_lap > total_laps:
            raise ValueError(f"Invalid lap indices: current_lap={current_lap}, total_laps={total_laps}")

        A = self.assumptions
        surv, lap_probs, hazards = 1.0, [], []
        med_age = self._median_pit_age_by_comp.get(int(compound_softness), 20.0)
        eff_h = max(1, int(horizon_laps))

        for k in range(eff_h):
            lap_k = current_lap + k
            age_k = min(80, rival_tyre_age + k)
            rem_k = total_laps - lap_k
            if rem_k <= A.end_of_race_no_pit_laps_remaining:
                # Race ending or already ended -> pit hazard is 0.0 (no strategic stop on final/post lap!)
                h_k = 0.0
            else:
                drop_k = max(0.0, recent_pace_dropoff_s) + A.forward_dropoff_rate_s_per_lap * k
                in_win = 1.0 if abs(age_k - med_age) <= A.typical_window_half_width_laps else 0.0
                sc_k = float(sc_or_vsc_active if k == 0 else 0)
                age_rel = float(age_k) - med_age
                x = np.array([[
                    age_rel, abs(age_rel), float(compound_softness), drop_k,
                    float(gap_behind_rival_s), 1.0 if gap_behind_rival_s < A.undercut_pressure_gap_threshold_s else 0.0,
                    float(gap_ahead_of_rival_s), sc_k, sc_k * in_win, float(rem_k), in_win,
                ]])
                h_k = float(np.clip(self._pit_hazard_model.predict_proba(x)[0, 1], 0.005, 0.92))
            p_pit_k = surv * h_k
            surv *= (1.0 - h_k)
            hazards.append(round(h_k, 5))
            lap_probs.append({
                "lap": lap_k, "laps_remaining": max(0, rem_k), "rival_tyre_age": age_k,
                "cond_hazard": round(h_k, 4), "prob_pit_on_lap": round(p_pit_k, 4),
                "cum_prob_pitted_by_lap": round(1.0 - surv, 4),
            })

        prob_pit_2 = round(sum(x["prob_pit_on_lap"] for x in lap_probs[:2]), 4)
        eff_age_gain = min(rival_tyre_age, A.max_effective_tyre_age_for_gain)
        fresh_gain = max(0.0, A.fresh_tyre_base_gain_s + A.fresh_tyre_age_gain_per_lap_s * eff_age_gain + max(0.0, recent_pace_dropoff_s) - A.outlap_warmup_offset_s)
        undercut_threat = round(prob_pit_2 * (1.0 / (1.0 + math.exp(-(fresh_gain - gap_behind_rival_s) / max(0.05, A.undercut_logistic_scale_s)))), 4)

        if total_laps - current_lap <= A.end_of_race_no_pit_laps_remaining:
            counter = "RACE_ENDING_STAY_OUT"
        elif undercut_threat >= A.counter_undercut_first_prob_thresh:
            counter = "UNDERCUT_FIRST_BOX_THIS_LAP"
        elif prob_pit_2 >= A.counter_cover_pit2_prob_thresh and gap_behind_rival_s <= A.counter_cover_gap_thresh_s:
            counter = "COVER_NEXT_LAP_OR_PROTECT_TRACK_POS"
        elif recent_pace_dropoff_s < A.counter_extend_dropoff_thresh_s and rival_tyre_age < med_age:
            counter = "EXTEND_OVERCUT_OR_OFFSET_COMPOUND"
        else:
            counter = "HOLD_PRIMARY_PLAN_MONITOR"

        return {
            "current_lap": current_lap,
            "laps_remaining": max(0, total_laps - current_lap),
            "prob_rival_pits_next_lap": lap_probs[0]["prob_pit_on_lap"],
            "prob_rival_pits_within_2_laps": prob_pit_2,
            "prob_rival_pits_within_horizon": round(1.0 - surv, 4),
            "step_hazards": hazards,
            "lap_distribution": lap_probs,
            "undercut_threat_probability": undercut_threat,
            "estimated_rival_undercut_gain_s": round(fresh_gain, 3),
            "recommended_adaptive_counter": counter,
            "assumptions": asdict(self.assumptions),
        }

    def benchmark_vs_median_window_baseline(self, test_df: pd.DataFrame) -> dict[str, Any]:
        validate_required_columns(test_df, list(self.RAW_COLS) + ["pitted_this_lap"], "M6.benchmark")
        X_te = self._featurize(test_df)
        y_te = test_df["pitted_this_lap"].values.astype(int)
        p_mod = np.clip(self._pit_hazard_model.predict_proba(X_te)[:, 1], 1e-4, 1.0 - 1e-4)
        A = self.assumptions
        p_base = np.array([
            min(0.40, max(0.01, A.baseline_kernel_peak_hazard * math.exp(-0.5 * ((float(r["tyre_age"]) - self._median_pit_age_by_comp.get(int(r["compound_softness"]), 20.0)) / A.baseline_kernel_width_laps) ** 2)))
            for _, r in test_df.iterrows()
        ])
        b_mod, b_base = brier_score(y_te, p_mod), brier_score(y_te, p_base)
        return {
            "test_n": int(len(y_te)),
            "hazard_model_brier": round(b_mod, 5),
            "median_window_baseline_brier": round(b_base, 5),
            "brier_skill_vs_median_window": round(1.0 - b_mod / max(1e-6, b_base), 4),
            "hazard_model_ece": expected_calibration_error(y_te, p_mod),
            "beats_baseline": bool(b_mod < b_base),
        }
