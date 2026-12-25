from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.acquisition.openf1_client import OpenF1Client
from apex.db.sqlite_store import SQLiteStore
from apex.live.providers import LiveStreamProvider, OpenF1LiveProvider
from apex.live.stream_processor import LiveStreamProcessor
from apex.models.features import _ensure_causal_intervals
from apex.processing.map_matching import GeospatialMapMatcher


class _StaticProvider(LiveStreamProvider):
    provider_name = "test_static"
    is_emulated = False

    def __init__(self) -> None:
        self._meta = {"season": 2026, "round_number": 1, "circuit_id": ""}

    def get_session_metadata(self):
        return dict(self._meta)

    def poll_events(self):
        return []

    def health(self):
        return {"provider": self.provider_name, "connected": True}


def _lap_event(ts: str, lap_number: int, driver_code: str = "VER") -> dict:
    return {
        "channel": "lap",
        "event_ts": ts,
        "ingest_ts": ts,
        "seq": lap_number,
        "payload": {
            "driver_code": driver_code,
            "driver_number": 1,
            "lap_number": lap_number,
            "position": 1,
            "lap_time_ms": 90000.0,
        },
    }


def test_stream_timestamp_ordering_normalizes_precision_and_timezone(tmp_path: Path) -> None:
    # Lexicographically ".500Z" < "Z" even though 14:05:00.500 is later than 14:05:00.000.
    sp = LiveStreamProcessor(_StaticProvider(), SQLiteStore(tmp_path / "ts_a.db"))
    sp.process_events(
        [
            _lap_event("2026-03-01T14:05:00Z", 1),
            _lap_event("2026-03-01T14:05:00.500Z", 2),
        ]
    )
    assert sp.get_state_snapshot()["stats"]["out_of_order_dropped"] == 0
    assert sp.drivers["VER"]["lap_number"] == 2

    sp = LiveStreamProcessor(_StaticProvider(), SQLiteStore(tmp_path / "ts_b.db"))
    sp.process_events(
        [
            _lap_event("2026-03-01T15:05:00+01:00", 1),  # 14:05:00Z
            _lap_event("2026-03-01T14:05:00.250Z", 2),  # later by 250ms
            _lap_event("2026-03-01T15:05:00.100+01:00", 3),  # earlier than lap 2
        ]
    )
    snap = sp.get_state_snapshot()
    assert snap["stats"]["out_of_order_dropped"] == 1
    assert sp.drivers["VER"]["lap_number"] == 2

    # Unparseable timestamps still fall back to deterministic lexical ordering without crashing.
    sp = LiveStreamProcessor(_StaticProvider(), SQLiteStore(tmp_path / "ts_c.db"))
    sp.process_events(
        [
            _lap_event("zzz-first", 1),
            _lap_event("aaa-late-arrival", 2),
            _lap_event("zzz2-second", 3),
        ]
    )
    snap = sp.get_state_snapshot()
    assert snap["stats"]["out_of_order_dropped"] == 1
    assert sp.drivers["VER"]["lap_number"] == 3


def test_stream_telemetry_preserves_sparse_fields_and_raw_driver_keys(tmp_path: Path) -> None:
    sp = LiveStreamProcessor(_StaticProvider(), SQLiteStore(tmp_path / "tel.db"))
    sp.process_events(
        [
            {
                "channel": "car_data",
                "event_ts": "2026-03-01T14:00:01Z",
                "payload": {
                    "driver_number": 1,
                    "speed": 300,
                    "n_gear": 7,
                    "throttle": 95,
                    "brake": False,
                },
            },
            {
                "channel": "location",
                "event_ts": "2026-03-01T14:00:02Z",
                "payload": {"driver_number": 1, "x": 1.5, "y": 2.5},
            },
            {
                "channel": "car_data",
                "event_ts": "2026-03-01T14:00:03Z",
                "payload": {"driver_number": 1, "speed": 310},
            },
        ]
    )
    tower = sp.get_state_snapshot()["timing_tower"]
    assert len(tower) == 1
    d = tower[0]
    assert d["driver_code"] == "#1"
    assert d["speed_kmh"] == 310
    assert d["gear"] == 7
    assert d["throttle_pct"] == 95
    assert d["brake"] is False
    assert d["x"] == 1.5 and d["y"] == 2.5

    # OpenF1 timing channels with only driver_number must update the exact same state entry.
    sp.process_events(
        [
            {
                "channel": "position",
                "event_ts": "2026-03-01T14:00:04Z",
                "payload": {"driver_number": 1, "position": 1},
            },
            {
                "channel": "intervals",
                "event_ts": "2026-03-01T14:00:05Z",
                "payload": {"driver_number": 1, "interval": 0.8, "gap_to_leader": 0.8},
            },
            {
                "channel": "intervals",
                "event_ts": "2026-03-01T14:00:06Z",
                "payload": {"driver_number": 1, "interval": 0.6},
            },
            {
                "channel": "stints",
                "event_ts": "2026-03-01T14:00:07Z",
                "payload": {"driver_number": 1, "compound": "soft", "stint_number": 2},
            },
            {
                "channel": "pit",
                "event_ts": "2026-03-01T14:00:08Z",
                "payload": {"driver_number": 1, "lap_number": 5},
            },
        ]
    )
    tower = sp.get_state_snapshot()["timing_tower"]
    assert len(tower) == 1
    d = tower[0]
    assert d["position"] == 1
    assert d["prev_interval_s"] == 0.8
    assert d["interval_s"] == 0.6
    assert d["gap_to_leader_s"] == 0.8
    assert d["compound"] == "SOFT"
    assert d["stint"] == 2
    assert d["in_pit"] is True
    # Earlier telemetry remains intact across timing-channel updates.
    assert d["speed_kmh"] == 310
    assert d["gear"] == 7
    assert d["x"] == 1.5 and d["y"] == 2.5

    # Explicit driver_code payloads keep raw-code keying and sparse location updates preserve prior fields.
    sp.process_events(
        [
            {
                "channel": "telemetry",
                "event_ts": "2026-03-01T14:01:00Z",
                "payload": {
                    "driver_code": "VER",
                    "x": 10.0,
                    "y": 20.0,
                    "speed_kmh": 280.0,
                    "gear": 6,
                    "throttle_pct": 50.0,
                    "brake": False,
                },
            },
            {
                "channel": "location",
                "event_ts": "2026-03-01T14:01:01Z",
                "payload": {"driver_code": "VER", "x": 11.0},
            },
        ]
    )
    ver = sp.drivers["VER"]
    assert ver["x"] == 11.0 and ver["y"] == 20.0
    assert ver["speed_kmh"] == 280.0 and ver["gear"] == 6
    assert ver["throttle_pct"] == 50.0 and ver["brake"] is False
    assert "#1" in sp.drivers and "1" not in sp.drivers


def test_provider_uses_filtered_session_fetch_with_legacy_fallback() -> None:
    class _FilteredClient:
        def __init__(self) -> None:
            self.calls = []

        def fetch_session(self, session_key):
            self.calls.append(("fetch_session", session_key))
            if str(session_key) == "555":
                return {"session_key": 555, "session_name": "Qualifying"}
            return None

        def fetch_sessions(self, year=None):
            raise AssertionError("unfiltered fetch_sessions should not be used when fetch_session exists")

    filtered = _FilteredClient()
    prov = OpenF1LiveProvider(session_key="555", client=filtered)
    meta = prov.get_session_metadata()
    assert meta["session_key"] == 555 and meta["session_name"] == "Qualifying"
    assert filtered.calls == [("fetch_session", "555")]

    class _LegacyClient:
        def __init__(self) -> None:
            self.calls = 0

        def fetch_sessions(self, year=None):
            self.calls += 1
            return [{"session_key": 1, "session_name": "Practice"}, {"session_key": 2, "session_name": "Race"}]

    legacy = _LegacyClient()
    prov_legacy = OpenF1LiveProvider(session_key="2", client=legacy)
    meta_legacy = prov_legacy.get_session_metadata()
    assert meta_legacy["session_key"] == 2 and meta_legacy["session_name"] == "Race"
    assert legacy.calls == 1


def test_openf1_client_fetch_session_filters_server_side() -> None:
    client = OpenF1Client(base_url="http://example.invalid", api_key="test-key")
    calls = []

    def fake_get(endpoint, params=None):
        calls.append((endpoint, params))
        return [{"session_key": 42, "session_name": "Race"}, {"session_key": 43, "session_name": "Sprint"}]

    client._get_json = fake_get  # type: ignore[method-assign]
    try:
        row = client.fetch_session(42)
        assert row is not None and row["session_name"] == "Race"
        assert calls == [("sessions", {"session_key": 42})]
    finally:
        client.close()


def test_map_matcher_wraps_signed_delta_at_track_boundary() -> None:
    # Start/finish boundary: corner 1 sits 100m after 0m.
    circ_start = {
        "circuit_id": "ring_start",
        "length_m": 5000.0,
        "corners": [
            {"number": 1, "x": 0.0, "y": 0.0, "distance_m": 100.0},
            {"number": 2, "x": 500.0, "y": 500.0, "distance_m": 2500.0},
        ],
        "geometry": [{"x": 0.0, "y": 0.0, "d": 0.0}],
    }
    mm = GeospatialMapMatcher(circ_start)
    r = mm.match_point(lap_distance_m=4980.0)
    assert r["nearest_corner"] == 1 and r["phase"] == "CORNER_ENTRY"
    assert mm.match_point(lap_distance_m=4975.0)["phase"] == "STRAIGHT"
    assert mm.match_point(lap_distance_m=5090.0)["phase"] == "APEX"
    assert mm.match_point(lap_distance_m=5150.0)["phase"] == "CORNER_EXIT"

    # Late corner before the line: point just after start/finish is exiting corner 3.
    circ_end = {
        "circuit_id": "ring_end",
        "length_m": 5000.0,
        "corners": [
            {"number": 1, "x": 0.0, "y": 0.0, "distance_m": 1000.0},
            {"number": 2, "x": 500.0, "y": 500.0, "distance_m": 2500.0},
            {"number": 3, "x": 1000.0, "y": 0.0, "distance_m": 4950.0},
        ],
        "geometry": [{"x": 0.0, "y": 0.0, "d": 0.0}],
    }
    mm = GeospatialMapMatcher(circ_end)
    r = mm.match_point(lap_distance_m=50.0)
    assert r["nearest_corner"] == 3 and r["phase"] == "CORNER_EXIT"
    r = mm.match_point(lap_distance_m=5020.0)  # wraps to 20m
    assert r["nearest_corner"] == 3 and r["phase"] == "CORNER_EXIT"
    r = mm.match_point(lap_distance_m=4960.0)
    assert r["nearest_corner"] == 3 and r["phase"] == "APEX"


def test_causal_interval_estimation_stays_nan_after_missing_lap_duration() -> None:
    rows = []
    for drv, times in {
        "A": [90000.0, None, 90000.0],
        "B": [90000.0, 90000.0, 90000.0],
        "C": [90000.0, 95000.0, 95000.0],
    }.items():
        for lap, t in enumerate(times, start=1):
            rows.append(
                {
                    "season": 2024,
                    "round_number": 1,
                    "driver_code": drv,
                    "lap_number": lap,
                    "lap_time_ms": t,
                    "interval_s": np.nan,
                    "gap_to_leader_s": np.nan,
                }
            )
    out = _ensure_causal_intervals(pd.DataFrame(rows)).set_index(["driver_code", "lap_number"])

    # Driver A's cumulative time is unknown from lap 2 onward; no fabricated interval/gap.
    assert pd.isna(out.loc[("A", 2), "interval_s"])
    assert pd.isna(out.loc[("A", 2), "gap_to_leader_s"])
    assert pd.isna(out.loc[("A", 3), "interval_s"])
    assert pd.isna(out.loc[("A", 3), "gap_to_leader_s"])

    # Uninterrupted drivers still receive causal cumulative-difference estimates.
    assert out.loc[("C", 2), "interval_s"] == 5.0
    assert out.loc[("C", 3), "interval_s"] == 10.0
    assert out.loc[("C", 3), "gap_to_leader_s"] == 10.0
    assert out.loc[("A", 1), "gap_to_leader_s"] == 0.0
