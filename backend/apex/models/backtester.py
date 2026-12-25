from __future__ import annotations

import pickle
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np
import pandas as pd

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.models.features import (
    LAPTIME_FEATURE_COLS,
    OUTCOME_FEATURE_COLS,
    OVERTAKE_FEATURE_COLS,
    build_laptime_dataset,
    build_outcome_dataset,
    build_overtake_dataset,
)


def _unwrap_estimator(art: Any) -> Any:
    if isinstance(art, dict) and "estimator" in art:
        return art["estimator"]
    return art


def _calibrated_probability_band(prob: float, model_meta: Optional[Dict[str, Any]]) -> tuple[float, float, str]:
    """Empirical/calibrated probability band derived from model Brier RMSE or Bernoulli uncertainty."""
    metrics = (model_meta or {}).get("metrics") or {}
    val_brier = metrics.get("val_brier") if metrics.get("val_brier") is not None else metrics.get("brier_score")
    if isinstance(val_brier, (int, float)) and np.isfinite(val_brier) and val_brier > 0.0:
        half_w = float(np.clip(np.sqrt(float(val_brier)), 0.05, 0.45))
        source = "empirical_brier_rmse"
    else:
        half_w = float(np.clip(np.sqrt(max(1e-4, prob * (1.0 - prob))), 0.05, 0.45))
        source = "bernoulli_sd_fallback"
    return round(max(0.0, prob - half_w), 3), round(min(1.0, prob + half_w), 3), source


def _predict_overtake_artifact(artifact: Any, X: np.ndarray) -> np.ndarray:
    est = _unwrap_estimator(artifact)
    if isinstance(est, dict) and "weights" in est:
        w = est["weights"]
        return (
            w[0] * est["lr"].predict_proba(X)[:, 1]
            + w[1] * est["lgb"].predict_proba(X)[:, 1]
            + w[2] * est["xgb"].predict_proba(X)[:, 1]
        )
    return est.predict_proba(X)[:, 1]


class HistoricalBacktester:
    """
    Reconstructs point-in-time state at any historical lap `t`, generates frozen
    champion + shadow challenger forecasts with explicit missingness & abstention handling,
    and scores them against observed outcomes.
    """

    def __init__(self, sqlite: Optional[SQLiteStore] = None, duck: Optional[DuckStore] = None) -> None:
        self.sqlite = sqlite or SQLiteStore()
        self.duck = duck or DuckStore()
        self._race_cache: Dict[tuple, tuple] = {}

    def _get_model_by_stage(self, target: str, stage: str = "OPERATIONAL") -> Optional[Dict[str, Any]]:
        models = self.sqlite.list_models(target=target)
        hit = [m for m in models if m["stage"] == stage]
        if hit:
            return hit[0]
        if stage == "OPERATIONAL":
            val = [m for m in models if m["release_gate_passed"]]
            return val[0] if val else (models[0] if models else None)
        return None

    def run_lap_backtest(
        self, season: int, round_number: int, lap_number: int, freeze_record: bool = False
    ) -> Dict[str, Any]:
        cache_key = (season, round_number)
        if cache_key in self._race_cache:
            laps, ovt_ds, lap_ds, out_ds = self._race_cache[cache_key]
        else:
            laps = self.duck.query_df(
                "SELECT * FROM laps WHERE season=? AND round_number=? AND session_code='R' ORDER BY lap_number, position",
                [season, round_number],
            )
            results = self.duck.query_df(
                "SELECT * FROM session_results WHERE season=? AND round_number=? AND session_code='R'",
                [season, round_number],
            )
            races = self.duck.query_df(
                "SELECT season, round_number, total_laps FROM races WHERE season=? AND round_number=?",
                [season, round_number],
            )
            if laps.empty:
                return {"supported": False, "reason": "No lap data available for this race."}
            ovt_ds = build_overtake_dataset(laps, results, races)
            lap_ds = build_laptime_dataset(laps, races, mode="unconditional")
            out_ds = build_outcome_dataset(laps, results, races)
            if len(self._race_cache) >= 8:
                self._race_cache.clear()
            self._race_cache[cache_key] = (laps, ovt_ds, lap_ds, out_ds)

        max_lap = int(laps["lap_number"].max())
        lap_number = max(3, min(max_lap - 1, lap_number))

        ovt_at_t = ovt_ds[ovt_ds["lap_number"] == lap_number] if not ovt_ds.empty else pd.DataFrame()
        lap_at_t = lap_ds[lap_ds["lap_number"] == lap_number] if not lap_ds.empty else pd.DataFrame()
        out_at_t = out_ds[out_ds["lap_number"] == lap_number] if not out_ds.empty else pd.DataFrame()

        cur_ts = laps[laps["lap_number"] == lap_number]["track_status"].astype(str).tolist()
        is_neutralised = any(any(c in s for c in ("4", "5", "6", "7")) for s in cur_ts)

        overtake_forecasts: List[Dict[str, Any]] = []
        ovt_meta = self._get_model_by_stage("overtake_3laps", "OPERATIONAL")
        shadow_meta = self._get_model_by_stage("overtake_3laps", "SHADOW_CHALLENGER")
        shadow_probs = None
        if shadow_meta and shadow_meta.get("artifact_path") and Path(shadow_meta["artifact_path"]).exists() and not ovt_at_t.empty:
            with open(shadow_meta["artifact_path"], "rb") as sf:
                s_art = pickle.load(sf)
            shadow_probs = _predict_overtake_artifact(s_art, ovt_at_t[OVERTAKE_FEATURE_COLS].to_numpy(dtype=float))

        if ovt_meta and ovt_meta.get("artifact_path") and Path(ovt_meta["artifact_path"]).exists() and not ovt_at_t.empty:
            with open(ovt_meta["artifact_path"], "rb") as f:
                art = pickle.load(f)
            probs = _predict_overtake_artifact(art, ovt_at_t[OVERTAKE_FEATURE_COLS].to_numpy(dtype=float))
            for idx_r, ((_, row), prob) in enumerate(zip(ovt_at_t.iterrows(), probs)):
                p_val = round(float(np.clip(prob, 0.01, 0.99)), 4)
                sh_val = round(float(np.clip(shadow_probs[idx_r], 0.01, 0.99)), 4) if shadow_probs is not None else None
                actual = int(row["target_overtake_3laps"])
                brier = round((p_val - actual) ** 2, 4)
                band_lo, band_hi, band_source = _calibrated_probability_band(p_val, ovt_meta)
                decision_conf = round(abs(2.0 * p_val - 1.0), 4)
                missing_core = (row.get("has_lap_times", 1.0) == 0.0) and (row.get("has_prev_interval", 1.0) == 0.0)
                abstain = is_neutralised or (ovt_meta["stage"] in ("EXPERIMENTAL", "RESEARCH_ONLY")) or missing_core
                reason = (
                    "Neutralised track (SC/VSC)"
                    if is_neutralised
                    else ("Insufficient pace & prior interval history" if missing_core else None)
                )
                from datetime import datetime, timezone
                as_of_ts = datetime.now(timezone.utc).isoformat()
                rec = {
                    "attacker": str(row["attacker"]),
                    "defender": str(row["defender"]),
                    "interval_s": float(row["interval_s"]),
                    "closing_rate_s": round(float(row["closing_rate_s"]), 3) if pd.notna(row.get("closing_rate_s")) else None,
                    "tyre_age_delta": int(row["tyre_age_delta"]) if pd.notna(row.get("tyre_age_delta")) else None,
                    "predicted_prob": p_val,
                    "confidence": decision_conf,
                    "confidence_definition": "abs(2*p - 1)",
                    "shadow_prob": sh_val,
                    "shadow_model_id": shadow_meta["model_id"] if shadow_meta else None,
                    "ci_low": band_lo,
                    "ci_high": band_hi,
                    "uncertainty_band": [band_lo, band_hi],
                    "uncertainty_band_source": band_source,
                    "actual_overtake_3laps": actual,
                    "brier_score": brier,
                    "abstained": abstain,
                    "abstention_reason": reason,
                    "model_id": ovt_meta["model_id"],
                    "model_version": ovt_meta.get("version", "1.2.0"),
                    "as_of_timestamp": as_of_ts,
                    "provenance": "PREDICTION",
                    "coverage": "FULLY_SUPPORTED" if not missing_core else "PARTIALLY_SUPPORTED",
                    "validation_status": ovt_meta["stage"],
                }
                overtake_forecasts.append(rec)
                if freeze_record:
                    fid = f"BT-{season}-{round_number:02d}-L{lap_number:02d}-OVT-{row['attacker']}-{row['defender']}"
                    self.sqlite.record_prospective_forecast(
                        {
                            "forecast_id": fid,
                            "mode": "BACKTEST",
                            "model_id": ovt_meta["model_id"],
                            "season": season,
                            "round_number": round_number,
                            "session_code": "R",
                            "prediction_ts": f"Lap {lap_number}",
                            "lap_number": lap_number,
                            "horizon": "3_LAPS",
                            "subject_key": f"{row['attacker']}>{row['defender']}",
                            "predicted_prob": p_val,
                            "ci_low": rec["ci_low"],
                            "ci_high": rec["ci_high"],
                            "features": {"interval_s": float(row["interval_s"]), "abstained": abstain},
                        }
                    )
                    self.sqlite.score_prospective_forecast(fid, float(actual), brier_score=brier)

        laptime_forecasts: List[Dict[str, Any]] = []
        lap_meta = self._get_model_by_stage("next_lap_unconditional_ms", "OPERATIONAL") or self._get_model_by_stage("next_lap_ms", "OPERATIONAL")
        if lap_meta and lap_meta.get("artifact_path") and Path(lap_meta["artifact_path"]).exists() and not lap_at_t.empty:
            with open(lap_meta["artifact_path"], "rb") as f:
                art = _unwrap_estimator(pickle.load(f))
            X = lap_at_t[LAPTIME_FEATURE_COLS].to_numpy(dtype=float)
            base_prev = lap_at_t["prev_lap_ms"].to_numpy(dtype=float) if art.get("residual") else 0.0
            if "med" in art:
                preds = base_prev + art["med"].predict(X)
                lo = base_prev + art["lo"].predict(X)
                hi = base_prev + art["hi"].predict(X)
            else:
                preds = base_prev + art["model"].predict(X)
                lo = preds - art["conformal_q80"]
                hi = preds + art["conformal_q80"]
            for (_, row), pr, l_v, h_v in zip(lap_at_t.iterrows(), preds, lo, hi):
                actual_ms = float(row["target_next_lap_ms"])
                laptime_forecasts.append(
                    {
                        "driver_code": str(row["driver_code"]),
                        "predicted_ms": round(float(pr), 1),
                        "ci_low_ms": round(float(min(l_v, pr)), 1),
                        "ci_high_ms": round(float(max(h_v, pr)), 1),
                        "actual_next_lap_ms": round(actual_ms, 1),
                        "abs_error_ms": round(abs(float(pr) - actual_ms), 1),
                        "in_interval": bool(min(l_v, pr) <= actual_ms <= max(h_v, pr)),
                        "model_id": lap_meta["model_id"],
                        "cohort": "UNCONDITIONAL_NEXT_LAP",
                    }
                )

        outcome_forecasts: List[Dict[str, Any]] = []
        out_meta = self._get_model_by_stage("top10_finish", "OPERATIONAL")
        if out_meta and out_meta.get("artifact_path") and Path(out_meta["artifact_path"]).exists() and not out_at_t.empty:
            with open(out_meta["artifact_path"], "rb") as f:
                art = _unwrap_estimator(pickle.load(f))
            probs = art.predict_proba(out_at_t[OUTCOME_FEATURE_COLS].to_numpy(dtype=float))[:, 1]
            for (_, row), p in zip(out_at_t.iterrows(), probs):
                outcome_forecasts.append(
                    {
                        "driver_code": str(row["driver_code"]),
                        "current_position": int(row["current_position"]),
                        "top10_prob": round(float(p), 4),
                        "actual_top10": int(row["target_top10"]),
                        "actual_final_pos": int(row["target_final_pos"]),
                        "model_id": out_meta["model_id"],
                    }
                )
            outcome_forecasts.sort(key=lambda x: x["current_position"])

        return {
            "supported": True,
            "season": season,
            "round_number": round_number,
            "lap_number": lap_number,
            "max_lap": max_lap,
            "track_neutralised": is_neutralised,
            "overtake_forecasts": overtake_forecasts,
            "laptime_forecasts": laptime_forecasts,
            "outcome_forecasts": outcome_forecasts,
        }
