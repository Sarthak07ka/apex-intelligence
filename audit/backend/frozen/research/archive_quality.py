"""Read-only reconciliation of OpenF1 partition caches and observed stream coverage."""
import argparse
import hashlib
import json
import os
import tempfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
import sqlite3
from statistics import median
from urllib.error import URLError
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parent
CACHE = ROOT / "cache/openf1"
DATA = ROOT / "data"
BASE_URL = "https://api.openf1.org/v1/"
STREAMS = frozenset(("car_data", "location", "intervals", "position"))


def cache_path(endpoint, query):
    return CACHE / (hashlib.sha256((BASE_URL + endpoint + "?" + query).encode()).hexdigest() + ".json")


def partition_query(session, driver=0):
    fields = {"session_key": session}
    if driver:
        fields["driver_number"] = driver
    return urlencode(fields)


def failure_kind(error):
    """Keep provider status distinct from a claim of historical unavailability."""
    if str(error) == "missing_cache":
        return "missing_cache"
    code = getattr(error, "code", None)
    if code is None and isinstance(error, str) and "HTTP Error " in error:
        code = error.split("HTTP Error ", 1)[-1].split(":", 1)[0]
        code = int(code) if code.isdecimal() else None
    if code in (401, 403):
        return "authentication_or_authorization"
    if code == 429:
        return "rate_limit"
    if code in (404, 410, 501):
        return "endpoint_or_data_unavailable"
    if code in (408, 425) or (code is not None and 500 <= code < 600):
        return "transient_http"
    if code is not None:
        return "other_http"
    if isinstance(error, (URLError, OSError)) or "urlopen error" in str(error):
        return "network_or_io"
    if isinstance(error, (TypeError, ValueError)) or "Unexpected session" in str(error):
        return "invalid_response"
    return "unknown"


def timestamp(value):
    if not isinstance(value, str):
        return None
    try:
        at = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at.astimezone(timezone.utc) if at.tzinfo is not None else None


def summarize_stream(records, endpoint, start=None, end=None):
    """Measure gaps against supplied bounds, not sparse event-only streams."""
    dense = endpoint in {"car_data", "location"}
    parsed = [timestamp(row.get("date")) for row in records]
    dates = sorted(set(at for at in parsed if at is not None))
    inside = [at for at in dates if (start is None or at >= start) and (end is None or at <= end)]
    gaps = [(current - prev).total_seconds() for prev, current in zip(inside, inside[1:])]
    typical = median(gaps) if gaps else None
    threshold = max(2.0, 5 * typical) if typical is not None and dense else None
    valid_bounds = start is not None and end is not None and end > start
    duration = (end - start).total_seconds() if valid_bounds else None
    supported = sum(gap for gap in gaps if gap <= threshold) if threshold is not None else None
    fraction = supported / duration if duration and supported is not None else None
    return {
        "rows": len(records), "valid_timestamps": sum(at is not None for at in parsed),
        "unique_timestamps": len(dates), "in_window_samples": len(inside),
        "first_utc": inside[0].isoformat() if inside else None,
        "last_utc": inside[-1].isoformat() if inside else None,
        "median_gap_seconds": typical, "maximum_gap_seconds": max(gaps, default=None),
        "gap_threshold_seconds": threshold,
        "long_gap_count": sum(gap > threshold for gap in gaps) if threshold is not None else None,
        "covered_seconds": supported, "window_seconds": duration,
        "within_window_contiguous_fraction": fraction,
    }


def inspect_partition(row, start=None, end=None):
    result = dict(row)
    result.pop("provenance", None)
    result["source_state"] = row["status"]
    if row["status"] == "failed":
        result["failure_kind"] = failure_kind(row["error"])
        return result
    path = cache_path(row["endpoint"], partition_query(row["session"], row["driver"]))
    if not path.is_file():
        result["source_state"] = "missing_cache"
        return result
    try:
        data = json.loads(path.read_bytes())
        if (not isinstance(data, list) or len(data) != row["rows"]
                or any(not isinstance(v, dict) or v.get("session_key") != row["session"]
                       or (row["driver"] and v.get("driver_number") != row["driver"]) for v in data)):
            raise ValueError("cache row count or source identity does not match the checkpoint")
    except (OSError, ValueError) as error:
        result.update(source_state="invalid_cache", validation_error=str(error))
        return result
    if row["endpoint"] in STREAMS:
        result["temporal_quality"] = summarize_stream(data, row["endpoint"], start, end)
    return result


def race_quality(season, round_number, start=None, end=None, manifest=DATA / "archive.sqlite"):
    with closing(sqlite3.connect(Path(manifest).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        db.row_factory = sqlite3.Row
        partitions = db.execute(
            "SELECT * FROM partitions WHERE season=? AND round=? ORDER BY endpoint, driver",
            (season, round_number),
        ).fetchall()
    return {
        "season": season, "round": round_number,
        "window_start_utc": start.isoformat() if start else None,
        "window_end_utc": end.isoformat() if end else None,
        "method": "Observed cache rows with source identity checks. Dense stream coverage sums "
                  "adjacent sample intervals no longer than max(2s, 5 × median gap). Missing "
                  "drivers/partitions and scheduled versus actual race bounds require separate checks.",
        "partitions": [inspect_partition(row, start, end) for row in partitions],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("season", type=int)
    parser.add_argument("round", type=int)
    parser.add_argument("--start")
    parser.add_argument("--end")
    parser.add_argument("--publish", action="store_true", help="Write a local API snapshot")
    args = parser.parse_args()
    start, end = timestamp(args.start), timestamp(args.end)
    if (args.start and start is None) or (args.end and end is None) or (start and end and end <= start):
        parser.error("Use timezone-aware ISO-8601 bounds with end after start")
    payload = race_quality(args.season, args.round, start, end)
    if not args.publish:
        print(json.dumps(payload, indent=2))
    else:
        payload["snapshot_at"] = datetime.now(timezone.utc).isoformat()
        path = DATA / f"{args.season}_{args.round}_quality.json"
        with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, prefix=".quality-", delete=False) as draft:
            name = draft.name
            json.dump(payload, draft, allow_nan=False)
        os.replace(name, path)
        print(path)
