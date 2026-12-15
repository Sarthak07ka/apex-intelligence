"""Reproducible within-race teammate lap pace and tyre-age comparisons."""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
from itertools import combinations
from bisect import bisect_left
import json
import math
import os
import random
from statistics import median
import tempfile

from research.session_index import ROOT, index_path, open_read, utc_us

DRY = {"SOFT", "MEDIUM", "HARD"}
MAX_START_SEPARATION_US = 30_000_000
MIN_AGE_GAP = 4
BLOCK_SIZE = 5
MIN_BLOCKS = 4


def finite_positive(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def excluded_laps(control):
    """Screen conservative race-lap windows around caution and neutralisation."""
    flagged = set()
    starts = None
    for row in control:
        lap = row.get("lap_number")
        if not isinstance(lap, int) or lap < 1:
            continue
        flag = row.get("flag")
        message = (row.get("message") or "").upper()
        caution = flag in {"YELLOW", "DOUBLE YELLOW", "RED", "SC", "VSC"}
        deployed = "SAFETY CAR DEPLOYED" in message
        released = ("SAFETY CAR ENDING" in message or "SAFETY CAR IN THIS LAP" in message
                    or "GREEN FLAG" in message)
        if deployed and starts is None:
            starts = lap
        if caution or deployed or (starts is not None and released):
            flagged.update(range(max(1, lap - 1), lap + 2))
        if starts is not None and released:
            flagged.update(range(starts, lap + 1))
            starts = None
    return flagged, starts


def caution_times(control):
    """Wall-clock screening catches lapped drivers whose lap ordinal differs."""
    events = []
    neutralisations = []
    starts = None
    timed = []
    for row in control:
        try:
            timed.append((utc_us(row["date"]), row))
        except (KeyError, TypeError, ValueError):
            continue
    for at, row in sorted(timed, key=lambda pair: pair[0]):
        flag = row.get("flag")
        message = (row.get("message") or "").upper()
        deployed = "SAFETY CAR DEPLOYED" in message or flag == "RED"
        released = ("SAFETY CAR ENDING" in message or "SAFETY CAR IN THIS LAP" in message
                    or message in {"SESSION STARTED", "STANDING START", "RACE RESUMED"}
                    or flag == "GREEN" and row.get("scope") == "Track"
                    and "PIT" not in message)
        if flag in {"YELLOW", "DOUBLE YELLOW", "RED", "SC", "VSC"} or deployed:
            events.append(at)
        if deployed and starts is None:
            starts = at
        if released and starts is not None:
            neutralisations.append((starts, at + 60_000_000))
            starts = None
    if starts is not None:
        neutralisations.append((starts, math.inf))
    return events, neutralisations


def clean_laps(laps, stints, control, pits):
    """Select a uniquely identified timed interior lap on a known dry compound."""
    stints_by_driver = defaultdict(list)
    for stint in stints:
        stints_by_driver[stint.get("driver_number")].append(stint)
    pit_adjacent = {(pit.get("driver_number"), lap + offset) for pit in pits
                    if isinstance(lap := pit.get("lap_number"), int) for offset in (-1, 0, 1)}
    flags, unresolved_caution = excluded_laps(control)
    events, neutralisations = caution_times(control)
    counts = Counter((row.get("driver_number"), row.get("lap_number")) for row in laps)
    kept, rejected = {}, Counter()
    for row in laps:
        driver, lap = row.get("driver_number"), row.get("lap_number")
        if not isinstance(driver, int) or not isinstance(lap, int):
            rejected["missing_identity"] += 1
        elif counts[driver, lap] != 1:
            rejected["duplicate_identity"] += 1
        elif lap < 4 or lap in flags or (unresolved_caution is not None and lap >= unresolved_caution):
            rejected["opening_or_caution"] += 1
        elif row.get("is_pit_out_lap") is not False or (driver, lap) in pit_adjacent:
            rejected["pit_or_unknown_pit_out"] += 1
        elif not finite_positive(row.get("lap_duration")):
            rejected["missing_lap_duration"] += 1
        else:
            try:
                start = utc_us(row["date_start"])
            except (TypeError, ValueError, KeyError):
                rejected["missing_lap_start"] += 1
                continue
            finish = start + int(row["lap_duration"] * 1_000_000)
            event = bisect_left(events, start)
            if ((event < len(events) and events[event] <= finish)
                    or any(start < end and finish >= begin for begin, end in neutralisations)):
                rejected["wall_clock_caution"] += 1
                continue
            matching = [s for s in stints_by_driver[driver]
                        if isinstance(s.get("lap_start"), int) and isinstance(s.get("lap_end"), int)
                        and s["lap_start"] <= lap <= s["lap_end"]]
            if len(matching) != 1:
                rejected["missing_or_ambiguous_stint"] += 1
                continue
            stint = matching[0]
            age = stint.get("tyre_age_at_start")
            if (stint.get("compound") not in DRY or not isinstance(age, int) or age < 0
                    or not isinstance(stint.get("stint_number"), int)):
                rejected["missing_or_non_dry_tyre_context"] += 1
                continue
            if not stint["lap_start"] < lap < stint["lap_end"]:
                rejected["stint_boundary"] += 1
                continue
            kept[driver, lap] = {
                "start": start, "seconds": row["lap_duration"], "compound": stint["compound"],
                "stint": stint["stint_number"], "age": age + lap - stint["lap_start"]}
    return kept, rejected


def teammate_rows(laps, drivers):
    """Match same race lap and compound for rostered teammates with nearby lap starts."""
    teams = defaultdict(set)
    for driver in drivers:
        team, number = driver.get("team_name"), driver.get("driver_number")
        if team and isinstance(number, int):
            teams[team].add(number)
    by_pair = defaultdict(list)
    for team, members in sorted(teams.items()):
        for a, b in combinations(sorted(members), 2):
            for lap in sorted({number for driver, number in laps if driver == a}):
                one, two = laps[a, lap], laps.get((b, lap))
                if (not two or one["compound"] != two["compound"]
                        or abs(one["start"] - two["start"]) > MAX_START_SEPARATION_US):
                    continue
                by_pair[team, a, b].append((lap, one["stint"], two["stint"],
                                            one["seconds"] - two["seconds"], one["age"] - two["age"]))
    return by_pair


def pace_blocks(rows):
    """Resample contiguous lap blocks without crossing a stint boundary or a gap."""
    blocks = []
    chunk = []
    for row in rows:
        if chunk and (row[0] != chunk[-1][0] + 1 or row[1:3] != chunk[-1][1:3]):
            blocks.append(chunk)
            chunk = []
        chunk.append(row)
        if len(chunk) == BLOCK_SIZE:
            blocks.append(chunk)
            chunk = []
    if chunk:
        blocks.append(chunk)
    return blocks


def block_interval(rows, draws=1000, seed=426):
    blocks = pace_blocks(rows)
    full = sum(len(block) == BLOCK_SIZE for block in blocks)
    if full < MIN_BLOCKS:
        return None
    rng = random.Random(seed)
    estimates = sorted(median(row[3] for block in rng.choices(blocks, k=len(blocks)) for row in block)
                       for _ in range(draws))
    return [round(estimates[int((draws - 1) * q)], 4) for q in (.025, .975)]


def analyse(laps, stints, drivers, control, pits, context=None):
    kept, rejected = clean_laps(laps, stints, control, pits)
    output = {"evidence": "single_race_descriptive_comparison", "context": context or {},
              "inputs": dict(laps=len(laps), stints=len(stints), roster=len(drivers),
                             race_control=len(control), pit_messages=len(pits)),
              "eligible_laps": len(kept), "lap_exclusions": dict(rejected), "comparisons": [],
              "tyre_age_pairs": [], "limitations": [
                  "Same-race matching reduces common track evolution and controls dry compound.",
                  "Driver fuel, traffic, instructions, tyre set history and car setup remain unmeasured.",
                  "Tyre age is estimated from source stint start age and driver lap number.",
                  "A missing incident or pit message is not evidence that neither occurred.",
                  "Block intervals describe sensitivity within the selected race, not population uncertainty."]}
    if not all((laps, stints, drivers, control)):
        output["availability"] = "required_channel_missing"
        output["eligible_laps"] = None
        output["lap_exclusions"] = None
        return output
    if not pits:
        output["limitations"].append("Pit messages are unavailable; the screen uses source pit-out flags and stint boundaries.")
    for (team, a, b), rows in teammate_rows(kept, drivers).items():
        close = [row for row in rows if abs(row[4]) <= 1]
        older = [row[3] if row[4] < 0 else -row[3] for row in rows if abs(row[4]) >= MIN_AGE_GAP]
        if close:
            output["comparisons"].append({
                "team": team, "driver_a": a, "driver_b": b, "matched_laps": len(close),
                "lap_clusters": len(pace_blocks(close)), "median_a_minus_b_s": round(median(row[3] for row in close), 4),
                "block_interval_a_minus_b_s": block_interval(close)})
        if older:
            output["tyre_age_pairs"].append({
                "team": team, "drivers": [a, b], "matched_laps": len(older),
                "median_younger_minus_older_s": round(median(older), 4)})
    output["availability"] = "matched" if output["comparisons"] or output["tyre_age_pairs"] else "no_eligible_matches"
    return output


def build(season, round_number):
    with closing(open_read(index_path(season, round_number))) as db:
        identity = dict(db.execute("SELECT * FROM identity").fetchone())
        rows = [[json.loads(row[0]) for row in db.execute(
            "SELECT payload FROM samples WHERE endpoint=? ORDER BY time_us,rowid", (endpoint,))]
                for endpoint in ("laps", "stints", "drivers", "race_control", "pit")]
    payload = analyse(*rows, context=identity)
    target = ROOT / "data" / f"{season}_{round_number}_pace.json"
    with tempfile.NamedTemporaryFile("w", dir=target.parent, prefix=".pace-", delete=False) as f:
        temporary = f.name
        json.dump(payload, f, indent=2, allow_nan=False)
    os.replace(temporary, target)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("season", type=int)
    parser.add_argument("round", type=int)
    args = parser.parse_args()
    print(build(args.season, args.round))
