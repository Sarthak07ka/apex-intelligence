"""Phase-aware next-lap pace challenge with fixed chronological races and no deployment."""
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
from itertools import groupby
from pathlib import Path
from statistics import median
import json
import math
import os
import tempfile

from research.predict_pace import make_rows
from research.session_index import ROOT, index_path, open_read

DEVELOPMENT = ((2023, 1), (2023, 2), (2023, 3), (2023, 4))
CALIBRATION = ((2023, 5),)
HOLDOUT = ((2023, 6), (2023, 7))
WARMUP_LIMIT = 6
ROBUST_GATE_SECONDS = 4.0
ESTIMATORS = ("last", "guarded")


def regime_timeline(messages):
    """Translate precise race-control tokens without looking ahead."""
    timeline = []
    phase = "unknown"
    for timestamp, message in sorted(messages):
        if message in {"SESSION STARTED", "STANDING START"}:
            phase = "running"
        elif message in {"SAFETY CAR DEPLOYED", "VIRTUAL SAFETY CAR DEPLOYED", "RED FLAG", "SESSION ABORTED"}:
            phase = "neutralized"
        elif message == "TRACK CLEAR" and phase == "neutralized":
            phase = "unknown"  # A clear track report during an aborted race need not be green.
        elif message in {"SESSION FINISHED", "CHEQUERED FLAG"}:
            phase = "finished"
        if not timeline or phase != timeline[-1][1]:
            timeline.append((timestamp, phase))
    return timeline


def decision_rows(race, laps, control):
    timeline = regime_timeline(control)
    cutoffs = [t for t, _ in timeline]
    references = defaultdict(list)
    target_starts = defaultdict(set)
    for driver, stamp, lap in laps:
        if stamp is not None and isinstance(lap.get("lap_number"), int):
            target_starts[driver, lap["lap_number"]].add(stamp)
    for cutoff, rows in groupby(make_rows(race, laps), key=lambda r: r.as_of_us):
        idx = bisect_right(cutoffs, cutoff) - 1
        phase = timeline[idx][1] if idx >= 0 else "unknown"
        if phase == "finished":
            continue
        rows = list(rows)
        for row in rows:
            # No synthetic tie breaking. Current records only affect future decisions.
            history = references[row.driver]
            reliable = [s for _, s in history[-WARMUP_LIMIT:]]
            ref = median(reliable) if len(reliable) >= 3 else None
            last_pit_out = bool(row.features[1])
            guarded = row.last_s
            if phase == "running" and ref is not None and (
                last_pit_out or abs(row.last_s - ref) > ROBUST_GATE_SECONDS
            ):
                guarded = ref
            # Audit of nominal forecast timing. The next lap start is never
            # used to decide eligibility or modify the issued prediction.
            stamps = target_starts[row.driver, row.target_lap]
            lead_s = (next(iter(stamps)) - cutoff) / 1e6 if len(stamps) == 1 else None
            yield {
                "start_minus_cutoff_s": lead_s,
                "cutoff": cutoff, "phase": phase, "target": row.target_s,
                "last": row.last_s, "guarded": guarded,
                "intervened": guarded != row.last_s,
            }
        # No target outcomes are read by the feature update.
        for row in rows:
            if phase == "running" and not bool(row.features[1]):
                # Keep only past observed laps, and avoid poisoning the baseline
                # with a timing interruption longer than a typical racing lap.
                current = references[row.driver]
                if not current or abs(row.last_s - median(s for _, s in current[-WARMUP_LIMIT:])) < 12:
                    if row.target_lap > 2 and 50 < row.last_s < 160:
                        current.append((row.target_lap, row.last_s))


def collect(season, round_number):
    with closing(open_read(index_path(season, round_number))) as db:
        identity = dict(db.execute("SELECT * FROM identity").fetchone())
        laps = [(r[0], r[1], json.loads(r[2])) for r in db.execute(
            "SELECT driver,time_us,payload FROM samples WHERE endpoint='laps'")]
        control = [(r[0], json.loads(r[1]).get("message") or "") for r in db.execute(
            "SELECT time_us,payload FROM samples WHERE endpoint='race_control' AND time_us IS NOT NULL")]
        sources = {row[0]: json.loads(row[1] or "[]") for row in db.execute(
            "SELECT endpoint,provenance FROM partitions WHERE driver=0 AND endpoint IN ('laps','race_control')")}
    if (identity["season"], identity["round"]) != (season, round_number):
        raise ValueError("Index identity differs from requested race")
    rows = list(decision_rows(f"{season}-{round_number}", laps, control))
    if not rows:
        raise ValueError(f"No rows for {season}-{round_number}")
    return identity, sources, rows


def metrics(rows, model, radius=None):
    errors = [abs(r["target"] - r[model]) for r in rows if r["target"] is not None]
    report = {
        "issued": len(rows), "scored": len(errors), "censored": len(rows) - len(errors),
        "interventions": sum(r["intervened"] for r in rows),
        "mae_s": sum(errors) / len(errors) if errors else None,
        "median_absolute_error_s": median(errors) if errors else None,
        "rmse_s": math.sqrt(sum(e*e for e in errors) / len(errors)) if errors else None,
    }
    if radius is not None:
        report.update(interval_width_s=radius*2,
                      interval_coverage=sum(e <= radius for e in errors)/len(errors) if errors else None)
    return report


def audit():
    development = [collect(*key) for key in DEVELOPMENT]
    calibration = [collect(*key) for key in CALIBRATION]
    if max(r["cutoff"] for _,_,rows in development for r in rows) >= min(
        r["cutoff"] for _,_,rows in calibration for r in rows
    ):
        raise ValueError("Calibration must be later than development")
    dev_metrics = [{m: metrics(rows, m) for m in ESTIMATORS} for _,_,rows in development]
    radii = {}
    for model in ESTIMATORS:
        errors = sorted(abs(row["target"] - row[model]) for _,_,rows in calibration
                        for row in rows if row["target"] is not None)
        rank = math.ceil((len(errors)+1)*.9)
        if rank > len(errors):
            raise ValueError("Insufficient calibration outcomes")
        radii[model] = errors[rank-1]
    test = []
    for key in HOLDOUT:
        identity, sources, rows = collect(*key)
        if min(row["cutoff"] for row in rows) <= max(
            r["cutoff"] for _,_,previous in calibration for r in previous
        ):
            raise ValueError("Holdout must be later than calibration")
        strata = {
            phase: {m: metrics([r for r in rows if r["phase"] == phase], m, radii[m])
                    for m in ESTIMATORS}
            for phase in ("running", "neutralized", "unknown")
        }
        test.append({"race": identity, "source_provenance": sources,
                     "models": {m: metrics(rows, m, radii[m]) for m in ESTIMATORS},
                     "issue_time_phase": strata,
                     "intervened_slice": {m: metrics([r for r in rows if r["intervened"]], m) for m in ESTIMATORS},
                     "timing_audit": {
                         "already_started": sum(r["start_minus_cutoff_s"] is not None and r["start_minus_cutoff_s"] < 0 for r in rows),
                         "unknown_start": sum(r["start_minus_cutoff_s"] is None for r in rows),
                         "strict_before_nominal_start": {
                             m: metrics([r for r in rows if r["start_minus_cutoff_s"] is not None
                                            and r["start_minus_cutoff_s"] >= 0], m, radii[m])
                             for m in ESTIMATORS},
                         "meaning": "Post-hoc provider timing diagnostic, not an eligibility filter."
                     }})
    return {
        "version": "regime-guarded-next-lap-v1", "status": "research_backtest_only",
        "target": "Next recorded lap time in seconds",
        "decision_time": "Previous provider lap start plus recorded duration",
        "development": [{"race": data[0], "source_provenance": data[1], "models": scores}
                        for data,scores in zip(development, dev_metrics, strict=True)],
        "calibration": [{"race": identity, "source_provenance": sources}
                        for identity,sources,_ in calibration],
        "holdout": test, "nominal_interval_coverage": .9, "calibration_radii_s": radii,
        "gate": "Use prior robust pace if issue-time state is running, three prior references exist, and last lap is a pit-out lap or differs by more than four seconds",
        "limitations": [
            "Phase is the latest recognized race-control state at issue, not actual track-wide green running or the future target lap phase.",
            "Provider observation timestamps are a receipt-time proxy. Some estimated lap completions can overlap the following lap start.",
            "No causal tyre or strategy conclusions. Missing labels remain censored.",
            "Two race holdouts cannot establish broad coverage or reliability. Calibration on one race gives no generalisation guarantee.",
        ],
    }


def main():
    target = ROOT / "data/predictive_pace_regime.json"
    report = audit()
    with tempfile.NamedTemporaryFile("w", dir=target.parent, delete=False) as draft:
        name = Path(draft.name)
        json.dump(report, draft, allow_nan=False, indent=2)
    try:
        os.replace(name, target)
    finally:
        name.unlink(missing_ok=True)
    print(target)
    for entry in report["holdout"]:
        print(entry["race"]["round"], entry["models"], entry["intervened_slice"])


if __name__ == "__main__":
    main()
