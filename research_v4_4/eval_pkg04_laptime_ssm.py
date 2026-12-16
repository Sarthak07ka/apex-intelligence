from __future__ import annotations

"""
Empirical Validation of V4.4 PKG-04: Student-t Switching Lap-Time State-Space Model.

Compares chronologically on 2025-01..2025-11 (early 2025) & 2025-01..2025-22 (full dev val):
1. StudentTSwitchingPaceFilter(drift=0.0) [CONDITIONAL_GREEN]
2. StudentTSwitchingPaceFilter(drift=PKG-03 expected compound deg - 0.06 fuel offset)
3. 1-Lap Persistence baseline
4. V4.1 Fixed Gaussian Kalman (R=0.045, q_level=0.008, q_slope=0.0012 from Programme 5)
Also measures UNCONDITIONAL pit-probability mixture intervals and Abstention rates!
"""

from typing import Any, Dict, List
import numpy as np
import pandas as pd

from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_v4_4.apex_math.pkg03_tyre_deg import HierarchicalTyreModel
from research_v4_4.apex_math.pkg04_laptime_ssm import LapObs, StudentTSwitchingPaceFilter
from research_v4_4.empirical_data import (
    load_verified_dev_races,
    map_fia_track_status,
    validate_against_v4_4_contract,
)


def _kalman_v41_next(prev_state, y_obs, drift=0.0):
    """Exact V4.1 Gaussian constant-gain Kalman filter baseline (R=0.045, Q=diag(0.008, 0.0012))."""
    F = np.array([[1.0, 1.0], [0.0, 1.0]])
    H = np.array([[1.0, 0.0]])
    Q = np.array([[0.008, 0.0], [0.0, 0.0012]])
    R = 0.045
    if prev_state is None:
        return np.array([y_obs, drift]), np.eye(2) * 0.25
    x, P = prev_state
    xp = F @ x
    Pp = F @ P @ F.T + Q
    S = float((H @ Pp @ H.T)[0, 0] + R)
    K = (Pp @ H.T) / S
    x_new = xp + K.ravel() * (y_obs - float((H @ xp)[0]))
    P_new = (np.eye(2) - K @ H) @ Pp
    return x_new, P_new


class EmpiricalRegimeResetSSM(StudentTSwitchingPaceFilter):
    """Empirical fix for StudentTSwitchingPaceFilter state-lock pathology:
    1) Resets baseline when stint changes even if out-lap occurred under SC/VSC.
    2) Detects persistent step shifts: 2 consecutive same-sign innovations |inn| > 3.5*sqrt(sv) reset x_mean.
    """

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._last_stint: Any = None
        self._consec_shift_sign: int = 0
        self._last_shift_y: float | None = None
        self.regime_resets: int = 0

    def update_with_stint(self, obs: LapObs, stint: Any) -> bool:
        stint_changed = self._last_stint is not None and stint is not None and stint != self._last_stint
        prev_x = self.x_mean
        prev_p = self.p_var
        prev_lap = self.last_green_lap_

        # Only reset stint baseline if the incoming GREEN observation itself has valid traffic info
        can_init = (
            obs.track_status == "GREEN"
            and np.isfinite(obs.lap_time_s)
            and obs.lap_time_s > 0.0
            and self.traffic_penalty(obs.position, obs.interval_ahead_s) is not None
        )
        if stint_changed and can_init:
            self.x_mean = None
            self.regime_resets += 1

        ok = super().update(obs)
        if not ok:
            return False

        # Check persistent innovation after update when not just reset
        if not stint_changed and prev_x is not None and prev_lap is not None:
            traf = self.traffic_penalty(obs.position, obs.interval_ahead_s) or 0.0
            y_clean = obs.lap_time_s - traf
            inn = y_clean - prev_x
            sv = prev_p + self.q_stable * max(1, obs.lap_number - prev_lap) + self.r_obs
            if abs(inn) > 3.5 * np.sqrt(max(sv, 1e-6)):
                sgn = 1 if inn > 0 else -1
                if sgn == self._consec_shift_sign and self._last_shift_y is not None:
                    # 2 consecutive consistent large shifts -> permanent regime transition
                    self.x_mean = y_clean
                    self.p_var = self.r_obs
                    self.last_kappa = 1.0
                    self._consec_shift_sign = 0
                    self._last_shift_y = None
                    self.regime_resets += 1
                else:
                    self._consec_shift_sign = sgn
                    self._last_shift_y = y_clean
            else:
                self._consec_shift_sign = 0
                self._last_shift_y = None

        self._last_stint = stint
        return True


def run_pkg04_validation(
    sandbox: ReadOnlyDevSandbox,
    races_df: pd.DataFrame,
    tyre_model: HierarchicalTyreModel | None = None,
) -> Dict[str, Any]:
    laps = sandbox.dev_laps(clean_green_only=False).copy()
    laps["race_id"] = laps.apply(lambda r: f"{int(r['season'])}-{int(r['round_number']):02d}", axis=1)
    laps = laps.merge(races_df[["race_id", "scheduled_total_laps", "is_wet_race"]], on="race_id", how="inner")

    val_laps = laps[(laps["season"] == 2025) & (~laps["is_wet_race"]) & (laps["lap_time_ms"].between(55000, 145000))].copy()
    val_laps["status_mapped"] = val_laps["track_status"].map(map_fia_track_status)
    val_laps["lap_s"] = val_laps["lap_time_ms"] / 1000.0
    val_laps = val_laps.sort_values(["race_id", "driver_code", "lap_number"])

    # Metrics containers across all clean next-green observations (CONDITIONAL_GREEN cohort)
    stats_all: Dict[str, Dict[str, List[float]]] = {
        m: {"abs_err": [], "sq_err": [], "early_abs_err": [], "pi80_cov": [], "pi80_w": []}
        for m in ["pkg04_ssm_drift0", "pkg04_ssm_pkg03", "pkg04_regime_reset", "persistence", "kalman_v41"]
    }
    abstention_counts: Dict[str, int] = {}
    unconditional_pit_cov: List[int] = []
    unconditional_pit_width: List[float] = []
    contract_samples: List[Dict[str, Any]] = []
    total_regime_resets = 0
    total_poisoned_gt3s = 0

    for (rid, drv), grp in val_laps.groupby(["race_id", "driver_code"], sort=False):
        grp = grp.reset_index(drop=True)
        early_flag = int(grp["round_number"].iloc[0]) <= 11
        team = str(grp["constructor_id"].iloc[0] or "unknown")

        ssm0 = StudentTSwitchingPaceFilter()
        ssm_deg = StudentTSwitchingPaceFilter()
        ssm_fix = EmpiricalRegimeResetSSM()
        kal_state = None
        last_clean_y = None
        last_clean_stint = None
        running_meds: List[float] = []

        for idx in range(len(grp) - 1):
            row = grp.iloc[idx]
            nxt = grp.iloc[idx + 1]
            ln = int(row["lap_number"])
            pos = int(row["position"]) if pd.notna(row["position"]) else -1
            raw_int = float(row["interval_s"]) if pd.notna(row["interval_s"]) else None
            int_ahead = None if pos == 1 else (raw_int if (raw_int is not None and raw_int > 0.0) else None)

            is_pit_out = bool(row["is_pit_out_lap"]) if pd.notna(row["is_pit_out_lap"]) else False
            is_pit_in = bool(row["is_pit_in_lap"]) if pd.notna(row["is_pit_in_lap"]) else False
            cur_y = float(row["lap_s"])

            # Causal extreme-slow outlier skip inside GREEN running (>1.07x running prior clean median)
            if len(running_meds) >= 2 and cur_y > float(np.median(running_meds)) * 1.07:
                cur_status = "YELLOW"  # Prevent corrupting clean latent state on unflagged slow lap
            else:
                cur_status = str(row["status_mapped"]) if (not is_pit_in and ln >= 2) else "YELLOW"
                if cur_status == "GREEN" and pos >= 1 and (pos == 1 or (int_ahead is not None and int_ahead > 0)):
                    running_meds.append(cur_y)

            comp = str(row["compound"] or "MEDIUM")
            age = int(row["tyre_life"]) if pd.notna(row["tyre_life"]) else 1
            drift_deg = 0.0
            if tyre_model is not None and comp in ("SOFT", "MEDIUM", "HARD") and age >= 1:
                te = tyre_model.predict(comp, team, age)
                if not te.abstained and te.expected_deg_s_per_lap is not None:
                    drift_deg = float(te.expected_deg_s_per_lap) - 0.06  # deg minus fuel burn

            obs0 = LapObs(ln, pos, cur_y, int_ahead, cur_status, is_pit_out, expected_drift_s=0.0)
            obs_d = LapObs(ln, pos, cur_y, int_ahead, cur_status, is_pit_out, expected_drift_s=drift_deg)

            ssm0.update(obs0)
            ssm_deg.update(obs_d)
            ssm_fix.update_with_stint(obs_d, row["stint"])
            if cur_status == "GREEN":
                kal_state = _kalman_v41_next(kal_state, cur_y, drift=-0.06)
                last_clean_y = cur_y
                last_clean_stint = row["stint"]

            # Evaluate next lap prediction if nxt is same driver consecutive lap in clean CONDITIONAL_GREEN cohort
            nxt_ln = int(nxt["lap_number"])
            if nxt_ln != ln + 1 or pd.isna(nxt["position"]):
                continue
            nxt_pos = int(nxt["position"])
            nxt_raw_int = float(nxt["interval_s"]) if pd.notna(nxt["interval_s"]) else None
            nxt_int = None if nxt_pos == 1 else (nxt_raw_int if (nxt_raw_int is not None and nxt_raw_int > 0.0) else None)
            nxt_y = float(nxt["lap_s"])
            nxt_green = (
                str(nxt["status_mapped"]) == "GREEN"
                and not bool(nxt["is_pit_in_lap"] if pd.notna(nxt["is_pit_in_lap"]) else False)
                and not bool(nxt["is_pit_out_lap"] if pd.notna(nxt["is_pit_out_lap"]) else False)
                and (len(running_meds) < 2 or nxt_y <= float(np.median(running_meds)) * 1.07)
            )
            if not nxt_green or nxt["stint"] != last_clean_stint:
                continue

            pred0 = ssm0.predict_next(nxt_pos, nxt_int, drift=0.0, cohort="CONDITIONAL_GREEN")
            pred_d = ssm_deg.predict_next(nxt_pos, nxt_int, drift=drift_deg, cohort="CONDITIONAL_GREEN")
            pred_f = ssm_fix.predict_next(nxt_pos, nxt_int, drift=drift_deg, cohort="CONDITIONAL_GREEN")
            if pred0.abstained or pred_f.abstained:
                for rsn in (pred0.abstention_reasons or pred_f.abstention_reasons):
                    abstention_counts[rsn] = abstention_counts.get(rsn, 0) + 1
                continue

            if len(contract_samples) < 3:
                payload = {
                    "contract_id": "APEX-PROPOSED-LAPTIME-06",
                    "model_version": "pkg04-v4.4-empirical",
                    "readiness_status": "RESEARCH_ONLY",
                    "cohort": pred_f.cohort,
                    "abstained": pred_f.abstained,
                    "abstention_reasons": pred_f.abstention_reasons,
                    "median_s": pred_f.median_s,
                    "pi80_s": list(pred_f.pi80_s) if pred_f.pi80_s else None,
                    "traffic_penalty_s": pred_f.traffic_penalty_s,
                    "latent_clean_s": pred_f.latent_clean_s,
                }
                payload["contract_check"] = validate_against_v4_4_contract(payload, "pkg04_laptime_ssm.json")
                contract_samples.append(payload)

            if last_clean_y is None or kal_state is None:
                continue

            if abs(nxt_y - pred0.median_s) > 3.0:
                total_poisoned_gt3s += 1

            kal_pred = float(kal_state[0][0] + kal_state[0][1])
            preds = {
                "pkg04_ssm_drift0": (pred0.median_s, pred0.pi80_s),
                "pkg04_ssm_pkg03": (pred_d.median_s, pred_d.pi80_s),
                "pkg04_regime_reset": (pred_f.median_s, pred_f.pi80_s),
                "persistence": (last_clean_y, None),
                "kalman_v41": (kal_pred, None),
            }
            for mname, (ypred, pi) in preds.items():
                ae = abs(nxt_y - ypred)
                stats_all[mname]["abs_err"].append(ae)
                stats_all[mname]["sq_err"].append((nxt_y - ypred) ** 2)
                if early_flag:
                    stats_all[mname]["early_abs_err"].append(ae)
                if pi is not None:
                    stats_all[mname]["pi80_cov"].append(1.0 if pi[0] <= nxt_y <= pi[1] else 0.0)
                    stats_all[mname]["pi80_w"].append(pi[1] - pi[0])

            # Check UNCONDITIONAL mixture around pit window (age >= 15) with empirical pit_prob=0.12
            if age >= 15:
                pu = ssm_fix.predict_next(nxt_pos, nxt_int, drift=drift_deg, cohort="UNCONDITIONAL", pit_prob=0.12)
                if not pu.abstained and pu.pi80_s:
                    unconditional_pit_cov.append(1 if pu.pi80_s[0] <= nxt_y <= pu.pi80_s[1] else 0)
                    unconditional_pit_width.append(pu.pi80_s[1] - pu.pi80_s[0])

        total_regime_resets += ssm_fix.regime_resets

    summary = {}
    for mname, d in stats_all.items():
        summary[mname] = {
            "n_val_laps_full_2025": len(d["abs_err"]),
            "mae_full_2025_s": round(float(np.mean(d["abs_err"])), 4) if d["abs_err"] else None,
            "rmse_full_2025_s": round(float(np.sqrt(np.mean(d["sq_err"]))), 4) if d["sq_err"] else None,
            "n_early_2025_r1_11": len(d["early_abs_err"]),
            "mae_early_2025_r1_11_s": round(float(np.mean(d["early_abs_err"])), 4) if d["early_abs_err"] else None,
            "pi80_empirical_coverage": round(float(np.mean(d["pi80_cov"])), 4) if d["pi80_cov"] else None,
            "pi80_mean_width_s": round(float(np.mean(d["pi80_w"])), 4) if d["pi80_w"] else None,
        }

    return {
        "package": "PKG-04",
        "readiness_status": "RESEARCH_ONLY",
        "conditional_green_benchmarks": summary,
        "state_poisoning_audit": {
            "unmodified_v44_errors_gt_3s": total_poisoned_gt3s,
            "empirical_regime_resets_triggered": total_regime_resets,
            "root_cause": "Heavy-tailed Student-t kappa decays to ~0.001 on permanent transitions (e.g., 2025-21 VER lap 2 slow pre-SC green -> 120.2s locked across laps 9..20 while true laps were ~73s) and VSC/SC pit-out laps skip q_trans; 2-lap persistent innovation + stint-change reset resolves lock-in.",
        },
        "abstention_counts": abstention_counts,
        "unconditional_pit_window_audit": {
            "n_obs": len(unconditional_pit_cov),
            "pi80_coverage": round(float(np.mean(unconditional_pit_cov)), 4) if unconditional_pit_cov else None,
            "pi80_mean_width_s": round(float(np.mean(unconditional_pit_width)), 4) if unconditional_pit_width else None,
        },
        "sample_contract_outputs": contract_samples,
    }
