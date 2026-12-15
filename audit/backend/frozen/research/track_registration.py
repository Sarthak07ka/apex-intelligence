"""Register FIA-numbered turn anchors against race telemetry and measure lap samples."""
from __future__ import annotations

import argparse
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import math
import os
import ssl
import tempfile
import urllib.request

import certifi

from research.events import cache_source, seconds, Series
from research.track import RacingLine


@dataclass(frozen=True)
class Circuit:
    circuit: str
    key: int
    season: int
    round: int
    session: int
    length_m: int
    corners: int
    fia: str
    version: str = "FIA event circuit map"


CIRCUITS = {
    "2023-4": Circuit("baku", 144, 2023, 4, 9070, 6003, 20,
        "https://www.fia.com/sites/default/files/decision-document/2023%20Baku%20Event%20-%20Circuit%20Map%20-%20Baku%202023.pdf",
        "FIA Baku event map v1"),
    "2023-3": Circuit("albert_park", 10, 2023, 3, 7787, 5278, 14,
        "https://www.fia.com/sites/default/files/decision-document/2023%20Melbourne%20Event%20-%20Circuit%20Map%20-%20Melbourne%202023.pdf",
        "FIA circuit map document 1, enclosed map v2"),
    "2023-2": Circuit("jeddah", 149, 2023, 2, 7779, 6174, 27,
        "https://www.fia.com/sites/default/files/decision-document/2023%20Saudi%20Arabian%20Grand%20Prix%20-%20Event%20Notes%20-%20Circuit%20Map%20V4.pdf",
        "FIA event circuit map V4"),
    "2024-8": Circuit("monaco", 22, 2024, 8, 9523, 3337, 19,
        "https://www.fia.com/sites/default/files/decision-document/2024%20Monaco%20Event%20-%20Circuit%20Map%20-%20Monaco%202024.pdf"),
    "2023-1": Circuit("bahrain", 63, 2023, 1, 7953, 5412, 15,
        "https://www.fia.com/sites/default/files/2023_bahrain_grand_prix_-_event_notes_-_circuit_map.pdf"),
}
ROOT = Path(__file__).resolve().parent


def register(line, verification_line, markers, number_count):
    """Return anchors only when number, ordering, residual and replication all agree."""
    numbers = [corner.get("number") for corner in markers]
    if len(numbers) != number_count or set(numbers) != set(range(1, number_count + 1)):
        raise ValueError("Reference marker numbers do not match the FIA map")
    results = []
    previous = verification_previous = 0.0
    for marker in sorted(markers, key=lambda row: row["number"]):
        pos = marker["trackPosition"]
        match = line.match(pos["x"], pos["y"], pit=False, max_residual=150)
        check = verification_line.match(pos["x"], pos["y"], pit=False, max_residual=150)
        if match["status"] != "estimated" or check["status"] != "estimated":
            raise ValueError(f"Turn {marker['number']} lacks unambiguous telemetry geometry")
        a, b = match["lap_fraction"], check["lap_fraction"]
        if a <= previous or b <= verification_previous or abs(a - b) > .025:
            raise ValueError(f"Turn {marker['number']} fails ordering or lap-fraction agreement")
        results.append({"number": marker["number"], "anchor": pos, "lap_fraction": a,
                        "reference_residual_source_units": match["residual"],
                        "validation_residual_source_units": check["residual"],
                        "validation_lap_fraction_difference": abs(a - b),
                        "evidence": "provider marker aligned to two same-event racing laps"})
        previous, verification_previous = a, b
    return results


def source_marker(circuit, root, fetch=False):
    url = f"https://api.multiviewer.app/api/v1/circuits/{circuit.key}/{circuit.season}"
    path = root / "cache" / f"{circuit.circuit}-mv-{circuit.season}.json"
    if not path.exists() and fetch:
        with closing(urllib.request.urlopen(url, timeout=30, context=ssl.create_default_context(cafile=certifi.where()))) as response:
            data = response.read(5_000_001)
        if len(data) > 5_000_000:
            raise ValueError("Unexpectedly large marker data")
        raw = json.loads(data)
        if raw.get("circuitKey") != circuit.key:
            raise ValueError("Unexpected marker circuit")
        atomic_json(path, raw)
    payload = path.read_bytes()
    raw = json.loads(payload)
    if raw.get("circuitKey") != circuit.key:
        raise ValueError("Unexpected marker circuit")
    return raw, {"url": url, "sha256": hashlib.sha256(payload).hexdigest(),
                 "source_year": raw.get("year"), "source_meeting_key": raw.get("meetingKey"),
                 "requested_year": circuit.season}


def atomic_json(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as draft:
        temporary = Path(draft.name)
        try:
            json.dump(payload, draft, allow_nan=False, separators=(",", ":"))
            draft.flush()
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def select_laps(circuit):
    """Require a complete trace near both lap boundaries and two distinct drivers."""
    laps, lap_source = cache_source("laps", circuit.session)
    used = set()
    candidates = [lap for lap in laps if isinstance(lap.get("lap_duration"), (float, int))
                  and lap["lap_duration"] > 40 and lap.get("lap_number", 0) > 1
                  and not lap.get("is_pit_out_lap") and seconds(lap.get("date_start")) is not None]
    for lap in sorted(candidates, key=lambda row: row["lap_duration"]):
        driver = lap["driver_number"]
        if driver in used:
            continue
        start = seconds(lap["date_start"])
        end = start + lap["lap_duration"]
        location, location_source = cache_source("location", circuit.session, driver)
        positions = sorted([(stamp, row) for row in location
                            if (stamp := seconds(row.get("date"))) is not None
                            and start <= stamp <= end and all(
                            isinstance(row.get(axis), (int, float)) and math.isfinite(row[axis])
                            for axis in ("x", "y"))
                            and (row["x"], row["y"]) != (0, 0)], key=lambda item: item[0])
        if len(positions) < 100 or positions[0][0]-start > 1 or end-positions[-1][0] > 1:
            continue
        if max(b[0]-a[0] for a,b in zip(positions, positions[1:])) > 1.5:
            continue
        points = [{"X": row["x"], "Y": row["y"], "date": row["date"]} for _,row in positions]
        line = RacingLine(points)
        if line.closure_gap / line.length > .015:
            continue
        car, car_source = cache_source("car_data", circuit.session, driver)
        used.add(driver)
        yield {"driver": driver, "lap": lap["lap_number"], "points": points,
               "positions": positions, "line": line, "car": Series(car),
               "provenance": [lap_source, location_source, car_source]}
        if len(used) == 2:
            return


def lap_metrics(lap, anchors, length_m):
    """Sample speed in declared operational windows with no claim of physical apex."""
    line = lap["line"]
    walked = 0
    samples = []
    for i, ((stamp, row), point) in enumerate(zip(lap["positions"], lap["points"])):
        if i:
            previous = lap["points"][i-1]
            walked += math.hypot(point["X"]-previous["X"], point["Y"]-previous["Y"])
        reading = lap["car"].near(stamp, .45)
        if reading and isinstance(reading.get("speed"), (float, int)):
            samples.append((walked / line.length * length_m, reading["speed"]))
    output = []
    for i, anchor in enumerate(anchors):
        center = anchor["lap_fraction"] * length_m
        prior = anchors[i-1]["lap_fraction"] * length_m if i else 0
        later = anchors[i+1]["lap_fraction"] * length_m if i+1 < len(anchors) else length_m
        before = center - min(25, (center - prior) / 2)
        after = center + min(25, (later - center) / 2)
        window = [(position, speed) for position,speed in samples if before <= position <= after]

        def speed_near(where):
            if not samples:
                return None
            position, speed = min(samples, key=lambda sample: abs(sample[0]-where))
            return speed if abs(position - where) <= 15 else None

        downstream = after + 30
        downstream_speed = speed_near(downstream) if downstream + 10 < (center + later) / 2 else None
        output.append({"number": anchor["number"], "entry_proxy_speed_kmh": speed_near(before),
                       "anchor_speed_kmh": speed_near(center),
                       "window_minimum_speed_kmh": min((v for _,v in window), default=None),
                       "exit_proxy_speed_kmh": speed_near(after),
                       "downstream_30m_speed_kmh": downstream_speed, "window_samples": len(window)})
    return output


def build_layout(circuit, root=ROOT, fetch=False, reference_only=False):
    raw, marker_source = ({}, None) if reference_only else source_marker(circuit, root, fetch)
    laps = list(select_laps(circuit))
    if len(laps) != 2:
        raise ValueError("Two complete archived laps from different drivers are required")
    first, second = laps
    anchors = [] if reference_only else register(first["line"], second["line"], raw["corners"], circuit.corners)
    line = first["line"]
    validation = [] if reference_only else register(second["line"], first["line"], raw["corners"], circuit.corners)
    return {
        "id": f"{circuit.circuit}-{circuit.season}-race-v2", "circuit_id": circuit.circuit,
        "season": circuit.season, "round": circuit.round, "official_length_m": circuit.length_m,
        "official_corner_numbers": list(range(1, circuit.corners + 1)),
        "reference": circuit.fia, "reference_version": circuit.version,
        "registered_corners": anchors, "pit_lane_geometry": None,
        "marker_provenance": marker_source,
        "marker_confidence": ("Coordinates unavailable; FIA numbering only" if reference_only else
                              "FIA numbering and same-event trajectory agreement; non-surveyed anchors"),
        "geometry": {"type": "observed_racing_line", "points": first["points"],
                     "units": "source_coordinate_units", "driver": first["driver"], "lap": first["lap"],
                     "path_length": line.length, "closure_gap": line.closure_gap,
                     "direction": "point_order", "source": first["provenance"][1]["url"]},
        "lap_samples": [{"driver": lap["driver"], "lap": lap["lap"], "provenance": lap["provenance"],
                         "corners": lap_metrics(lap, registered, circuit.length_m)}
                        for lap, registered in ((first, anchors), (second, validation))],
        "metric_limitations": "Two selected fast laps; approximate operational windows, not surveyed entry, apex, exit or straight extents.",
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("race", choices=CIRCUITS)
    p.add_argument("--fetch", action="store_true", help="download public marker metadata if absent")
    p.add_argument("--reference-only", action="store_true", help="Publish sampled trajectory and FIA numbering without coordinate anchors")
    args = p.parse_args()
    payload = build_layout(CIRCUITS[args.race], fetch=args.fetch, reference_only=args.reference_only)
    path = ROOT / "data" / f"{args.race.replace('-', '_')}_layout.json"
    atomic_json(path, payload)
    print(path)


if __name__ == "__main__":
    main()
