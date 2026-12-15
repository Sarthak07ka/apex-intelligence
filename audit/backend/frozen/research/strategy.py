"""Reproducible pit-window study and deterministic strategy sensitivity model."""
import argparse
from contextlib import closing
import json
import math
import os
from pathlib import Path
from statistics import median, quantiles
import tempfile

from research.session_index import ROOT, open_read


def lap_seconds(value):
    try:
        minutes, seconds = value.split(":")
        result = int(minutes) * 60 + float(seconds)
        return result if math.isfinite(result) and result > 0 else None
    except (AttributeError, ValueError):
        return None


def pit_window_study(laps, stops):
    """Two-lap excess around each recorded stop versus local same-driver pace."""
    timings = {
        (row["driverId"], int(group["number"])): lap_seconds(row.get("time"))
        for group in laps for row in group["Timings"]
    }
    stop_laps = {}
    for stop in stops:
        stop_laps.setdefault(stop["driverId"], set()).add(int(stop["lap"]))
    observations = []
    excluded = {"overlapping_stop_windows": 0, "missing_pair": 0, "insufficient_reference_laps": 0}
    for driver, laps_with_stops in sorted(stop_laps.items()):
        contaminated = {lap + offset for lap in laps_with_stops for offset in (-1, 0, 1, 2)}
        for pit_lap in sorted(laps_with_stops):
            if any(0 < abs(pit_lap - other) <= 2 for other in laps_with_stops):
                excluded["overlapping_stop_windows"] += 1
                continue
            pair = [timings.get((driver, lap)) for lap in (pit_lap, pit_lap + 1)]
            if any(value is None for value in pair):
                excluded["missing_pair"] += 1
                continue
            references = [
                timings[driver, lap] for lap in range(max(2, pit_lap - 7), pit_lap + 9)
                if lap not in contaminated and timings.get((driver, lap)) is not None
            ]
            if len(references) < 5:
                excluded["insufficient_reference_laps"] += 1
                continue
            observations.append({"driver_id": driver, "stop_lap": pit_lap,
                                 "reference_laps": len(references),
                                 "two_lap_excess_s": round(sum(pair) - 2 * median(references), 3)})
    excess = [row["two_lap_excess_s"] for row in observations]
    quartiles = quantiles(excess, n=4, method="inclusive") if len(excess) >= 4 else None
    return {
        "method": "Same-driver median reference within seven laps before or eight after the stop",
        "evidence": "observational_proxy",
        "denominator": len(stops), "included": len(excess), "excluded": excluded,
        "estimate": {"median_s": round(median(excess), 3) if excess else None,
                     "p25_s": round(quartiles[0], 3) if quartiles else None,
                     "p75_s": round(quartiles[2], 3) if quartiles else None},
        "uncertainty": "Quartiles measure observed spread. Repeated stops from the same car are dependent.",
        "limitations": ["Stop lap convention and the following lap define the event window.",
                        "Fuel, compound, warm-up, traffic, race phase and neutralisation are uncontrolled.",
                        "The excess is a descriptive proxy rather than a calibrated net pit-lane loss."],
        "observations": observations,
    }


def evaluate_pit_windows(laps_remaining, old_age, candidate_after, old_slope, new_slope,
                         new_delta, pit_cost):
    """Compare linear pace projections against staying out for the horizon."""
    numeric = (old_slope, new_slope, new_delta, pit_cost)
    if not 1 <= laps_remaining <= 100 or not 0 <= old_age <= 100:
        raise ValueError("laps_remaining must be 1–100 and old_age 0–100")
    if any(not math.isfinite(x) or abs(x) > 300 for x in numeric) or pit_cost < 0:
        raise ValueError("Pace parameters must be finite, within 300 seconds, and pit cost nonnegative")
    if any(not 0 <= lap < laps_remaining for lap in candidate_after):
        raise ValueError("Each pit option must leave at least one lap on the new tyres")
    old_trace = [old_slope * (old_age + i) for i in range(laps_remaining)]
    staying = sum(old_trace)
    outcomes = []
    for after in sorted(set(candidate_after)):
        new_trace = [new_delta + new_slope * i for i in range(laps_remaining - after)]
        pitting = sum(old_trace[:after]) + pit_cost + sum(new_trace)
        outcomes.append({"pit_after_completed_laps": after,
                         "delta_vs_stay_out_s": round(pitting - staying, 4)})
    return {"evidence": "simulation", "options": outcomes,
            "inputs": dict(laps_remaining=laps_remaining, old_age=old_age, old_slope=old_slope,
                           new_slope=new_slope, new_delta=new_delta, pit_cost=pit_cost),
            "assumptions": "Linear pace, fixed pit cost, clean air. No traffic, neutralisation, weather or tyre rules.",
            "sign": "Negative delta means faster in this specified scenario."}


def build_study(season, round_number, catalog):
    with closing(open_read(catalog)) as db:
        rows = {r["kind"]: json.loads(r["body"]) for r in db.execute(
            "SELECT kind,body FROM details WHERE season=? AND round=?", (season, round_number))}
    if not rows.get("laps") or not rows.get("pitStops"):
        raise ValueError("This race has no complete Jolpica lap and pit input pair")
    study = {"season": season, "round": round_number, "source": [
        f"https://api.jolpi.ca/ergast/f1/{season}/{round_number}/laps.json",
        f"https://api.jolpi.ca/ergast/f1/{season}/{round_number}/pitstops.json",
    ], **pit_window_study(rows["laps"], rows["pitStops"])}
    target = ROOT / "data" / f"{season}_{round_number}_strategy.json"
    with tempfile.NamedTemporaryFile(mode="w", dir=target.parent, prefix=".strategy-", delete=False) as file:
        name = file.name
        json.dump(study, file, allow_nan=False, indent=2)
    os.replace(name, target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("season", type=int)
    parser.add_argument("round", type=int)
    parser.add_argument("--catalog", type=Path, default=ROOT.parent / "backend/data/apex.sqlite")
    args = parser.parse_args()
    print(build_study(args.season, args.round, args.catalog))
