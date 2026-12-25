"""Read-only, observed-telemetry counterfactual for the 2022 British Grand Prix.

The deliverable is deliberately narrow: transplant one observed, boundary-speed-matched
corner window (or distance third) from another clean lap of the same driver into a
baseline lap.  The whole-lap delta is arithmetic (baseline lap time - baseline window
time + donor window time), not a simulation of a car, driver, tyre or setup change.

No file in data/ is written by this module.  Telemetry is resolved only through
settings.parquet_dir so tests and deployments keep the same data-directory contract.
"""

from __future__ import annotations

import hashlib
import math
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

import numpy as np
import pandas as pd
from fastapi import APIRouter, HTTPException, Query

from apex.config import settings
from apex.db.duck_store import validate_session_code

router = APIRouter(prefix="/api/v1/telemetry/counterfactual", tags=["telemetry-counterfactual"])

SEASON = 2022
ROUND_NUMBER = 10
SESSION_CODE = "R"
EVENT_NAME = "2022 British Grand Prix"
CIRCUIT_NAME = "Silverstone Circuit"
SESSION_NAME = "Race"

# Fixed, pre-declared eligibility and matching assumptions.  They are declared as
# constants and echoed in the API response so the UI cannot silently drift.
REFERENCE_MIN_DURATION_S = 60.0
REFERENCE_MAX_DURATION_S = 300.0
REFERENCE_MIN_SPAN_M = 2500.0  # Accommodates Monaco (~3.27 km) as well as longer circuits
REFERENCE_MAX_TIME_GAP_S = 5.0
ELIGIBLE_MIN_DURATION_S = 88.0
ELIGIBLE_MAX_DURATION_S = 100.0
ELIGIBLE_MIN_SPAN_FRACTION = 0.95
ELIGIBLE_MAX_SPAN_FRACTION = 1.05
ELIGIBLE_MAX_TIME_GAP_S = 2.0
DEFAULT_MATCH_TOLERANCE_KMH = 5.0
DEFAULT_MIN_DONORS = 3
CUT_POINT_JITTER_M = 10.0  # ~1.2 mean sample spacings at ~700 samples / ~5.79 km
MIN_WINDOW_M = 2.0 * CUT_POINT_JITTER_M

# Default practical counterfactual: a bounded 300 m window around Turn 3, using the
# Silverstone 2022.v1 circuit registry metadata (corner at 864.4 m, lap 5805.6 m).
# Supplying start_fraction/end_fraction (for any selected corner) overrides this.
DEFAULT_CORNER_NUMBER = 3
DEFAULT_CORNER_APEX_M = 864.4
DEFAULT_CORNER_LAP_LENGTH_M = 5805.6
DEFAULT_WINDOW_HALF_M = 150.0
DEFAULT_START_FRACTION = (DEFAULT_CORNER_APEX_M - DEFAULT_WINDOW_HALF_M) / DEFAULT_CORNER_LAP_LENGTH_M
DEFAULT_END_FRACTION = (DEFAULT_CORNER_APEX_M + DEFAULT_WINDOW_HALF_M) / DEFAULT_CORNER_LAP_LENGTH_M

SECTOR_LABELS = {
    1: "Opening third (0-33.3% of lap distance)",
    2: "Middle third (33.3-66.7% of lap distance)",
    3: "Final third (66.7-100% of lap distance)",
}
SECTOR_BOUNDARIES = {
    1: (0.0, 1.0 / 3.0),
    2: (1.0 / 3.0, 2.0 / 3.0),
    3: (2.0 / 3.0, 1.0),
}

FIXED_ASSUMPTIONS: List[str] = [
    "Each lap is timestamped from its first to last telemetry sample; the recorded telemetry duration is used as the lap time, not an official timing-loop result.",
    "A corner window is a caller-supplied pair of normalized distance bounds [start_fraction, end_fraction] on each lap's own recorded distance span. It is a bounded distance window around the selected corner, not an official corner or sector definition, and donor and baseline spans can differ by a few metres.",
    "A clean lap is a full-distance, time-coherent lap with recorded duration 88-100 s, a distance span within +/-5% of the race reference length, and no sample-to-sample time gap of 2 s or more. This is a telemetry-only eligibility filter, not an independent verification of race-control status, weather, tyre or fuel state; such channels are absent from this extract.",
    "The alternate is one complete observed traversal of the same normalized window from another clean lap of the same driver. Entry and exit speeds at both window boundaries must be within the stated tolerance (default +/-5 km/h).",
    "The selected alternate is the fastest boundary-matched observed window in the eligible donor pool. The remainder of the baseline lap is held exactly as observed; no acceleration blending, transient penalty or downstream re-optimisation is added.",
    "The whole-lap delta is counterfactual arithmetic under unchanged car, driver, fuel, tyre, weather, traffic and track evolution. It is a descriptive sensitivity, not a causal forecast or a claim that the donor traversal is repeatable.",
]

TELEMETRY_COLUMNS = [
    "driver_code",
    "lap_number",
    "session_time_s",
    "distance_m",
    "speed_kmh",
    "provenance_source",
]


def _rounded(value: Optional[float], digits: int = 3) -> Optional[float]:
    if value is None or not math.isfinite(float(value)):
        return None
    return round(float(value), digits)


def _query_duckdb_readonly(sql: str, params: Sequence[Any]) -> List[tuple[Any, ...]]:
    """Query DuckDB without creating files or conflicting with DuckStore's open connection config."""
    db_path = settings.duckdb_path
    if not db_path.is_file():
        return []
    try:
        from apex.api.deps import get_duck

        store = get_duck()
        if db_path.resolve() == store.db_path.resolve():
            with store._lock, store._connect() as con:
                return con.execute(sql, list(params)).fetchall()
    except Exception:
        pass
    import duckdb

    con = duckdb.connect(str(db_path), read_only=True)
    try:
        return con.execute(sql, list(params)).fetchall()
    finally:
        con.close()


def _load_lap_metadata(season: int, round_number: int, session_code: str) -> Dict[tuple[str, int], Dict[str, Any]]:
    """Read-only DuckDB lookup for track status, pit flags, compound, tyre_life, and interval_s.

    Never creates a DuckDB file if one does not already exist under settings.apex_data_dir.
    """
    if not settings.duckdb_path.is_file():
        return {}
    try:
        rows = _query_duckdb_readonly(
            """
            SELECT driver_code, lap_number, track_status, is_pit_in_lap, is_pit_out_lap,
                   compound, tyre_life, stint, interval_s
            FROM laps
            WHERE season=? AND round_number=? AND session_code=?
            """,
            [int(season), int(round_number), str(session_code)],
        )
    except Exception:
        return {}

    meta: Dict[tuple[str, int], Dict[str, Any]] = {}
    for drv, ln, ts, pit_in, pit_out, comp, tlife, stint, intv in rows:
        ts_str = str(ts).strip() if ts is not None else ""
        if ts_str.endswith(".0") and ts_str[:-2].isdigit():
            ts_str = ts_str[:-2]
        meta[(str(drv).upper(), int(ln))] = {
            "track_status": ts_str,
            "is_pit_in_lap": bool(pit_in) if pit_in is not None else False,
            "is_pit_out_lap": bool(pit_out) if pit_out is not None else False,
            "compound": str(comp).upper() if comp is not None else None,
            "tyre_life": int(tlife) if tlife is not None and math.isfinite(float(tlife)) else None,
            "stint": int(stint) if stint is not None and math.isfinite(float(stint)) else None,
            "interval_s": float(intv) if intv is not None and math.isfinite(float(intv)) else None,
        }
    return meta


def _resolve_telemetry_path(season: int, round_number: int, session_code: str) -> Optional[Path]:
    """Resolve only through settings.parquet_dir; never creates files or directories."""
    code = validate_session_code(session_code)
    telemetry_root = (settings.parquet_dir / "telemetry").resolve()
    candidates = [
        telemetry_root / f"season={int(season)}" / f"round={int(round_number):02d}" / f"{code}.parquet",
        telemetry_root / f"season={int(season)}" / f"round={int(round_number)}" / f"{code}.parquet",
    ]
    for cand in candidates:
        path = cand.resolve()
        if not path.is_relative_to(telemetry_root):
            raise ValueError(f"Telemetry path escapes telemetry root for session_code={session_code!r}")
        if path.is_file():
            return path
    return None


def _lookup_race_info(season: int, round_number: int) -> Dict[str, str]:
    if int(season) == SEASON and int(round_number) == ROUND_NUMBER:
        return {"event_name": EVENT_NAME, "circuit_name": CIRCUIT_NAME, "circuit_id": "silverstone"}
    if settings.duckdb_path.is_file():
        try:
            rows = _query_duckdb_readonly(
                "SELECT race_name, circuit_id, circuit_name FROM races WHERE season=? AND round_number=? LIMIT 1",
                [int(season), int(round_number)],
            )
            if rows:
                row = rows[0]
                return {
                    "event_name": f"{int(season)} {row[0]}",
                    "circuit_id": str(row[1]),
                    "circuit_name": str(row[2]),
                }
        except Exception:
            pass
    return {"event_name": f"{int(season)} Round {int(round_number)}", "circuit_id": "unknown", "circuit_name": f"Round {int(round_number)}"}


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(settings.parquet_dir.resolve().parent))
    except (ValueError, OSError):
        return path.name


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _provenance_counts(series: pd.Series) -> Dict[str, int]:
    counts = series.fillna("missing").astype(str).value_counts()
    return {str(k): int(v) for k, v in counts.items()}


@lru_cache(maxsize=4)
def _load_telemetry_cached(path_str: str, mtime_ns: int, size_bytes: int) -> Dict[str, Any]:
    """Parse one parquet extract into per-lap arrays.

    mtime_ns and size_bytes are cache-key guards so a replaced fixture is not stale.
    """
    del mtime_ns, size_bytes  # used only as cache-key inputs
    path = Path(path_str)
    frame = pd.read_parquet(path, columns=TELEMETRY_COLUMNS)

    laps: List[Dict[str, Any]] = []
    invalid_laps: List[Dict[str, Any]] = []
    for (driver_raw, lap_raw), group in frame.groupby(["driver_code", "lap_number"], sort=True):
        driver = str(driver_raw).upper()
        lap_number = int(lap_raw)
        n = int(len(group))
        if n < 2:
            invalid_laps.append({"driver_code": driver, "lap_number": lap_number, "reason": "fewer_than_two_samples"})
            continue

        # Stable time sort preserves source order for equal timestamps.
        g = group.sort_values("session_time_s", kind="mergesort")
        t = g["session_time_s"].to_numpy(dtype=float)
        d = g["distance_m"].to_numpy(dtype=float)
        v = g["speed_kmh"].to_numpy(dtype=float)
        if not (np.all(np.isfinite(t)) and np.all(np.isfinite(d)) and np.all(np.isfinite(v))):
            invalid_laps.append({"driver_code": driver, "lap_number": lap_number, "reason": "non_finite_channel"})
            continue
        dt = np.diff(t)
        dd = np.diff(d)
        if not np.all(dt > 0.0):
            invalid_laps.append({"driver_code": driver, "lap_number": lap_number, "reason": "non_increasing_time"})
            continue
        if not np.all(dd >= -1e-6):
            invalid_laps.append({"driver_code": driver, "lap_number": lap_number, "reason": "non_monotonic_distance"})
            continue

        span = float(d[-1] - d[0])
        duration = float(t[-1] - t[0])
        if span <= 0.0 or duration <= 0.0:
            invalid_laps.append({"driver_code": driver, "lap_number": lap_number, "reason": "non_positive_span_or_duration"})
            continue

        laps.append(
            {
                "driver_code": driver,
                "lap_number": lap_number,
                "n_samples": n,
                "t": t,
                "d": d,
                "v": v,
                "duration_s": duration,
                "span_m": span,
                "max_time_gap_s": float(np.max(dt)),
                "d0": float(d[0]),
                "d1": float(d[-1]),
                "provenance": _provenance_counts(g["provenance_source"]),
            }
        )

    # Reference lap length: median span among plausible full laps, deliberately broad
    # so it is not tuned to the final clean-lap duration window.
    reference_source = [
        lap
        for lap in laps
        if lap["max_time_gap_s"] < REFERENCE_MAX_TIME_GAP_S
        and REFERENCE_MIN_DURATION_S <= lap["duration_s"] <= REFERENCE_MAX_DURATION_S
        and lap["span_m"] >= REFERENCE_MIN_SPAN_M
    ]
    reference_length_m: Optional[float] = None
    if reference_source:
        reference_length_m = float(np.median([lap["span_m"] for lap in reference_source]))

    eligible_laps: List[Dict[str, Any]] = []
    min_dur_s = ELIGIBLE_MIN_DURATION_S
    max_dur_s = ELIGIBLE_MAX_DURATION_S
    is_silverstone_2022 = (f"season={SEASON}" in path_str and f"round={ROUND_NUMBER}" in path_str)
    if reference_length_m is not None:
        if not is_silverstone_2022 and reference_source:
            med_dur = float(np.median([lap["duration_s"] for lap in reference_source]))
            min_dur_s = max(50.0, med_dur * 0.90)
            max_dur_s = min(160.0, med_dur * 1.15)
        low = ELIGIBLE_MIN_SPAN_FRACTION * reference_length_m
        high = ELIGIBLE_MAX_SPAN_FRACTION * reference_length_m
        for lap in laps:
            if (
                low <= lap["span_m"] <= high
                and min_dur_s <= lap["duration_s"] <= max_dur_s
                and lap["max_time_gap_s"] < ELIGIBLE_MAX_TIME_GAP_S
            ):
                eligible_laps.append(lap)

    return {
        "laps": laps,
        "invalid_laps": invalid_laps,
        "eligible_laps": eligible_laps,
        "eligible_duration_window_s": [round(min_dur_s, 1), round(max_dur_s, 1)],
        "reference_length_m": reference_length_m,
        "reference_source_count": len(reference_source),
        "total_rows": int(len(frame)),
        "extract_sha256": _sha256(path),
    }


def _load_telemetry(path: Path) -> Dict[str, Any]:
    stat = path.stat()
    return _load_telemetry_cached(str(path), stat.st_mtime_ns, stat.st_size)


def _interp_time(lap: Dict[str, Any], distance_m: float) -> float:
    return float(np.interp(distance_m, lap["d"], lap["t"]))


def _interp_speed(lap: Dict[str, Any], distance_m: float) -> float:
    return float(np.interp(distance_m, lap["d"], lap["v"]))


def _window_metrics(
    lap: Dict[str, Any],
    start_fraction: float,
    end_fraction: float,
    start_shift_m: float = 0.0,
    end_shift_m: float = 0.0,
) -> Dict[str, Any]:
    """Interpolated traversal and boundary speeds for a normalized distance window.

    Jitter shifts are interior only: a boundary at 0 or 1 is the lap edge and stays
    fixed so the baseline lap's start/end are never moved.
    """
    start_m = lap["d0"] + start_fraction * lap["span_m"] + (start_shift_m if 0.0 < start_fraction < 1.0 else 0.0)
    end_m = lap["d0"] + end_fraction * lap["span_m"] + (end_shift_m if 0.0 < end_fraction < 1.0 else 0.0)
    start_m = min(max(start_m, lap["d0"]), lap["d1"])
    end_m = min(max(end_m, lap["d0"]), lap["d1"])
    t_start = _interp_time(lap, start_m)
    t_end = _interp_time(lap, end_m)
    return {
        "start_m": start_m,
        "end_m": end_m,
        "distance_m": end_m - start_m,
        "time_s": t_end - t_start,
        "entry_speed_kmh": _interp_speed(lap, start_m),
        "exit_speed_kmh": _interp_speed(lap, end_m),
    }


def _abstain(reason_code: str, message: str, **extra: Any) -> Dict[str, Any]:
    out: Dict[str, Any] = {
        "supported": False,
        "abstained": True,
        "status": "abstained",
        "abstention": {"code": reason_code, "message": message},
        "fixed_assumptions": FIXED_ASSUMPTIONS,
    }
    out.update(extra)
    return out


def _dataset_block(
    *,
    path: Optional[Path],
    season: int,
    round_number: int,
    session_code: str,
    telemetry: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    race_info = _lookup_race_info(season, round_number)
    block: Dict[str, Any] = {
        "season": season,
        "round_number": round_number,
        "event": race_info["event_name"],
        "circuit": race_info["circuit_name"],
        "circuit_id": race_info["circuit_id"],
        "session_code": session_code,
        "session_name": SESSION_NAME if session_code == SESSION_CODE else session_code,
        "source_path": _display_path(path) if path is not None else None,
        "read_only": True,
    }
    if telemetry is not None:
        eligible = telemetry["eligible_laps"]
        block.update(
            {
                "sha256": telemetry["extract_sha256"],
                "total_rows": telemetry["total_rows"],
                "laps_parsed": len(telemetry["laps"]),
                "invalid_lap_count": len(telemetry["invalid_laps"]),
                "eligible_lap_count": len(eligible),
                "eligible_driver_count": len({lap["driver_code"] for lap in eligible}),
                "reference_lap_length_m": _rounded(telemetry["reference_length_m"], 2),
                "reference_lap_count": telemetry["reference_source_count"],
            }
        )
    return block


def _summarize_driver_laps(eligible: Sequence[Dict[str, Any]], driver: str) -> List[Dict[str, Any]]:
    rows = []
    for lap in eligible:
        if lap["driver_code"] == driver:
            rows.append(
                {
                    "driver_code": lap["driver_code"],
                    "lap_number": lap["lap_number"],
                    "telemetry_lap_time_s": _rounded(lap["duration_s"], 3),
                    "distance_span_m": _rounded(lap["span_m"], 2),
                    "provenance": lap["provenance"],
                }
            )
    rows.sort(key=lambda r: (r["telemetry_lap_time_s"], r["lap_number"]))
    return rows


def _resolve_window(
    *,
    sector: Optional[int],
    start_fraction: Optional[float],
    end_fraction: Optional[float],
    corner_number: Optional[int],
    window_label: Optional[str],
) -> Dict[str, Any]:
    """Normalize sector presets, caller-supplied corner windows, and the default."""
    if (start_fraction is None) != (end_fraction is None):
        raise ValueError("start_fraction and end_fraction must be supplied together")
    if start_fraction is not None and end_fraction is not None:
        start = float(start_fraction)
        end = float(end_fraction)
        if not (math.isfinite(start) and math.isfinite(end)):
            raise ValueError("window bounds must be finite")
        if not (0.0 <= start < end <= 1.0):
            raise ValueError("window bounds must satisfy 0 <= start_fraction < end_fraction <= 1")
        kind = "corner_window"
        label = window_label or (
            f"Corner {corner_number} window" if corner_number is not None else "Custom normalized distance window"
        )
        source = "caller_supplied_normalized_bounds"
        half_m = None
    elif sector is not None:
        if sector not in SECTOR_BOUNDARIES:
            raise ValueError("sector must be 1, 2 or 3")
        start, end = SECTOR_BOUNDARIES[sector]
        kind = "distance_third"
        label = SECTOR_LABELS[sector]
        source = "distance_third_preset"
        corner_number = None
        half_m = None
    else:
        start = DEFAULT_START_FRACTION
        end = DEFAULT_END_FRACTION
        kind = "corner_window"
        corner_number = DEFAULT_CORNER_NUMBER
        label = (
            f"Turn {DEFAULT_CORNER_NUMBER} window (+/-{DEFAULT_WINDOW_HALF_M:.0f} m around "
            f"{DEFAULT_CORNER_APEX_M:.1f} m on the 2022.v1 registry lap)"
        )
        source = "default_silverstone_2022_v1_corner_registry"
        half_m = DEFAULT_WINDOW_HALF_M
    return {
        "kind": kind,
        "label": label,
        "start_fraction": start,
        "end_fraction": end,
        "corner_number": corner_number,
        "half_window_m": half_m,
        "source": source,
        "sector_index": sector if kind == "distance_third" else None,
    }


def _window_id_suffix(window: Dict[str, Any]) -> str:
    if window["kind"] == "distance_third":
        return f"s{window['sector_index']}"
    if window.get("corner_number") is not None:
        return f"c{int(window['corner_number'])}"
    return f"w{window['start_fraction']:.3f}-{window['end_fraction']:.3f}"


def _window_public_block(lap: Dict[str, Any], window: Dict[str, Any], metrics: Dict[str, Any]) -> Dict[str, Any]:
    return {
        "kind": window["kind"],
        "label": window["label"],
        "source": window["source"],
        "corner_number": window.get("corner_number"),
        "start_fraction": _rounded(window["start_fraction"], 6),
        "end_fraction": _rounded(window["end_fraction"], 6),
        "start_distance_m": _rounded(metrics["start_m"], 2),
        "end_distance_m": _rounded(metrics["end_m"], 2),
        "distance_m": _rounded(metrics["distance_m"], 2),
        "time_s": _rounded(metrics["time_s"], 3),
        "entry_speed_kmh": _rounded(metrics["entry_speed_kmh"], 1),
        "exit_speed_kmh": _rounded(metrics["exit_speed_kmh"], 1),
        "lap_number": lap["lap_number"],
    }


def build_counterfactual(
    *,
    driver: str = "LEC",
    baseline_lap: Optional[int] = None,
    start_fraction: Optional[float] = None,
    end_fraction: Optional[float] = None,
    corner_number: Optional[int] = None,
    window_label: Optional[str] = None,
    sector: Optional[int] = None,
    match_tolerance_kmh: float = DEFAULT_MATCH_TOLERANCE_KMH,
    min_donors: int = DEFAULT_MIN_DONORS,
    telemetry_path: Optional[Path] = None,
    season: int = SEASON,
    round_number: int = ROUND_NUMBER,
    session_code: str = SESSION_CODE,
) -> Dict[str, Any]:
    """Build one observed-window counterfactual; pure/read-only and testable.

    Window precedence: caller-supplied start_fraction/end_fraction, else sector preset,
    else the default bounded Turn 3 corner window.
    """
    driver = driver.upper()
    window = _resolve_window(
        sector=sector,
        start_fraction=start_fraction,
        end_fraction=end_fraction,
        corner_number=corner_number,
        window_label=window_label,
    )
    start_frac = window["start_fraction"]
    end_frac = window["end_fraction"]

    path = Path(telemetry_path) if telemetry_path is not None else _resolve_telemetry_path(season, round_number, session_code)
    requested = {
        "driver_code": driver,
        "baseline_lap": baseline_lap,
        "window": {
            "kind": window["kind"],
            "label": window["label"],
            "start_fraction": _rounded(start_frac, 6),
            "end_fraction": _rounded(end_frac, 6),
            "corner_number": window.get("corner_number"),
            "source": window["source"],
        },
        "match_tolerance_kmh": _rounded(match_tolerance_kmh, 2),
        "min_matched_donors": int(min_donors),
    }

    if path is None or not path.is_file():
        return _abstain(
            "telemetry_unavailable",
            "No 2022 Silverstone race telemetry extract was found under settings.parquet_dir at the expected season/round/session path.",
            dataset=_dataset_block(path=None, season=season, round_number=round_number, session_code=session_code),
            requested=requested,
            available_drivers=[],
        )

    try:
        telemetry = _load_telemetry(path)
    except Exception as exc:  # malformed/absent columns should abstain, not 500
        return _abstain(
            "telemetry_unreadable",
            f"The telemetry extract could not be parsed: {type(exc).__name__}.",
            dataset=_dataset_block(path=path, season=season, round_number=round_number, session_code=session_code),
            requested=requested,
            available_drivers=[],
        )

    eligible: List[Dict[str, Any]] = list(telemetry["eligible_laps"])
    lap_meta = _load_lap_metadata(season, round_number, session_code) if telemetry_path is None else {}
    lap_meta_excluded = 0
    if lap_meta:
        cross_filtered: List[Dict[str, Any]] = []
        for lap in eligible:
            lm = lap_meta.get((lap["driver_code"], lap["lap_number"]))
            if lm is None:
                # Preserve only laps verified clean in DuckDB when metadata covers this session
                lap_meta_excluded += 1
                continue
            if lm["track_status"] != "1" or lm["is_pit_in_lap"] or lm["is_pit_out_lap"]:
                lap_meta_excluded += 1
                continue
            cross_filtered.append({**lap, "_meta": lm})
        eligible = cross_filtered

    available_drivers = sorted({lap["driver_code"] for lap in eligible})
    dataset = _dataset_block(
        path=path,
        season=season,
        round_number=round_number,
        session_code=session_code,
        telemetry=telemetry,
    )
    if lap_meta:
        dataset["eligible_lap_count"] = len(eligible)
        dataset["eligible_driver_count"] = len(available_drivers)
        dataset["lap_metadata_cross_checked"] = True
        dataset["lap_metadata_excluded_count"] = lap_meta_excluded
    else:
        dataset["lap_metadata_cross_checked"] = False

    if telemetry["reference_length_m"] is None:
        return _abstain(
            "no_reference_lap",
            "No time-coherent full-distance lap could be established to define a reference lap length.",
            dataset=dataset,
            requested=requested,
            available_drivers=[],
        )
    if not eligible:
        return _abstain(
            "no_eligible_laps",
            "No lap passed the pre-declared completeness and 88-100 s duration eligibility filter.",
            dataset=dataset,
            requested=requested,
            available_drivers=[],
        )

    driver_laps = [lap for lap in eligible if lap["driver_code"] == driver]
    driver_lap_summaries = _summarize_driver_laps(eligible, driver)
    if not driver_laps:
        return _abstain(
            "unknown_or_ineligible_driver",
            f"Driver {driver} has no eligible clean lap in this telemetry extract.",
            dataset=dataset,
            requested=requested,
            available_drivers=available_drivers,
            driver_clean_laps=[],
        )

    if baseline_lap is None:
        baseline = min(driver_laps, key=lambda lap: (lap["duration_s"], lap["lap_number"]))
    else:
        baseline = next((lap for lap in driver_laps if lap["lap_number"] == int(baseline_lap)), None)
        if baseline is None:
            return _abstain(
                "baseline_lap_not_eligible",
                f"Lap {baseline_lap} for {driver} did not pass the clean full-lap eligibility filter.",
                dataset=dataset,
                requested=requested,
                available_drivers=available_drivers,
                driver_clean_laps=driver_lap_summaries,
            )

    base_metrics = _window_metrics(baseline, start_frac, end_frac)
    if not (
        math.isfinite(base_metrics["time_s"])
        and base_metrics["time_s"] > 0.0
        and math.isfinite(base_metrics["distance_m"])
        and base_metrics["distance_m"] > 0.0
    ):
        return _abstain(
            "invalid_baseline_window",
            "The baseline window did not produce a positive finite traversal time.",
            dataset=dataset,
            requested=requested,
            available_drivers=available_drivers,
            driver_clean_laps=driver_lap_summaries,
        )
    if base_metrics["distance_m"] < MIN_WINDOW_M:
        return _abstain(
            "window_too_short",
            f"The bounded window is only {base_metrics['distance_m']:.1f} m on the baseline lap; at least {MIN_WINDOW_M:.0f} m is required for a +/-10 m cut-point sensitivity check.",
            dataset=dataset,
            requested=requested,
            available_drivers=available_drivers,
            driver_clean_laps=driver_lap_summaries,
        )

    base_meta = baseline.get("_meta") or {}
    base_compound = base_meta.get("compound")
    base_tyre_life = base_meta.get("tyre_life")
    base_interval = base_meta.get("interval_s")

    # Match on boundary speeds, enriched with DuckDB compound/traffic/fuel/stint metadata when available.
    pool: List[Dict[str, Any]] = []
    for lap in driver_laps:
        if lap["lap_number"] == baseline["lap_number"]:
            continue
        m = _window_metrics(lap, start_frac, end_frac)
        d_entry = m["entry_speed_kmh"] - base_metrics["entry_speed_kmh"]
        d_exit = m["exit_speed_kmh"] - base_metrics["exit_speed_kmh"]
        if abs(d_entry) <= match_tolerance_kmh and abs(d_exit) <= match_tolerance_kmh:
            if not (math.isfinite(m["time_s"]) and m["time_s"] > 0.0):
                continue
            lm = lap.get("_meta") or {}
            d_comp = lm.get("compound")
            d_tlife = lm.get("tyre_life")
            d_intv = lm.get("interval_s")
            pool.append(
                {
                    "lap_number": lap["lap_number"],
                    "window_time_s": m["time_s"],
                    "delta_s": m["time_s"] - base_metrics["time_s"],
                    "entry_speed_kmh": m["entry_speed_kmh"],
                    "exit_speed_kmh": m["exit_speed_kmh"],
                    "entry_speed_mismatch_kmh": d_entry,
                    "exit_speed_mismatch_kmh": d_exit,
                    "max_abs_boundary_speed_mismatch_kmh": max(abs(d_entry), abs(d_exit)),
                    "distance_span_m": lap["span_m"],
                    "telemetry_lap_time_s": lap["duration_s"],
                    "provenance": lap["provenance"],
                    "compound": d_comp,
                    "compound_matched": (base_compound is not None and d_comp == base_compound),
                    "tyre_age_gap_laps": (d_tlife - base_tyre_life) if (d_tlife is not None and base_tyre_life is not None) else None,
                    "fuel_lap_gap": int(lap["lap_number"] - baseline["lap_number"]),
                    "in_traffic": (0.0 < d_intv <= 1.5) if d_intv is not None else None,
                    "interval_s": d_intv,
                    "_lap": lap,
                }
            )

    minimum_required = max(1, int(min_donors))
    # Prefer/filter matching compound when enough same-compound donors exist
    same_comp_pool = [r for r in pool if r["compound_matched"]] if base_compound is not None else []
    compound_filter_applied = False
    if len(same_comp_pool) >= minimum_required:
        pool = same_comp_pool
        compound_filter_applied = True

    pool.sort(key=lambda r: (r["window_time_s"], r["max_abs_boundary_speed_mismatch_kmh"], r["lap_number"]))
    if len(pool) < minimum_required:
        return _abstain(
            "insufficient_matched_donors",
            f"Only {len(pool)} clean {driver} lap(s) matched both boundary speeds within +/-{match_tolerance_kmh:.1f} km/h; at least {minimum_required} are required to form a sensitivity envelope.",
            dataset=dataset,
            requested=requested,
            available_drivers=available_drivers,
            window=window,
            baseline={
                "driver_code": driver,
                "lap_number": baseline["lap_number"],
                "telemetry_lap_time_s": _rounded(baseline["duration_s"], 3),
                "distance_span_m": _rounded(baseline["span_m"], 2),
                "provenance": baseline["provenance"],
                "window": _window_public_block(baseline, window, base_metrics),
            },
            matched_donor_count=len(pool),
            driver_clean_laps=driver_lap_summaries,
        )

    donor_choice = pool[0]
    donor = donor_choice["_lap"]
    delta_s = donor_choice["delta_s"]
    cf_lap_time_s = baseline["duration_s"] + delta_s

    # Cut-point sensitivity across BOTH selected donor and entire matched pool
    start_shifts = (-CUT_POINT_JITTER_M, 0.0, CUT_POINT_JITTER_M) if 0.0 < start_frac < 1.0 else (0.0,)
    end_shifts = (-CUT_POINT_JITTER_M, 0.0, CUT_POINT_JITTER_M) if 0.0 < end_frac < 1.0 else (0.0,)
    jitter_deltas: List[float] = []
    pool_jitter_deltas: List[float] = []
    base_shifted = [
        _window_metrics(baseline, start_frac, end_frac, ss, es)
        for ss in start_shifts
        for es in end_shifts
    ]
    for p_row in pool:
        d_lap = p_row["_lap"]
        is_sel = d_lap["lap_number"] == donor["lap_number"]
        for bm, (ss, es) in zip(
            base_shifted,
            [(ss, es) for ss in start_shifts for es in end_shifts],
        ):
            dm = _window_metrics(d_lap, start_frac, end_frac, ss, es)
            if bm["time_s"] > 0.0 and dm["time_s"] > 0.0:
                val = dm["time_s"] - bm["time_s"]
                pool_jitter_deltas.append(val)
                if is_sel:
                    jitter_deltas.append(val)
    if not jitter_deltas:
        jitter_deltas = [delta_s]
    if not pool_jitter_deltas:
        pool_jitter_deltas = list(jitter_deltas)
    jitter_min, jitter_max = min(jitter_deltas), max(jitter_deltas)
    pool_jitter_min, pool_jitter_max = min(pool_jitter_deltas), max(pool_jitter_deltas)

    donor_deltas = [row["delta_s"] for row in pool]
    donor_min, donor_max = min(donor_deltas), max(donor_deltas)
    donor_p25 = float(np.percentile(donor_deltas, 25))
    donor_median = float(np.median(donor_deltas))
    donor_p75 = float(np.percentile(donor_deltas, 75))
    donor_iqr = donor_p75 - donor_p25
    winners_curse_gap = donor_median - donor_min
    combined_min = min(donor_min, jitter_min)
    combined_max = max(donor_max, jitter_max)
    sign_robust = bool(combined_max < 0.0 or combined_min > 0.0)
    n_faster = sum(1 for d in donor_deltas if d < 0.0)
    n_slower = sum(1 for d in donor_deltas if d > 0.0)
    n_tied = len(donor_deltas) - n_faster - n_slower

    pool_public = []
    for row in sorted(pool, key=lambda r: (r["delta_s"], r["lap_number"])):
        pool_public.append(
            {
                "lap_number": row["lap_number"],
                "window_time_s": _rounded(row["window_time_s"], 3),
                "delta_s": _rounded(row["delta_s"], 3),
                "entry_speed_kmh": _rounded(row["entry_speed_kmh"], 1),
                "exit_speed_kmh": _rounded(row["exit_speed_kmh"], 1),
                "entry_speed_mismatch_kmh": _rounded(row["entry_speed_mismatch_kmh"], 1),
                "exit_speed_mismatch_kmh": _rounded(row["exit_speed_mismatch_kmh"], 1),
                "max_abs_boundary_speed_mismatch_kmh": _rounded(row["max_abs_boundary_speed_mismatch_kmh"], 1),
                "selected": row["lap_number"] == donor["lap_number"],
                "telemetry_lap_time_s": _rounded(row["telemetry_lap_time_s"], 3),
                "compound": row["compound"],
                "compound_matched": row["compound_matched"],
                "tyre_age_gap_laps": row["tyre_age_gap_laps"],
                "fuel_lap_gap": row["fuel_lap_gap"],
                "in_traffic": row["in_traffic"],
                "interval_s": _rounded(row["interval_s"], 3),
            }
        )

    rest_of_lap_s = baseline["duration_s"] - base_metrics["time_s"]
    direction = "faster" if delta_s < 0.0 else ("slower" if delta_s > 0.0 else "unchanged")
    cid = f"silverstone-2022-{driver.lower()}-l{baseline['lap_number']}-{_window_id_suffix(window)}-from-l{donor['lap_number']}"
    descriptor = window["label"]
    if window["kind"] == "distance_third":
        descriptor = f"distance third {window['sector_index']}"

    return {
        "supported": True,
        "abstained": False,
        "status": "ok",
        "counterfactual_id": cid,
        "title": f"{driver} lap {baseline['lap_number']}: replace {descriptor} with the fastest boundary-matched observed traversal from lap {donor['lap_number']}",
        "dataset": dataset,
        "requested": requested,
        "available_drivers": available_drivers,
        "window": window,
        "baseline": {
            "driver_code": driver,
            "lap_number": baseline["lap_number"],
            "telemetry_lap_time_s": _rounded(baseline["duration_s"], 3),
            "distance_span_m": _rounded(baseline["span_m"], 2),
            "n_samples": baseline["n_samples"],
            "max_time_gap_s": _rounded(baseline["max_time_gap_s"], 3),
            "provenance": baseline["provenance"],
            "window": _window_public_block(baseline, window, base_metrics),
            "rest_of_lap_s": _rounded(rest_of_lap_s, 3),
        },
        "alternate": {
            "kind": "matched_observed_window",
            "driver_code": driver,
            "donor_lap_number": donor["lap_number"],
            "window_time_s": _rounded(donor_choice["window_time_s"], 3),
            "delta_vs_baseline_window_s": _rounded(delta_s, 3),
            "entry_speed_kmh": _rounded(donor_choice["entry_speed_kmh"], 1),
            "exit_speed_kmh": _rounded(donor_choice["exit_speed_kmh"], 1),
            "entry_speed_mismatch_kmh": _rounded(donor_choice["entry_speed_mismatch_kmh"], 1),
            "exit_speed_mismatch_kmh": _rounded(donor_choice["exit_speed_mismatch_kmh"], 1),
            "max_abs_boundary_speed_mismatch_kmh": _rounded(donor_choice["max_abs_boundary_speed_mismatch_kmh"], 1),
            "donor_telemetry_lap_time_s": _rounded(donor["duration_s"], 3),
            "donor_distance_span_m": _rounded(donor["span_m"], 2),
            "donor_n_samples": donor["n_samples"],
            "donor_provenance": donor["provenance"],
            "selection_rule": "minimum observed window time among same-driver clean laps satisfying both boundary-speed tolerances; ties by smaller mismatch then lower lap number",
        },
        "whole_lap": {
            "observed_lap_time_s": _rounded(baseline["duration_s"], 3),
            "rest_of_lap_held_fixed_s": _rounded(rest_of_lap_s, 3),
            "counterfactual_lap_time_s": _rounded(cf_lap_time_s, 3),
            "delta_s": _rounded(delta_s, 3),
            "direction": direction,
            "arithmetic": "counterfactual_lap = observed_lap - baseline_window + alternate_window",
            "delta_definition": "alternate_window_time_s - baseline_window_time_s; negative means faster",
        },
        "matching": {
            "driver_matched": True,
            "boundary_speed_tolerance_kmh": _rounded(match_tolerance_kmh, 2),
            "matched_donor_count": len(pool),
            "min_required_donors": minimum_required,
            "lap_metadata_cross_checked": bool(lap_meta),
            "compound_filter_applied": compound_filter_applied,
            "baseline_compound": base_compound,
            "baseline_tyre_life": base_tyre_life,
            "baseline_in_traffic": (0.0 < base_interval <= 1.5) if base_interval is not None else None,
            "baseline_interval_s": _rounded(base_interval, 3),
            "donor_tyre_age_gap_laps": donor_choice["tyre_age_gap_laps"],
            "donor_fuel_lap_gap": donor_choice["fuel_lap_gap"],
            "donor_in_traffic": donor_choice["in_traffic"],
            "matched_fields": (
                ["driver_code", "entry and exit speeds at the two normalized window boundaries"]
                + (["green-flag non-pit DuckDB laps", "compound"] if compound_filter_applied else (["green-flag non-pit DuckDB laps"] if lap_meta else []))
            ),
            "unmatched_confounders": ["fuel load", "tyre compound/age" if not compound_filter_applied else "tyre thermal/wear age", "weather", "track evolution", "traffic", "driver adaptation"],
        },
        "uncertainty": {
            "kind": "sensitivity_envelope_not_confidence_interval",
            "donor_delta_range_s": [_rounded(donor_min, 3), _rounded(donor_max, 3)],
            "donor_delta_median_s": _rounded(donor_median, 3),
            "donor_delta_p25_s": _rounded(donor_p25, 3),
            "donor_delta_p75_s": _rounded(donor_p75, 3),
            "donor_delta_iqr_s": _rounded(donor_iqr, 3),
            "winners_curse_gap_s": _rounded(winners_curse_gap, 3),
            "cut_point_jitter_m": CUT_POINT_JITTER_M,
            "cut_point_delta_range_s": [_rounded(jitter_min, 3), _rounded(jitter_max, 3)],
            "pool_cut_point_delta_range_s": [_rounded(pool_jitter_min, 3), _rounded(pool_jitter_max, 3)],
            "combined_sensitivity_range_s": [_rounded(combined_min, 3), _rounded(combined_max, 3)],
            "n_faster_donors": n_faster,
            "n_slower_donors": n_slower,
            "n_tied_donors": n_tied,
            "sign_robust": sign_robust,
            "sign_interpretation": (
                "All matched alternates and cut-point perturbations agree on the sign of the delta."
                if sign_robust
                else "The sign is not robust: the matched donor pool and/or cut-point perturbations include both faster and slower outcomes. Treat the point delta as a best-matched observed traversal, not a reliable expected gain."
            ),
            "note": "Envelope over the finite observed donor pool (min/IQR/median/max exposing winner's-curse selection) and +/-10 m interior cut-point jitter across the full matched pool. It is not a sampling confidence interval and excludes unobserved confounders and any boundary-transient penalty.",
        },
        "donor_pool": pool_public,
        "driver_clean_laps": driver_lap_summaries,
        "fixed_assumptions": FIXED_ASSUMPTIONS,
        "abstention": None,
    }


@router.get("/races")
def list_counterfactual_races() -> Dict[str, Any]:
    """List every season/round with a local race telemetry extract eligible for counterfactual analysis."""
    telemetry_root = settings.parquet_dir / "telemetry"
    races: List[Dict[str, Any]] = []
    if telemetry_root.is_dir():
        for pq in sorted(telemetry_root.glob("season=*/round=*/R.parquet")):
            try:
                season = int(pq.parent.parent.name.split("=", 1)[1])
                rnd = int(pq.parent.name.split("=", 1)[1])
            except (IndexError, ValueError):
                continue
            info = _lookup_race_info(season, rnd)
            races.append(
                {
                    "season": season,
                    "round_number": rnd,
                    "session_code": "R",
                    "event_name": info["event_name"],
                    "circuit_id": info["circuit_id"],
                    "circuit_name": info["circuit_name"],
                }
            )
    return {"count": len(races), "races": races}


@router.get("")
def get_telemetry_counterfactual(
    season: int = Query(SEASON, ge=1950, le=2100, description="Grand Prix season (defaults to 2022)."),
    round_number: int = Query(ROUND_NUMBER, ge=1, le=30, description="Grand Prix round number (defaults to 10, Silverstone)."),
    driver: str = Query("LEC", min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$", description="Three-letter driver code; default is LEC."),
    baseline_lap: Optional[int] = Query(None, ge=1, le=100, description="Clean baseline lap; omit to use the driver's fastest eligible lap."),
    start_fraction: Optional[float] = Query(None, ge=0.0, le=1.0, allow_inf_nan=False, description="Start of the bounded window as a fraction of each lap's recorded distance span. Supply together with end_fraction."),
    end_fraction: Optional[float] = Query(None, gt=0.0, le=1.0, allow_inf_nan=False, description="End of the bounded window as a fraction of each lap's recorded distance span. Supply together with start_fraction; must exceed start_fraction."),
    corner_number: Optional[int] = Query(None, ge=1, le=50, description="Optional selected-corner number used only for labels and provenance when explicit bounds are supplied."),
    sector: Optional[str] = Query(None, pattern=r"^sector_[123]$", description="Legacy distance-third preset, used only when start_fraction/end_fraction are omitted. Default with no bounds is the bounded Turn 3 corner window."),
    match_tolerance_kmh: float = Query(DEFAULT_MATCH_TOLERANCE_KMH, ge=0.5, le=15.0, allow_inf_nan=False, description="Maximum absolute boundary-speed mismatch at both window ends."),
) -> Dict[str, Any]:
    """Observed window-transplant counterfactual across any telemetry-backed Grand Prix with explicit uncertainty.

    Preferred request: start_fraction + end_fraction for the selected corner window
    (optionally corner_number for labeling).  Missing or insufficient evidence returns
    HTTP 200 with supported=false and abstained=true, so scientific abstention is
    distinguishable from an API failure.  Malformed query parameters return HTTP 422.
    """
    if (start_fraction is None) != (end_fraction is None):
        raise HTTPException(status_code=422, detail="start_fraction and end_fraction must be supplied together")
    if start_fraction is not None and end_fraction is not None and start_fraction >= end_fraction:
        raise HTTPException(status_code=422, detail="start_fraction must be less than end_fraction")

    sector_index = int(sector.split("_")[1]) if sector else None
    try:
        return build_counterfactual(
            season=int(season),
            round_number=int(round_number),
            driver=driver.upper(),
            baseline_lap=baseline_lap,
            start_fraction=start_fraction,
            end_fraction=end_fraction,
            corner_number=corner_number,
            sector=sector_index,
            match_tolerance_kmh=float(match_tolerance_kmh),
            min_donors=DEFAULT_MIN_DONORS,
        )
    except ValueError as exc:
        # Defensive fallback; the HTTP surface validates the same conditions above.
        return _abstain("invalid_window", str(exc), available_drivers=[])
