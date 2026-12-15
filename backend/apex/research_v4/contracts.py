"""Shared Causal Contracts, Deep Recursive Timestamp Validation & Proper Scoring Rules (APEX V4.1).

V4.1 Audit Corrections (P0 #3, P1 #14):
- Deep recursive causal validation (`enforce_deep_causal_boundary`) inspects nested dicts,
  lists, tuples, dataclasses, metadata, and array payloads for forbidden post-t0 keys and
  future timestamps.
- In `CAUSAL_LIVE_FORECAST` mode, observation timestamps are REQUIRED (missing timestamps fail
  closed with `CausalBoundaryViolation`).
- Adds `weighted_expected_calibration_error` for IPCW-weighted calibration evaluation under
  right-censoring.
- Preserves backward-compatible `enforce_causal_boundary(features, ctx)`.
"""
from __future__ import annotations
from dataclasses import asdict, dataclass, field, is_dataclass
from enum import Enum
import math
from typing import Any
import numpy as np


class InferenceMode(str, Enum):
    CAUSAL_LIVE_FORECAST = "CAUSAL_LIVE_FORECAST"
    HISTORICAL_RECONSTRUCTION = "HISTORICAL_RECONSTRUCTION"


class Provenance(str, Enum):
    OBSERVED = "OBSERVED"
    DERIVED = "DERIVED"
    PREDICTION = "PREDICTION"
    SIMULATION = "SIMULATION"
    ILLUSTRATIVE_SIMULATION = "ILLUSTRATIVE_SIMULATION_UNVALIDATED"
    CANDIDATE_ANOMALY = "CANDIDATE_ANOMALY_REQUIRES_INVESTIGATION"
    SYNTHETIC_TEST_FIXTURE = "SYNTHETIC_TEST_FIXTURE"


FORBIDDEN_CAUSAL_KEYS = frozenset({
    "final_position", "future_lap_time", "next_lap_time_s", "future_pit_lap",
    "post_event_classification", "outcome_converted", "race_winner", "end_ts_s",
    "actual_completed_laps", "observed_outcome", "future_sc_flag", "actual_cliff_lap",
    "future_telemetry", "future_timestamps", "future_gap_s", "post_race_result",
})

TIMESTAMP_KEY_SUFFIXES = ("_ts", "_ts_s", "_timestamp", "_timestamp_s", "timestamps_s")
TIMESTAMP_EXACT_KEYS = frozenset({"timestamp", "timestamp_s", "observation_ts_s", "ts", "ts_s", "feature_computed_at_ts"})


class CausalBoundaryViolation(RuntimeError):
    """Raised when post-t0 fields, future timestamps, or missing required timestamps enter CAUSAL_LIVE_FORECAST."""


class ValidationReuseViolation(RuntimeError):
    """Raised when calibration/validation splits are reused or an untouched holdout is evaluated repeatedly."""


class RaceLeakageViolation(RuntimeError):
    """Raised when the same race_id spans partitions or chronological race order is violated."""


@dataclass(frozen=True)
class ForecastContext:
    mode: InferenceMode
    forecast_ts_s: float
    season: int
    circuit_id: str
    data_completeness: float = 1.0
    provenance: str = Provenance.SYNTHETIC_TEST_FIXTURE.value
    metadata: dict[str, Any] = field(default_factory=dict)


def _is_forbidden_key(key: str) -> bool:
    kl = str(key).lower()
    return (
        kl in FORBIDDEN_CAUSAL_KEYS
        or kl.startswith("future_")
        or kl.endswith("_post_event")
        or kl.endswith("_post_race")
    )


def _is_timestamp_key(key: str) -> bool:
    kl = str(key).lower()
    return kl in TIMESTAMP_EXACT_KEYS or kl.endswith(TIMESTAMP_KEY_SUFFIXES)


def _scan_numeric_timestamps(val: Any, forecast_ts_s: float, path: str) -> int:
    """Validate scalar or array timestamp values; returns count of valid timestamps checked."""
    if val is None:
        raise CausalBoundaryViolation(f"Missing/None timestamp at '{path}' in CAUSAL_LIVE_FORECAST mode.")
    if isinstance(val, (int, float, np.number)):
        fv = float(val)
        if not math.isfinite(fv):
            raise CausalBoundaryViolation(f"Non-finite timestamp {val!r} at '{path}'.")
        if fv > forecast_ts_s + 1e-6:
            raise CausalBoundaryViolation(f"Future timestamp {fv} > forecast_ts_s {forecast_ts_s} at '{path}'.")
        return 1
    if isinstance(val, (list, tuple, np.ndarray)):
        arr = np.asarray(val, dtype=float).ravel()
        if arr.size == 0:
            raise CausalBoundaryViolation(f"Empty timestamp array at '{path}' in CAUSAL_LIVE_FORECAST mode.")
        if not np.all(np.isfinite(arr)):
            raise CausalBoundaryViolation(f"Non-finite timestamp in array at '{path}'.")
        max_ts = float(np.max(arr))
        if max_ts > forecast_ts_s + 1e-6:
            raise CausalBoundaryViolation(f"Future timestamp {max_ts} > forecast_ts_s {forecast_ts_s} inside array at '{path}'.")
        return int(arr.size)
    raise CausalBoundaryViolation(f"Unrecognized timestamp type {type(val).__name__} at '{path}'.")


def _recursive_causal_scan(obj: Any, forecast_ts_s: float, path: str) -> int:
    """Recursively scan nested dicts, lists, tuples, arrays, and dataclasses. Returns timestamp count found."""
    ts_found = 0
    if is_dataclass(obj) and not isinstance(obj, type):
        obj = asdict(obj)

    if isinstance(obj, dict):
        for k, v in obj.items():
            child_path = f"{path}.{k}"
            if _is_forbidden_key(str(k)):
                raise CausalBoundaryViolation(f"Post-t0 key '{child_path}' forbidden in CAUSAL_LIVE_FORECAST mode.")
            if _is_timestamp_key(str(k)):
                ts_found += _scan_numeric_timestamps(v, forecast_ts_s, child_path)
            else:
                ts_found += _recursive_causal_scan(v, forecast_ts_s, child_path)
    elif isinstance(obj, (list, tuple)):
        for i, item in enumerate(obj):
            ts_found += _recursive_causal_scan(item, forecast_ts_s, f"{path}[{i}]")
    elif isinstance(obj, np.ndarray) and obj.dtype == object:
        for i, item in enumerate(obj.ravel()):
            ts_found += _recursive_causal_scan(item, forecast_ts_s, f"{path}[{i}]")
    return ts_found


def enforce_deep_causal_boundary(
    payload: Any,
    ctx: ForecastContext,
    require_timestamps: bool = True,
    stint_laps: np.ndarray | None = None,
    stint_times_s: np.ndarray | None = None,
    stint_observation_ts_s: np.ndarray | None = None,
    current_lap: int | None = None,
) -> dict[str, Any]:
    """Deep fail-closed causal validation across payload, metadata, and stint telemetry arrays."""
    if not math.isfinite(float(ctx.forecast_ts_s)):
        raise CausalBoundaryViolation(f"Non-finite forecast_ts_s={ctx.forecast_ts_s}.")

    if ctx.mode != InferenceMode.CAUSAL_LIVE_FORECAST:
        return {"mode": ctx.mode.value, "causal_enforced": False, "timestamps_verified": 0}

    ts_count = _recursive_causal_scan(payload, ctx.forecast_ts_s, "payload")
    ts_count += _recursive_causal_scan(ctx.metadata, ctx.forecast_ts_s, "ctx.metadata")

    if stint_laps is not None or stint_times_s is not None or stint_observation_ts_s is not None:
        if stint_laps is None or stint_times_s is None:
            raise CausalBoundaryViolation("Both stint_laps and stint_times_s must be provided together.")
        laps_arr = np.asarray(stint_laps, dtype=float)
        times_arr = np.asarray(stint_times_s, dtype=float)
        if laps_arr.ndim != 1 or times_arr.ndim != 1 or len(laps_arr) != len(times_arr) or len(laps_arr) == 0:
            raise CausalBoundaryViolation("Stint lap arrays must be non-empty 1D arrays of equal length.")
        if not (np.all(np.isfinite(laps_arr)) and np.all(np.isfinite(times_arr))):
            raise CausalBoundaryViolation("Non-finite values in stint lap numbers or lap times.")
        if current_lap is not None and float(np.max(laps_arr)) > float(current_lap):
            raise CausalBoundaryViolation(f"Future stint lap {float(np.max(laps_arr))} exceeds current_lap {current_lap}.")
        if stint_observation_ts_s is None:
            raise CausalBoundaryViolation("Missing stint_observation_ts_s in CAUSAL_LIVE_FORECAST mode; cannot verify telemetry causality.")
        ts_arr = np.asarray(stint_observation_ts_s, dtype=float)
        if ts_arr.ndim != 1 or len(ts_arr) != len(laps_arr):
            raise CausalBoundaryViolation("stint_observation_ts_s length must match stint_laps.")
        ts_count += _scan_numeric_timestamps(ts_arr, ctx.forecast_ts_s, "stint_observation_ts_s")
        if len(ts_arr) > 1 and np.any(np.diff(ts_arr) < -1e-6):
            raise CausalBoundaryViolation("stint_observation_ts_s must be monotonically non-decreasing.")

    if require_timestamps and ts_count == 0:
        raise CausalBoundaryViolation(
            "No observation timestamp provided in payload/stint arrays in CAUSAL_LIVE_FORECAST mode. "
            "Supply 'observation_ts_s' (or 'feature_computed_at_ts') <= forecast_ts_s."
        )
    return {"mode": ctx.mode.value, "causal_enforced": True, "timestamps_verified": ts_count}


def enforce_causal_boundary(features: dict[str, Any], ctx: ForecastContext, require_timestamps: bool = False) -> None:
    """Backward-compatible wrapper around `enforce_deep_causal_boundary` for direct feature dict checks."""
    enforce_deep_causal_boundary(features, ctx, require_timestamps=require_timestamps)


def validate_required_columns(data: dict[str, Any] | Any, required_cols: tuple[str, ...] | list[str], context_name: str) -> None:
    """Fail closed when required feature columns are missing or contain NaN/inf."""
    if isinstance(data, dict):
        missing = [c for c in required_cols if c not in data or data[c] is None]
        if missing:
            raise KeyError(f"[{context_name}] Missing required feature keys: {missing}")
        bad = [c for c in required_cols if not math.isfinite(float(data[c]))]
        if bad:
            raise ValueError(f"[{context_name}] Non-finite feature values in keys: {bad}")
    else:
        missing = [c for c in required_cols if c not in data.columns]
        if missing:
            raise KeyError(f"[{context_name}] Missing required DataFrame columns: {missing}")
        vals = data[list(required_cols)].values.astype(float)
        if not np.all(np.isfinite(vals)):
            raise ValueError(f"[{context_name}] DataFrame contains NaN or infinite values in required columns.")


def brier_score(y_true: np.ndarray, y_prob: np.ndarray) -> float:
    yt, yp = np.asarray(y_true, dtype=float), np.asarray(y_prob, dtype=float)
    return float(np.mean((yp - yt) ** 2))


def log_loss_binary(y_true: np.ndarray, y_prob: np.ndarray, eps: float = 1e-6) -> float:
    yt = np.asarray(y_true, dtype=float)
    yp = np.clip(np.asarray(y_prob, dtype=float), eps, 1.0 - eps)
    return float(-np.mean(yt * np.log(yp) + (1.0 - yt) * np.log(1.0 - yp)))


def expected_calibration_error(y_true: np.ndarray, y_prob: np.ndarray, n_bins: int = 8) -> float:
    yt, yp = np.asarray(y_true, dtype=float), np.asarray(y_prob, dtype=float)
    if len(yt) == 0:
        return 0.0
    return weighted_expected_calibration_error(yt, yp, np.ones(len(yt), dtype=float), n_bins=n_bins)


def weighted_expected_calibration_error(
    y_true: np.ndarray, y_prob: np.ndarray, weights: np.ndarray, n_bins: int = 8
) -> float:
    """IPCW-weighted Expected Calibration Error for censored survival/competing-risk evaluation."""
    yt = np.asarray(y_true, dtype=float)
    yp = np.asarray(y_prob, dtype=float)
    w = np.asarray(weights, dtype=float)
    pos = w > 0.0
    if not np.any(pos):
        return 0.0
    yt, yp, w = yt[pos], yp[pos], w[pos]
    w_tot = float(np.sum(w))
    if w_tot <= 0.0:
        return 0.0
    bins = np.linspace(0.0, 1.0, n_bins + 1)
    ece = 0.0
    for i in range(n_bins):
        m = (yp >= bins[i]) & (yp <= bins[i + 1] if i == n_bins - 1 else yp < bins[i + 1])
        if np.any(m):
            wb = float(np.sum(w[m]))
            p_bar = float(np.sum(w[m] * yp[m]) / wb)
            y_bar = float(np.sum(w[m] * yt[m]) / wb)
            ece += (wb / w_tot) * abs(p_bar - y_bar)
    return round(float(ece), 5)


def ranked_probability_score(pos_probs: np.ndarray, actual_ranks_zero_indexed: np.ndarray) -> float:
    """Proper scoring rule for ordinal finishing-position probability distributions."""
    P = np.asarray(pos_probs, dtype=float)
    N, K = P.shape
    if K < 2:
        return 0.0
    cdf_pred = np.cumsum(P, axis=1)[:, :-1]
    y = np.asarray(actual_ranks_zero_indexed, dtype=int)
    cdf_true = (np.arange(K - 1)[None, :] >= y[:, None]).astype(float)
    return float(np.mean(np.mean((cdf_pred - cdf_true) ** 2, axis=1)))
