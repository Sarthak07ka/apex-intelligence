"""Frozen split backtest for the next reported close-follow timing state.

The target is a source timing proxy and never a verified overtake.
"""
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
import argparse
import json
import math
import os
from pathlib import Path
import tempfile

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit

from research.encounters import numeric_gap
from research.session_index import ROOT, index_path, open_read, iso_utc

VERSION = "close-gap-v1"
SPLITS = {"train": ((2023,1),(2023,2),(2023,3),(2023,4)),
          "calibration": ((2023,5),), "test": ((2024,8),)}
HORIZON_US = 10_000_000
LOOKBACK_US = 5_000_000
FRESH_US = 3_000_000
FEATURE_NAMES = ("log_current_gap_s", "log_gap_change_last_5s", "observation_age_s")


def last_reading(rows, times, at):
    idx = bisect_right(times, at) - 1
    return rows[idx] if idx >= 0 and at - times[idx] <= FRESH_US else None


def feature_vector(rows, times, at):
    last = last_reading(rows, times, at)
    prior = last_reading(rows, times, at - LOOKBACK_US)
    if last is None or prior is None or prior[0] >= last[0]:
        return None
    now_gap, prior_gap = numeric_gap(last[1]), numeric_gap(prior[1])
    if now_gap is None or prior_gap is None:
        return None
    return (
        [math.log1p(now_gap), math.log1p(now_gap) - math.log1p(prior_gap),
         (at-last[0])/1e6],
        now_gap <= 1,
    )


def phase_changes(messages):
    """Return coarse observed phase transitions. Unrecognized messages do not advance state."""
    transitions = []
    state = "unknown"
    for stamp, row in messages:
        text = (row.get("message") or "").upper()
        if text in ("RED FLAG", "VIRTUAL SAFETY CAR DEPLOYED", "SAFETY CAR DEPLOYED"):
            state = "neutralized"
        elif text in ("SESSION STARTED", "TRACK CLEAR", "GREEN FLAG"):
            state = "running_or_restart"
        elif row.get("flag") == "CHEQUERED":
            state = "finished"
        else:
            continue
        transitions.append((stamp, state))
    return transitions


def race_examples(path):
    with closing(open_read(path)) as db:
        identity = dict(db.execute("SELECT * FROM identity").fetchone())
        result = db.execute(
            "SELECT time_us,payload FROM samples WHERE endpoint='race_control' "
            "AND time_us IS NOT NULL ORDER BY time_us,rowid")
        messages = [(t, json.loads(payload)) for t,payload in result]
        start = next((t for t,row in messages if row.get("message") == "SESSION STARTED"), None)
        end = next((t for t,row in messages if row.get("flag") == "CHEQUERED"), None)
        if start is None or end is None or end <= start:
            raise ValueError(f"{path.name} lacks supported race start and end")
        roster = {row[0] for row in db.execute(
            "SELECT DISTINCT driver FROM samples WHERE endpoint='drivers' AND driver>0")}
        if not roster:
            raise ValueError(f"{path.name} lacks a driver roster")
        groups = defaultdict(list)
        for car, t, payload in db.execute(
            "SELECT driver,time_us,payload FROM samples WHERE endpoint='intervals' "
            "AND driver>0 AND time_us IS NOT NULL ORDER BY driver,time_us,rowid"):
            groups[car].append((t, json.loads(payload)))
    phases = phase_changes(messages)
    phase_times = [stamp for stamp, _ in phases]
    x, y, persistence, at_phase = [], [], [], []
    total = issued = 0
    # Fixed race grid; official finish is used only to bound retrospective evaluation.
    for driver in sorted(roster):
        rows = groups[driver]
        times = [row[0] for row in rows]
        for t in range(start + 20_000_000, end - HORIZON_US + 1, HORIZON_US):
            total += 1
            feature = feature_vector(rows, times, t)
            if feature is None:
                continue
            issued += 1
            future = last_reading(rows, times, t + HORIZON_US)
            if future is None or future[0] <= t:
                continue
            label = numeric_gap(future[1])
            if label is None:
                continue
            x.append(feature[0])
            persistence.append(int(feature[1]))
            y.append(int(label <= 1))
            i = bisect_right(phase_times, t) - 1
            at_phase.append(phases[i][1] if i >= 0 else "unknown")
    return {
        "race": identity, "started_at": iso_utc(start), "opportunities": total,
        "roster_drivers": len(roster), "drivers_with_interval_stream": len(roster.intersection(groups)),
        "eligible_forecasts": issued, "scoreable_forecasts": len(y),
        "positive_scoreable": sum(y), "x": x, "y": y, "persistence": persistence, "phase": at_phase,
    }


def fit_logistic(x, y, penalty):
    x = np.asarray(x)
    y = np.asarray(y)
    if len(np.unique(y)) < 2:
        raise ValueError("Development set requires both labels")
    x = np.column_stack((np.ones(len(x)), x))

    def objective(beta):
        z = x @ beta
        p = expit(z)
        shrink = np.r_[0, beta[1:]]
        return float(np.mean(np.logaddexp(0, z) - y*z) + .5*penalty*(shrink@shrink)), (
            x.T @ (p-y) / len(y) + penalty*shrink)

    model = minimize(objective, np.zeros(x.shape[1]), jac=True, method="L-BFGS-B")
    if not model.success:
        raise ValueError("Logistic fit did not converge")
    return model.x


def probabilities(beta, x):
    x = np.asarray(x)
    return expit(beta[0] + x @ beta[1:])


def average_precision(y, p):
    """Tie-aware non-interpolated precision recall area."""
    positives = sum(y)
    if not positives:
        return None
    ranked = sorted(zip(map(float,p),map(int,y)), reverse=True)
    tp = seen = 0
    area = 0.
    while seen < len(ranked):
        score = ranked[seen][0]
        new_tp = 0
        while seen < len(ranked) and ranked[seen][0] == score:
            new_tp += ranked[seen][1]
            seen += 1
        tp += new_tp
        area += (new_tp / positives) * (tp / seen)
    return area


def scores(y, p):
    if not len(y):
        return {"n": 0, "brier": None, "log_loss": None, "average_precision": None, "calibration": []}
    y = np.asarray(y)
    p = np.clip(p, 1e-9, 1 - 1e-9)
    calibration = []
    for i in range(10):
        mask = (p >= i/10) & (p < (i+1)/10)
        if mask.any():
            calibration.append({"lower": i/10, "n": int(mask.sum()),
                                "forecast": float(p[mask].mean()), "actual": float(y[mask].mean())})
    return {"n": len(y), "positives": int(y.sum()), "brier": float(np.mean((p-y)**2)),
            "log_loss": float(-np.mean(y*np.log(p)+(1-y)*np.log1p(-p))),
            "average_precision": average_precision(y, p), "calibration": calibration}


def combine(races, key):
    return [value for race in races for value in race[key]]


def train(split_rows):
    dev = split_rows["train"]
    cal = split_rows["calibration"]
    xt = np.asarray(combine(dev, "x"))
    yt = np.asarray(combine(dev, "y"))
    xc = np.asarray(combine(cal, "x"))
    yc = np.asarray(combine(cal, "y"))
    if len(xt) < 500 or len(xc) < 100 or len(np.unique(yc)) < 2:
        raise ValueError("Insufficient development or calibration support")
    mu, scale = xt.mean(axis=0), xt.std(axis=0)
    scale[scale == 0] = 1
    beta = fit_logistic((xt-mu)/scale, yt, .005)
    # Calibration learns one adjustment on a separate race and never sees holdout labels.
    raw_cal = np.clip(probabilities(beta, (xc-mu)/scale), 1e-9, 1-1e-9)
    log_odds = np.log(raw_cal/(1-raw_cal))
    offset = minimize(
        lambda a: float(np.mean(np.logaddexp(0, log_odds+a[0])
                               - yc*(log_odds+a[0]))),
        [0.0], bounds=[(-4,4)], method="L-BFGS-B")
    if not offset.success:
        raise ValueError("Calibration did not converge")
    calibrated = beta.copy()
    calibrated[0] += offset.x[0]
    persistence = np.asarray(combine(dev, "persistence"))
    conditionals = [float((yt[persistence == i].sum()+1)/((persistence == i).sum()+2)) for i in (0,1)]
    return dict(mean=mu.tolist(), scale=scale.tolist(), coefficients=beta.tolist(),
                calibrated_coefficients=calibrated.tolist(), calibration_intercept=float(offset.x[0]),
                train_prevalence=float((yt.sum()+1)/(len(yt)+2)), persistence_probabilities=conditionals)


def evaluate(race, model, subgroup=False):
    y = race["y"]
    if not y:
        return {"n": 0}
    x = (np.asarray(race["x"]) - model["mean"]) / model["scale"]
    report = {
        "development_prevalence": scores(y, np.full(len(y), model["train_prevalence"])),
        "current_state_persistence": scores(y, np.asarray(model["persistence_probabilities"])[race["persistence"]]),
        "regularized_logistic": scores(y, probabilities(np.asarray(model["coefficients"]), x)),
        "intercept_calibrated_logistic": scores(y, probabilities(np.asarray(model["calibrated_coefficients"]), x)),
    }
    if not subgroup:
        report["diagnostics_by_phase_at_issue"] = {
            phase: evaluate({key: [v for v, observed in zip(race[key], race["phase"]) if observed == phase]
                             for key in ("x","y","persistence","phase")}, model, subgroup=True)
            for phase in sorted(set(race["phase"]))
        }
    return report


def build():
    split_rows = {name: [race_examples(index_path(*race)) for race in races] for name,races in SPLITS.items()}
    order = [r["started_at"] for group in split_rows.values() for r in group]
    if order != sorted(set(order)):
        raise ValueError("Split race start timestamps are not strictly increasing")
    model = train({key: split_rows[key] for key in ("train", "calibration")})
    holdout = [{"sample": {k:v for k,v in r.items() if k not in {"x","y","persistence","phase"}},
                "models": evaluate(r, model)} for r in split_rows["test"]]
    return {
        "version": VERSION, "status": "research_backtest_only",
        "target": "Positive numeric source interval at most one second at the 10-second horizon",
        "features": FEATURE_NAMES, "horizon_seconds": 10, "freshness_seconds": 3,
        "splits": SPLITS, "source": "OpenF1 race control and interval provider observations",
        "fit": model, "holdout": holdout,
        "training_data": {name: [{k:v for k,v in race.items() if k not in {"x","y","persistence","phase"}}
                                 for race in rows] for name,rows in split_rows.items() if name != "test"},
        "limitations": ["This predicts a provider timing state, not a pass or opponent-specific conversion.",
                        "Scores are conditional on supported numeric future observations; other forecasts are censored.",
                        "Rows within a race are dependent. One separately held-out race does not establish generalisation.",
                        "The index uses source observation time as an availability proxy, not a historical receipt log.",
                        "Race neutralisation and pit cycles are not removed from the timing-state target.",
                        "The holdout race was previously explored for other APEX research; no model or threshold was tuned on its scores.",
                        "No live inference or deployable pass probabilities."],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT/"data/predictive_gap.json")
    args = parser.parse_args()
    result = build()
    args.output.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.NamedTemporaryFile("w", dir=args.output.parent, delete=False) as draft:
        name = draft.name
        json.dump(result, draft, indent=2, allow_nan=False)
    os.replace(name, args.output)
    print(args.output)


if __name__ == "__main__":
    main()
