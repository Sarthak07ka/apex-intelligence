"""Frozen chronological race-level backtest for next-lap duration."""
from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
import argparse
import json
import math
import os
from pathlib import Path
from statistics import median
import tempfile

import numpy as np

from research.session_index import ROOT, index_path, open_read

DEVELOPMENT = ((2023, 1), (2023, 2), (2023, 3), (2023, 4))
CALIBRATION = (2023, 5)
HOLDOUT = (2024, 8)
ALPHA = .1
MODEL_VERSION = "next-lap-duration-v1"
FEATURES = ("recent_delta_s", "last_is_pit_out", "completed_lap_number")
MODELS = ("last", "rolling", "ridge")


@dataclass(frozen=True)
class ForecastRow:
    race: str
    driver: int
    as_of_us: int
    target_lap: int
    last_s: float
    rolling_s: float
    features: tuple[float, ...]
    target_s: float | None


def make_rows(race, observations):
    """Build decisions in observed lap order; target lookup remains separate."""
    by_driver = {}
    for driver, stamp, lap in observations:
        number, duration = lap.get("lap_number"), lap.get("lap_duration")
        if (stamp is None or not isinstance(number, int) or number < 1
                or not isinstance(duration, (int, float)) or not math.isfinite(duration)
                or not 0 < duration < 3600):
            continue
        by_driver.setdefault(driver, []).append(
            (number, stamp, round(duration * 1e6), lap.get("is_pit_out_lap") is True))
    output = []
    for driver, laps in by_driver.items():
        nums = {}
        for number, stamp, duration, out_lap in set(laps):
            nums.setdefault(number, []).append((stamp, duration, out_lap))
        # Freeze the earliest completed record. Later duplicate corrections cannot change its features.
        earliest = {}
        for number, entries in nums.items():
            entries.sort(key=lambda e: e[0] + e[1])
            if len(entries) == 1 or sum(entries[0][:2]) < sum(entries[1][:2]):
                earliest[number] = entries[0]
        for number, (start, duration, out_lap) in sorted(earliest.items()):
            cutoff = start + duration
            history = []
            for n in range(number, max(0, number - 3), -1):
                entry = earliest.get(n)
                if entry is None or sum(entry[:2]) > cutoff:
                    break
                history.append(entry[1] / 1e6)
            last = duration / 1e6
            recent = median(history)
            future = nums.get(number + 1, [])
            following = future[0] if len(future) == 1 else None
            # Duration is a label only. A known later start represents a delayed restart or provider clock error;
            # in either case the model's decision still uses the completion time of the prior lap.
            label = (following[1] / 1e6 if following and following[0] + following[1] > cutoff else None)
            output.append(ForecastRow(race, driver, cutoff, number+1, last, recent,
                                      (last - recent, float(out_lap), float(number)), label))
    return sorted(output, key=lambda row: (row.as_of_us, row.driver, row.target_lap))


def race_data(season, round_number):
    path = index_path(season, round_number)
    with closing(open_read(path)) as db:
        identity = dict(db.execute("SELECT * FROM identity").fetchone())
        observations = [(row[0], row[1], json.loads(row[2])) for row in db.execute(
            "SELECT driver,time_us,payload FROM samples WHERE endpoint='laps'")]
        proof = db.execute("SELECT provenance FROM partitions WHERE endpoint='laps' AND driver=0").fetchone()
    race = f"{season}-{round_number}"
    if (identity["season"], identity["round"]) != (season, round_number):
        raise ValueError(f"Race identity mismatch for {race}")
    decisions = make_rows(race, observations)
    if not any(row.target_s is not None for row in decisions):
        raise ValueError(f"No scored forecasts for {race}")
    return decisions, {"race": race, "index": identity, "source_lap_rows": len(observations),
                       "checkpoint_provenance": json.loads(proof[0]) if proof else []}


def fit_ridge(rows):
    eligible = [r for r in rows if r.target_s is not None]
    x = np.asarray([r.features for r in eligible])
    y = np.asarray([r.target_s - r.rolling_s for r in eligible])
    center = x.mean(axis=0)
    scale = x.std(axis=0)
    scale[scale == 0] = 1
    normalized = (x - center) / scale
    weights = np.linalg.solve(normalized.T @ normalized + 20 * np.eye(len(FEATURES)),
                              normalized.T @ (y - y.mean()))
    return {"center": center.tolist(), "scale": scale.tolist(), "weights": weights.tolist(),
            "intercept_s": float(y.mean()), "penalty": 20}


def forecast(model, row, fit):
    if model == "last":
        return row.last_s
    if model == "rolling":
        return row.rolling_s
    adjustment = fit["intercept_s"] + sum(
        w * (value - center) / scale for value, w, center, scale in
        zip(row.features, fit["weights"], fit["center"], fit["scale"], strict=True))
    return max(1.0, row.rolling_s + adjustment)


def scores(rows, name, fit=None, radius=None):
    errors = [r.target_s - forecast(name, r, fit) for r in rows if r.target_s is not None]
    if not errors:
        raise ValueError("No scored predictions")
    result = {"decisions": len(rows), "scored": len(errors), "missing_outcomes": len(rows)-len(errors),
              "mae_s": float(np.mean(np.abs(errors))), "rmse_s": float(np.sqrt(np.mean(np.square(errors)))),
              "mean_signed_error_s": float(np.mean(errors))}
    if radius is not None:
        result.update(empirical_interval_coverage=sum(abs(e) <= radius for e in errors) / len(errors),
                      interval_width_s=2 * radius)
    return result


def calibration_radius(rows, model, fit):
    residuals = sorted(abs(r.target_s - forecast(model, r, fit))
                       for r in rows if r.target_s is not None)
    order = math.ceil((1 + len(residuals)) * (1 - ALPHA))
    if order > len(residuals):
        raise ValueError("Insufficient calibration outcomes")
    return residuals[order - 1]


def run():
    development = [race_data(*key) for key in DEVELOPMENT]
    calibration, calibration_meta = race_data(*CALIBRATION)
    # The held-out evidence is not opened until model choice and calibration are frozen.
    validation = []
    for idx in range(1, len(development)):
        past = [r for rows, _ in development[:idx] for r in rows]
        current, meta = development[idx]
        if max(row.as_of_us for row in past) >= min(row.as_of_us for row in current):
            raise ValueError("Races are not strictly chronological")
        trial_fit = fit_ridge(past)
        validation.append({"race": meta["race"], "models": {
            m: scores(current, m, trial_fit) for m in MODELS}})
    rank = {m: float(np.mean([fold["models"][m]["mae_s"] for fold in validation])) for m in MODELS}
    selected = min(MODELS, key=lambda m: rank[m])
    train = [r for rows, _ in development for r in rows]
    if max(r.as_of_us for r in train) >= min(r.as_of_us for r in calibration):
        raise ValueError("Calibration is not strictly after development")
    fit = fit_ridge(train)
    radii = {m: calibration_radius(calibration, m, fit) for m in MODELS}
    holdout, holdout_meta = race_data(*HOLDOUT)
    if max(r.as_of_us for r in calibration) >= min(r.as_of_us for r in holdout):
        raise ValueError("Holdout is not strictly after calibration")
    return {
        "model_version": MODEL_VERSION,
        "evidence": "chronological_single_holdout_backtest",
        "target": "Duration in seconds of the next recorded lap by the same driver",
        "prediction_time": "Previous recorded lap start plus its observed duration, in UTC microseconds",
        "features": {"rolling_s": "Median of up to three prior completed contiguous lap timings",
                     "ridge_adjustment": list(FEATURES),
                     "future_feature_policy": "No target lap or eventual classification fields in features"},
        "selection": {"metric": "Mean across pre-holdout walk-forward race MAE",
                      "scores": rank, "selected": selected, "folds": validation},
        "calibration": {"data": calibration_meta, "nominal_coverage": 1 - ALPHA,
                        "method": "Finite-sample residual rank, symmetric empirical band",
                        "residual_radius_s": radii},
        "development": [meta for _, meta in development],
        "fit": {"ridge": fit},
        "holdout": {"data": holdout_meta, "models": {
            m: scores(holdout, m, fit, radii[m]) for m in MODELS}},
        "promotion_state": "research_only",
        "promotion_checks": {
            "holdout_race_count": 1,
            "independent_heldout_multi_race_review": False,
            "selected_model_beats_last_lap_on_holdout_mae":
                scores(holdout, selected, fit)["mae_s"] < scores(holdout, "last", fit)["mae_s"],
        },
        "limitations": [
            "Timestamp derives from approximate provider lap-start fields; live publication delay is unknown.",
            "Future missing or ambiguous durations are not scored; counts remain visible.",
            "Includes observed pit and neutralisation outcomes. The target is not clean-air pace or causal tyre performance.",
            "Lap residuals are dependent and differ across races; nominal interval coverage has no cross-circuit guarantee.",
            "Monaco was previously explored for unrelated APEX research. It was held out from this model fitting and calibration, not an independently sealed validation set.",
            "Single holdout circuit. No population reliability, live forecast availability or professional quality is established.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "data" / "predictive_pace.json")
    a = parser.parse_args()
    report = run()
    a.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=a.output.parent, prefix=".pred-",
                                     delete=False) as stream:
        path = Path(stream.name)
        json.dump(report, stream, indent=2, allow_nan=False)
    try:
        os.replace(path, a.output)
    finally:
        path.unlink(missing_ok=True)
    print(a.output)
    print(json.dumps({k: v for k, v in report["holdout"]["models"].items()}, indent=2))


if __name__ == "__main__":
    main()
