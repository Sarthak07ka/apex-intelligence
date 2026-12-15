"""Observed time spent close to the car ahead, with a measured coverage denominator."""
from bisect import bisect_right
from collections import defaultdict
from contextlib import closing
import argparse
import json
import math
import os
from pathlib import Path
import tempfile

from research.session_index import ROOT, index_path, open_read, iso_utc

THRESHOLDS = (0.5, 1.0, 1.5)
MAX_GAP_US = 5_000_000


def numeric_gap(row):
    gap = row.get("interval")
    leader = row.get("gap_to_leader")
    if (isinstance(gap, (int, float)) and not isinstance(gap, bool)
            and 0 < gap < math.inf and isinstance(leader, (int, float))
            and not isinstance(leader, bool) and 0 < leader < math.inf):
        return gap
    return None


def race_mask(control):
    """Use session bounds and conservatively exclude race-control caution laps."""
    start = end = None
    cautions = set()
    for stamp, row in control:
        message = (row.get("message") or "").upper()
        if message == "SESSION STARTED" and start is None:
            start = stamp
        if row.get("flag") == "CHEQUERED" and end is None:
            end = stamp
        number = row.get("lap_number")
        if not isinstance(number, int):
            continue
        if (row.get("flag") in {"RED", "YELLOW", "DOUBLE YELLOW"}
                or "SAFETY CAR" in message or "VSC" in message):
            # Lap numbers are leader-relative. Exclude the adjacent driver laps too.
            cautions.update((number - 1, number, number + 1))
    return start, end, cautions


def lap_at(starts, laps, stamp):
    idx = bisect_right(starts, stamp) - 1
    if idx < 0 or stamp >= laps[idx][1]:
        return None
    return laps[idx][2:]


def measure_driver(intervals, laps, excluded_laps, start, end):
    starts = [row[0] for row in laps]
    close = dict.fromkeys(THRESHOLDS, 0)
    accepted = 0
    rejected = defaultdict(int)
    for (a, first), (b, last) in zip(intervals, intervals[1:]):
        if a < start or b > end or b <= a:
            continue
        duration = b - a
        left = lap_at(starts, laps, a)
        right = lap_at(starts, laps, b)
        x, y = numeric_gap(first), numeric_gap(last)
        if duration > MAX_GAP_US:
            rejected["sampling_gap"] += duration
        elif x is None or y is None:
            rejected["missing_or_lapped_interval"] += duration
        elif not left or left != right or left[0] <= 1 or left[0] in excluded_laps or left[1]:
            rejected["unresolved_or_excluded_lap"] += duration
        else:
            accepted += duration
            for threshold in THRESHOLDS:
                if max(x, y) <= threshold:
                    close[threshold] += duration
    return {
        "eligible_s": round(accepted / 1e6, 3),
        "close_s": {str(k): round(v / 1e6, 3) if accepted else None for k,v in close.items()},
        "close_share": {str(k): round(v / accepted, 5) if accepted else None for k,v in close.items()},
        "excluded_s_between_observations": {k: round(v / 1e6, 3) for k,v in rejected.items()},
    }


def study(season, round_number, catalog):
    with closing(open_read(catalog)) as db:
        results = db.execute("SELECT body FROM races WHERE season=? AND round=?",
                             (season, round_number)).fetchone()
        pit = db.execute("SELECT body FROM details WHERE season=? AND round=? AND kind='pitStops'",
                         (season, round_number)).fetchone()
    if results is None or pit is None or not json.loads(pit[0]):
        raise ValueError("Race classification and nonempty Jolpica pit evidence required")
    drivers = {r["Driver"]["driverId"]: int(r["number"]) for r in json.loads(results[0])["Results"]}
    pit_laps = defaultdict(set)
    for row in json.loads(pit[0]):
        car = drivers.get(row["driverId"])
        if car is not None:
            n = int(row["lap"])
            pit_laps[car].update((n - 1, n, n + 1))

    with closing(open_read(index_path(season, round_number))) as db:
        identity = dict(db.execute("SELECT * FROM identity").fetchone())
        control = [(r[0], json.loads(r[1])) for r in db.execute(
            "SELECT time_us,payload FROM samples WHERE endpoint='race_control' AND time_us IS NOT NULL ORDER BY time_us")]
        start, end, cautions = race_mask(control)
        if start is None or end is None or end <= start:
            raise ValueError("Race control lacks ordered start and chequered flag bounds")
        per_driver = []
        for car in sorted(set(drivers.values())):
            laps = []
            for stamp, payload in db.execute(
                "SELECT time_us,payload FROM samples WHERE endpoint='laps' AND driver=? AND time_us IS NOT NULL ORDER BY time_us",
                (car,)):
                row = json.loads(payload)
                duration, number = row.get("lap_duration"), row.get("lap_number")
                if isinstance(duration, (int,float)) and math.isfinite(duration) and duration > 0 and isinstance(number, int):
                    laps.append((stamp, stamp + round(duration * 1e6), number, row.get("is_pit_out_lap") is True))
            intervals = [(r[0], json.loads(r[1])) for r in db.execute(
                "SELECT time_us,payload FROM samples WHERE endpoint='intervals' AND driver=? AND time_us IS NOT NULL ORDER BY time_us,rowid",
                (car,))]
            per_driver.append({"driver": car, "interval_rows": len(intervals), **measure_driver(
                intervals, laps, cautions | pit_laps[car], start, end)})
    support = sum(d["eligible_s"] for d in per_driver)
    return {
        "identity": identity, "evidence": "derived_observed_exposure",
        "start": iso_utc(start), "end": iso_utc(end),
        "method": "Both adjacent interval readings below threshold, same known lap, gap at most five seconds",
        "source_urls": ["https://openf1.org/docs/#intervals",
                        f"https://api.jolpi.ca/ergast/f1/{season}/{round_number}/pitstops.json"],
        "scope": "Excludes opening, pit-adjacent and caution-adjacent laps; numeric positive gap-to-leader required",
        "eligible_driver_seconds": round(support, 3),
        "drivers_with_eligible_exposure": sum(d["eligible_s"] > 0 for d in per_driver),
        "close_share": {str(k): round(sum(d["close_s"][str(k)] or 0 for d in per_driver)/support,5)
                        if support else None for k in THRESHOLDS},
        "limitations": [
            "This is a descriptive supported-time share. No interpolation is claimed.",
            "Driver-seconds are dependent, and do not identify the leading driver or prove competitive intent.",
            "Unknown and lapped intervals are excluded, which can select for cars nearer the lead.",
            "No pass conversion rate or causal tyre or corner effect is identified.",
        ],
        "drivers": per_driver,
    }


def main_report(season, round_number, catalog):
    report = study(season, round_number, catalog)
    path = ROOT / "data" / f"{season}_{round_number}_encounters.json"
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".encounters-", delete=False) as draft:
        name = draft.name
        json.dump(report, draft, allow_nan=False, indent=2)
    os.replace(name, path)
    return path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("season", type=int)
    p.add_argument("round", type=int)
    p.add_argument("--catalog", type=Path, default=ROOT.parent / "backend/data/apex.sqlite")
    a = p.parse_args()
    print(main_report(a.season, a.round, a.catalog))


if __name__ == "__main__":
    main()
