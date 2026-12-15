"""Race-block backtest of conditional, pre-stop-relative pit-window cost."""
from argparse import ArgumentParser
from collections import defaultdict
from contextlib import closing
from datetime import date, datetime, timezone
import json
from math import ceil, sqrt
import os
from pathlib import Path
from statistics import mean, median
import tempfile

from research.session_index import ROOT, open_read
from research.strategy import lap_seconds

MIN_TRAIN = 6
MIN_CALIBRATION = 4
MIN_HOLDOUT = 4
ALPHA = .2
VERSION = "pit-window-proxy-v1"
MODELS = ("historical_median", "shrunken_circuit_window")


def extract(laps, stops):
    timings = {(row["driverId"], int(group["number"])): lap_seconds(row.get("time"))
               for group in laps for row in group["Timings"]}
    stops_by_driver = defaultdict(set)
    for row in stops:
        stops_by_driver[row["driverId"]].add(int(row["lap"]))
    observations = []
    excluded = defaultdict(int)
    for driver, pit_laps in sorted(stops_by_driver.items()):
        for pit_lap in sorted(pit_laps):
            prior_stops = {n for n in pit_laps if n < pit_lap}
            excluded_reference = {n + offset for n in prior_stops for offset in (-1, 0, 1, 2)}
            baseline_laps = [n for n in range(max(2, pit_lap - 8), pit_lap)
                             if n not in excluded_reference and timings.get((driver, n)) is not None]
            if len(baseline_laps) < 4:
                excluded["fewer_than_four_prior_reference_laps"] += 1
                continue
            if pit_lap + 1 in pit_laps:
                excluded["next_lap_second_stop"] += 1
                continue
            pair = [timings.get((driver, n)) for n in (pit_lap, pit_lap + 1)]
            if any(x is None for x in pair):
                excluded["missing_outcome_laps"] += 1
                continue
            baseline = median(timings[driver, n] for n in baseline_laps)
            observations.append({"target_s": sum(pair) - 2 * baseline,
                                 "driver_id": driver, "planned_pit_lap": pit_lap,
                                 "cutoff_completed_lap": pit_lap - 1,
                                 "reference_laps": baseline_laps, "pre_stop_median_s": baseline})
    unique_stops = sum(map(len, stops_by_driver.values()))
    return observations, dict(excluded), unique_stops


def load_races(catalog):
    with closing(open_read(catalog)) as db:
        rows = db.execute("""
            SELECT r.season, r.round, r.body, laps.body AS laps, pits.body AS pits
            FROM races r
            JOIN details laps ON r.season=laps.season AND r.round=laps.round AND laps.kind='laps'
            JOIN details pits ON r.season=pits.season AND r.round=pits.round AND pits.kind='pitStops'
        """).fetchall()
    races = []
    for row in rows:
        metadata = json.loads(row["body"])
        reported_date = date.fromisoformat(metadata["date"])
        observations, excluded, count = extract(json.loads(row["laps"]), json.loads(row["pits"]))
        races.append({"race": f"{row['season']}-{row['round']}", "date": reported_date.isoformat(),
                      "circuit": metadata["Circuit"]["circuitId"], "observations": observations,
                      "excluded": excluded, "stops": count})
    return sorted(races, key=lambda r: r["date"])


def window(lap):
    return "early" if lap <= 20 else "middle" if lap <= 40 else "late"


def fit(train):
    midpoints = [median(x["target_s"] for x in race["observations"]) for race in train]
    groups = defaultdict(list)
    for race in train:
        by_window = defaultdict(list)
        for x in race["observations"]:
            by_window[window(x["planned_pit_lap"])].append(x["target_s"])
        for stop_window, values in by_window.items():
            if len(values) >= 3:
                groups[race["circuit"], stop_window].append(median(values))
    center = median(midpoints)
    effects = {}
    for (circuit, stop_window), values in sorted(groups.items()):
        n = len(values)
        effects.setdefault(circuit, {})[stop_window] = {
            "races": n, "offset_s": (median(values) - center) * n / (n + 3)}
    return {"global_median_s": center, "circuit_window_offsets": effects}


def forecast(model, params, race, row):
    effect = params["circuit_window_offsets"].get(race["circuit"], {}).get(
        window(row["planned_pit_lap"]), {})
    return params["global_median_s"] + (effect.get("offset_s", 0) if model != MODELS[0] else 0)


def residuals(model, params, race):
    return [x["target_s"] - forecast(model, params, race, x) for x in race["observations"]]


def calibrated_radius(scores, alpha=ALPHA):
    # One maximum absolute residual per calibration race to retain race grouping.
    rank = ceil((len(scores) + 1) * (1 - alpha))
    return sorted(scores)[rank-1] if rank <= len(scores) else None


def backtest(races):
    races = sorted(races, key=lambda race: date.fromisoformat(race["date"]))
    eligible = [r for r in races if len(r["observations"]) >= 8]
    splits = {"eligible_races": len(eligible), "races": [
        {**{k: r[k] for k in ("race", "date", "circuit", "stops", "excluded")},
         "included": len(r["observations"])} for r in races]}
    base = {"model_version": VERSION, "evidence": "chronological_historical_backtest",
            "prediction_cutoff": "After completion of lap n-1 for an assumed planned pit on lap n.",
            "horizon": "End of lap n+1.",
            "target": "Lap n plus lap n+1 minus twice the median of up to eight pre-stop laps.",
            "scope": "Observed stops with available outcomes. Failed or alternate strategies have no inferred outcomes.",
            "constraints": ["Within-race weather, traffic, fuel and neutralisation are not modelled.",
                            "Jolpica stop-lap convention may shift the two-lap window.",
                            "Race-block coverage requires comparable calibration and future races.",
                            "No claim of net pit lane loss, causal value, or optimal pit timing."],
            **splits}
    minimum = MIN_TRAIN + MIN_CALIBRATION + MIN_HOLDOUT
    if len(eligible) < minimum or len({r["date"] for r in eligible}) != len(eligible):
        return {**base, "status": "abstained",
                "reason": f"Require {minimum} eligible races with unambiguous dates, ≥8 observations each."}
    holdout_size = max(MIN_HOLDOUT, int(len(eligible) * .25))
    calibration_size = max(MIN_CALIBRATION, int(len(eligible) * .25))
    train, calibration, holdout = (eligible[:-(holdout_size + calibration_size)],
                                 eligible[-(holdout_size + calibration_size):-holdout_size],
                                 eligible[-holdout_size:])
    params = fit(train)
    reports = {}
    for model in MODELS:
        radius = calibrated_radius([max(map(abs, residuals(model, params, r))) for r in calibration])
        race_metrics = []
        for race in holdout:
            errors = residuals(model, params, race)
            covered = None if radius is None else mean(abs(e) <= radius for e in errors)
            race_metrics.append({"race": race["race"], "included": len(errors),
                                 "mae_s": mean(map(abs, errors)), "mse_s2": mean(e * e for e in errors),
                                 "stop_coverage": covered})
        reports[model] = {
            "race_weighted_mae_s": mean(r["mae_s"] for r in race_metrics),
            "race_weighted_rmse_s": sqrt(mean(r["mse_s2"] for r in race_metrics)),
            "nominal_simultaneous_race_coverage": 1 - ALPHA,
            "radius_s": radius,
            "simultaneous_heldout_race_coverage": (None if radius is None else
                mean(r["stop_coverage"] == 1 for r in race_metrics)),
            "race_weighted_stop_coverage": (None if radius is None else
                mean(r["stop_coverage"] for r in race_metrics)),
            "holdout_race_metrics": race_metrics,
        }
    return {**base, "status": "research_only", "parameters": params,
            "split": {key: [r["race"] for r in group] for key, group in
                      (("train", train), ("calibration", calibration), ("holdout", holdout))},
            "models": reports}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, default=ROOT.parent / "backend/data/apex.sqlite")
    parser.add_argument("--output", type=Path, default=ROOT / "data/predict_strategy.json")
    parser.add_argument("--through", type=date.fromisoformat,
                        help="Include races on or before this UTC calendar date")
    parser.add_argument("--races", nargs="+", help="Pin a previously recorded set of race IDs")
    args = parser.parse_args()
    races = load_races(args.catalog)
    if args.races:
        missing = set(args.races) - {race["race"] for race in races}
        if missing:
            parser.error(f"Lap and pit records missing for {', '.join(sorted(missing))}")
        races = [race for race in races if race["race"] in args.races]
    if args.through:
        races = [race for race in races if date.fromisoformat(race["date"]) <= args.through]
    report = {**backtest(races), "generated_at": datetime.now(timezone.utc).isoformat(),
              "through": args.through.isoformat() if args.through else None}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=args.output.parent, delete=False) as draft:
        temporary = Path(draft.name)
        json.dump(report, draft, allow_nan=False, indent=2)
    os.replace(temporary, args.output)
    print(json.dumps({k: v for k, v in report.items() if k in
                      {"status", "reason", "eligible_races", "split", "models"}}, indent=2))


if __name__ == "__main__":
    main()
