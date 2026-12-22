from __future__ import annotations

import time
from collections import Counter
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apex.api import deps
from apex.api.routers import live
from apex.db.sqlite_store import SQLiteStore
from apex.live import providers as live_providers
from apex.live.providers import OpenF1LiveProvider
from apex.live.stream_processor import LiveStreamProcessor

NOW = datetime(2026, 3, 1, 13, 30, 0, tzinfo=timezone.utc)


def _http_error(status: int, url: str = "https://api.openf1.org/v1/test") -> httpx.HTTPStatusError:
    req = httpx.Request("GET", url)
    resp = httpx.Response(status, request=req)
    return httpx.HTTPStatusError(f"{status} error", request=req, response=resp)


def _session(session_key: int = 1001, start: datetime | None = None, end: datetime | None = None, **extra):
    data = {
        "session_key": session_key,
        "session_name": "Race",
        "year": 2026,
        "date_start": (start or NOW - timedelta(hours=1)).isoformat(),
        "date_end": (end or NOW + timedelta(hours=1)).isoformat(),
    }
    data.update(extra)
    return data


class FakeOpenF1Client:
    """Offline OpenF1 stand-in with per-endpoint faults and call counting."""

    def __init__(self, latest=None, session_row=None, live_now: datetime | None = None, **channels):
        self.latest = latest
        self.session_row = session_row
        self.api_key = None
        self.calls: Counter[str] = Counter()
        self.fail_on_poll: dict[str, list[Exception]] = {}
        self.rows: dict[str, list[dict]] = {
            "drivers": channels.get("drivers", []),
            "position": channels.get("position", []),
            "intervals": channels.get("intervals", []),
            "race_control": channels.get("race_control", []),
            "weather": channels.get("weather", []),
            "car_data": channels.get("car_data", []),
            "location": channels.get("location", []),
            "stints": channels.get("stints", []),
            "pit": channels.get("pit", []),
        }
        self._now = live_now

    def _maybe_fail(self, name: str) -> None:
        queue = self.fail_on_poll.get(name)
        if queue:
            exc = queue.pop(0)
            if exc is not None:
                raise exc

    def fetch_latest_session(self):
        self.calls["fetch_latest_session"] += 1
        self._maybe_fail("fetch_latest_session")
        return self.latest

    def fetch_session(self, session_key):
        self.calls["fetch_session"] += 1
        self._maybe_fail("fetch_session")
        return self.session_row

    def fetch_sessions(self, year=None):
        self.calls["fetch_sessions"] += 1
        return [self.session_row] if self.session_row else []

    def _channel(self, name: str, *args, **kwargs):
        self.calls[name] += 1
        self._maybe_fail(name)
        return list(self.rows.get(name, []))

    def fetch_drivers(self, session_key):
        return self._channel("drivers", session_key)

    def fetch_position(self, session_key, date_gt=None):
        return self._channel("position", session_key, date_gt=date_gt)

    def fetch_intervals(self, session_key, date_gt=None):
        return self._channel("intervals", session_key, date_gt=date_gt)

    def fetch_race_control(self, session_key, date_gt=None):
        return self._channel("race_control", session_key, date_gt=date_gt)

    def fetch_weather(self, session_key, date_gt=None):
        return self._channel("weather", session_key, date_gt=date_gt)

    def fetch_car_data(self, session_key, date_gt=None):
        return self._channel("car_data", session_key, date_gt=date_gt)

    def fetch_location(self, session_key, date_gt=None):
        return self._channel("location", session_key, date_gt=date_gt)

    def fetch_stints(self, session_key):
        return self._channel("stints", session_key)

    def fetch_pit(self, session_key):
        return self._channel("pit", session_key)

    def close(self):
        self.calls["close"] += 1


@pytest.fixture
def fixed_clock(monkeypatch):
    clock = {"now": NOW}

    def fake_now():
        return clock["now"]

    monkeypatch.setattr(live_providers, "_utc_now", fake_now)
    return clock


# ---------------------------------------------------------------------------
# Inactive weekend / session lifecycle detection
# ---------------------------------------------------------------------------


def test_ended_session_is_inactive_and_never_polls_channels(fixed_clock, tmp_path) -> None:
    ended = _session(session_key=900, start=NOW - timedelta(hours=3), end=NOW - timedelta(hours=1))
    client = FakeOpenF1Client(latest=ended)
    prov = OpenF1LiveProvider(session_key="latest", client=client)
    sqlite = SQLiteStore(tmp_path / "ops.db")
    try:
        proc = LiveStreamProcessor(prov, sqlite=sqlite)
        state = proc.tick()

        assert client.calls["position"] == 0
        assert client.calls["intervals"] == 0
        assert client.calls["car_data"] == 0
        assert client.calls["location"] == 0
        health = state["provider_health"]
        assert health["session_phase"] == "ENDED"
        assert health["session_is_live"] is False
        assert health["connected"] is False
        assert health["error_kind"] is None
        assert "not currently live" in health["session_detail"]
        assert state["connection_health"] == "INACTIVE"
        assert state["freshness_s"] is None
        assert state["staleness"]["has_received_events"] is False
        assert "not currently live" in state["connection_reason"].lower()
    finally:
        sqlite.db_path.unlink(missing_ok=True)


def test_no_session_and_upcoming_session_are_inactive_without_channel_calls(fixed_clock) -> None:
    client = FakeOpenF1Client(latest=None)
    prov = OpenF1LiveProvider(session_key="latest", client=client)
    assert prov.poll_events() == []
    health = prov.health()
    assert health["session_phase"] == "NO_SESSION"
    assert health["session_is_live"] is False
    assert health["connected"] is False
    assert client.calls["position"] == 0

    upcoming = _session(session_key=901, start=NOW + timedelta(hours=1), end=NOW + timedelta(hours=3))
    client2 = FakeOpenF1Client(latest=upcoming)
    prov2 = OpenF1LiveProvider(session_key="latest", client=client2)
    assert prov2.poll_events() == []
    health2 = prov2.health()
    assert health2["session_phase"] == "UPCOMING"
    assert health2["session_is_live"] is False
    assert health2["connected"] is False
    assert client2.calls["position"] == 0


def test_session_ending_while_streaming_flips_to_inactive(fixed_clock, tmp_path) -> None:
    start = NOW - timedelta(hours=1)
    end = NOW + timedelta(minutes=10)
    client = FakeOpenF1Client(
        session_row=_session(session_key=77, start=start, end=end),
        position=[{"driver_number": 1, "position": 1, "date": "2026-03-01T13:29:00Z"}],
    )
    prov = OpenF1LiveProvider(session_key="77", client=client)
    sqlite = SQLiteStore(tmp_path / "ops.db")
    try:
        proc = LiveStreamProcessor(prov, sqlite=sqlite)
        first = proc.tick()
        assert first["connection_health"] == "HEALTHY"
        polls_before = client.calls["position"]

        fixed_clock["now"] = end + timedelta(minutes=5)
        assert prov.poll_events() == []
        assert client.calls["position"] == polls_before  # ended session must stop issuing channel calls
        state = proc.get_state_snapshot()
        assert state["connection_health"] == "INACTIVE"
        assert state["provider_health"]["session_phase"] == "ENDED"
        assert state["provider_health"]["session_is_live"] is False
    finally:
        sqlite.db_path.unlink(missing_ok=True)


def test_latest_transitions_from_ended_session_to_new_live_session(fixed_clock) -> None:
    ended = _session(session_key=100, start=NOW - timedelta(hours=3), end=NOW - timedelta(hours=1))
    client = FakeOpenF1Client(latest=ended)
    prov = OpenF1LiveProvider(session_key="latest", client=client)
    assert prov.poll_events() == []
    assert prov.health()["session_phase"] == "ENDED"

    fixed_clock["now"] = NOW + timedelta(minutes=20)
    client.latest = _session(session_key=101, start=NOW + timedelta(minutes=10), end=NOW + timedelta(hours=2))
    client.rows["position"] = [{"driver_number": 1, "position": 2, "date": "2026-03-01T13:51:00Z"}]
    events = prov.poll_events()
    assert any(e["channel"] == "session_transition" for e in events)
    transition = next(e for e in events if e["channel"] == "session_transition")
    assert transition["payload"]["previous_session_key"] == "100"
    assert transition["payload"]["new_session_key"] == "101"
    assert any(e["channel"] == "position" for e in events)
    health = prov.health()
    assert health["session_phase"] == "LIVE"
    assert health["session_transitions"] == 1
    assert health["connected"] is True


# ---------------------------------------------------------------------------
# Credentials and provider errors
# ---------------------------------------------------------------------------


def test_auth_failure_short_circuits_and_is_classified(fixed_clock, tmp_path) -> None:
    client = FakeOpenF1Client(latest=_session())
    client.fail_on_poll["position"] = [_http_error(401)]
    prov = OpenF1LiveProvider(session_key="latest", client=client)
    sqlite = SQLiteStore(tmp_path / "ops.db")
    try:
        proc = LiveStreamProcessor(prov, sqlite=sqlite)
        state = proc.tick()
        health = state["provider_health"]
        assert health["auth_expired"] is True
        assert health["error_kind"] == "auth"
        assert health["http_status"] == 401
        assert health["connected"] is False
        assert "401" in health["last_error"]
        # A credential failure must stop the cycle instead of hammering every other endpoint.
        assert client.calls["intervals"] == 0
        assert client.calls["car_data"] == 0
        assert state["connection_health"] == "DISCONNECTED"
        assert state["freshness_s"] is None

        # A later poll with no recovery still must not poll channels.
        assert prov.poll_events() == []
        assert client.calls["intervals"] == 0
    finally:
        sqlite.db_path.unlink(missing_ok=True)


def test_auth_refresh_recovers_and_resumes_real_channels(fixed_clock) -> None:
    client = FakeOpenF1Client(
        latest=_session(),
        drivers=[{"driver_number": 1, "name_acronym": "VER"}],
        position=[{"driver_number": 1, "position": 1, "date": "2026-03-01T13:29:00Z"}],
    )
    client.fail_on_poll["position"] = [_http_error(401)]
    tokens = {"n": 0}

    def refresh():
        tokens["n"] += 1
        return "fresh-token"

    prov = OpenF1LiveProvider(session_key="latest", token_refresh_fn=refresh, client=client)
    assert prov.poll_events() == []  # first cycle flagged 401, recovered token, exits cleanly
    assert tokens["n"] == 1
    assert client.api_key == "fresh-token"
    assert prov.health()["auth_expired"] is False
    assert prov.health()["error_kind"] is None

    events = prov.poll_events()
    assert [e["channel"] for e in events] == ["position"]
    assert prov.health()["connected"] is True
    assert client.calls["car_data"] == 1
    assert client.calls["location"] == 1


def test_provider_metadata_errors_are_classified(fixed_clock) -> None:
    network_client = FakeOpenF1Client(session_row=None)
    network_client.fail_on_poll["fetch_session"] = [httpx.ConnectError("connection refused")]
    prov = OpenF1LiveProvider(session_key="77", client=network_client)
    assert prov.poll_events() == []
    health = prov.health()
    assert health["error_kind"] == "network"
    assert health["connected"] is False
    assert network_client.calls["position"] == 0

    server_client = FakeOpenF1Client(session_row=None)
    server_client.fail_on_poll["fetch_session"] = [_http_error(500)]
    prov2 = OpenF1LiveProvider(session_key="77", client=server_client)
    assert prov2.poll_events() == []
    health2 = prov2.health()
    assert health2["error_kind"] == "provider_error"
    assert health2["http_status"] == 500
    assert health2["connected"] is False
    assert server_client.calls["position"] == 0

    rate_client = FakeOpenF1Client(session_row=None)
    rate_client.fail_on_poll["fetch_session"] = [_http_error(429)]
    prov3 = OpenF1LiveProvider(session_key="77", client=rate_client)
    assert prov3.poll_events() == []
    health3 = prov3.health()
    assert health3["error_kind"] == "rate_limit"
    assert health3["http_status"] == 429
    assert health3["connected"] is False


def test_missing_session_metadata_is_not_treated_as_connected(fixed_clock) -> None:
    client = FakeOpenF1Client(session_row=None)
    prov = OpenF1LiveProvider(session_key="555", client=client)
    assert prov.poll_events() == []
    health = prov.health()
    assert health["session_phase"] == "NO_SESSION"
    assert health["connected"] is False
    assert health["last_ok_age_s"] is None
    assert client.calls["position"] == 0


# ---------------------------------------------------------------------------
# Real OpenF1 channel payloads
# ---------------------------------------------------------------------------


def test_real_openf1_channels_populate_processor(fixed_clock, tmp_path) -> None:
    client = FakeOpenF1Client(
        latest=_session(session_key=2026),
        drivers=[
            {"driver_number": 1, "name_acronym": "VER"},
            {"driver_number": 44, "name_acronym": "HAM"},
        ],
        position=[
            {"driver_number": 1, "position": 1, "date": "2026-03-01T13:29:00Z"},
            {"driver_number": 44, "position": 2, "date": "2026-03-01T13:29:00Z"},
        ],
        intervals=[
            {"driver_number": 1, "interval": "+0.000", "gap_to_leader": 0, "date": "2026-03-01T13:29:01Z"},
            {"driver_number": 44, "interval": "+1.234", "gap_to_leader": "+3.456", "date": "2026-03-01T13:29:01Z"},
            {"driver_number": 16, "interval": "+1 LAP", "gap_to_leader": "+1 LAP", "date": "2026-03-01T13:29:01Z"},
        ],
        car_data=[
            {"driver_number": 1, "speed": "312", "n_gear": 7, "throttle": "88.5", "brake": False, "date": "2026-03-01T13:29:02Z"}
        ],
        location=[{"driver_number": 1, "x": 123.5, "y": -45.25, "date": "2026-03-01T13:29:03Z"}],
        race_control=[{"message": "TRACK CLEAR", "category": "Other", "date": "2026-03-01T13:29:04Z"}],
        weather=[{"air_temperature": 22.0, "track_temperature": 34.0, "rainfall": 0, "date": "2026-03-01T13:29:05Z"}],
        stints=[{"driver_number": 1, "compound": "MEDIUM", "stint_number": 1, "lap_end": 18}],
        pit=[{"driver_number": 44, "lap_number": 12, "date": "2026-03-01T13:29:06Z"}],
    )
    prov = OpenF1LiveProvider(session_key="latest", client=client)
    sqlite = SQLiteStore(tmp_path / "ops.db")
    try:
        proc = LiveStreamProcessor(prov, sqlite=sqlite)
        state = proc.tick()

        assert state["connection_health"] == "HEALTHY"
        assert state["freshness_s"] is not None and state["freshness_s"] < 5
        assert state["staleness"]["is_stale"] is False
        assert state["provider_health"]["enabled_channels"] == [
            "position", "intervals", "race_control", "weather", "car_data", "location", "stints", "pit"
        ]
        # Every real channel was requested.
        for ch in ("position", "intervals", "race_control", "weather", "car_data", "location", "stints", "pit"):
            assert client.calls[ch] == 1, ch
        ver = state["timing_tower"][0]
        ham = state["timing_tower"][1]
        assert ver["driver_code"] == "VER" and ver["position"] == 1
        assert ver["speed_kmh"] == 312.0 and ver["gear"] == 7 and ver["throttle_pct"] == 88.5
        assert ver["x"] == 123.5 and ver["y"] == -45.25
        assert ver["compound"] == "MEDIUM" and ver["stint"] == 1
        assert ham["driver_code"] == "HAM" and ham["interval_s"] == 1.234
        assert ham["gap_to_leader_s"] == 3.456 and ham["in_pit"] is True
        # Non-numeric interval values ("+1 LAP") are ignored rather than crashing encounter scoring.
        assert proc.drivers["#16"].get("interval_s") is None
        assert proc.drivers["#16"].get("gap_to_leader_s") is None
        assert state["active_encounters"] and state["active_encounters"][0]["attacker"] == "HAM"
        assert state["active_encounters"][0]["defender"] == "VER"
        assert state["race_control"][0]["message"] == "TRACK CLEAR"
    finally:
        sqlite.db_path.unlink(missing_ok=True)


def test_telemetry_placeholder_migrates_when_driver_metadata_arrives(fixed_clock, tmp_path) -> None:
    client = FakeOpenF1Client(latest=_session(), car_data=[{"driver_number": 44, "speed": 300, "n_gear": 7, "date": "2026-03-01T13:29:02Z"}])
    prov = OpenF1LiveProvider(session_key="latest", client=client)
    sqlite = SQLiteStore(tmp_path / "ops.db")
    try:
        proc = LiveStreamProcessor(prov, sqlite=sqlite)
        proc.process_events(prov.poll_events())
        assert "#44" in proc.drivers and proc.drivers["#44"]["speed_kmh"] == 300
        # Driver metadata becomes available later; subsequent events migrate the placeholder row.
        prov._driver_codes = {"44": "HAM"}
        events = [
            {"channel": "position", "event_ts": "2026-03-01T13:29:03Z", "seq": 50, "payload": {"driver_number": 44, "position": 3}}
        ]
        proc.process_events(events)
        assert "#44" not in proc.drivers
        assert proc.drivers["HAM"]["speed_kmh"] == 300
        assert proc.drivers["HAM"]["position"] == 3
    finally:
        sqlite.db_path.unlink(missing_ok=True)


def test_partial_channel_failure_degrades_but_keeps_working_channels(fixed_clock, tmp_path) -> None:
    client = FakeOpenF1Client(
        latest=_session(),
        position=[{"driver_number": 1, "position": 1, "date": "2026-03-01T13:29:00Z"}],
    )
    client.fail_on_poll["car_data"] = [_http_error(500)]
    prov = OpenF1LiveProvider(session_key="latest", client=client)
    sqlite = SQLiteStore(tmp_path / "ops.db")
    try:
        proc = LiveStreamProcessor(prov, sqlite=sqlite)
        state = proc.tick()
        health = state["provider_health"]
        assert health["connected"] is True
        assert health["degraded"] is True
        assert health["channel_errors"] == {"car_data": "HTTP 500"}
        assert health["error_kind"] is None and health["last_error"] is None
        assert state["connection_health"] == "DEGRADED"
        assert "car_data" in state["connection_reason"]
        assert state["timing_tower"][0]["driver_code"] == "#1"

        # Next cycle with car_data healthy clears degradation.
        client.rows["car_data"] = [
            {"driver_number": 1, "speed": 290, "n_gear": 6, "date": "2026-03-01T13:29:10Z"}
        ]
        state2 = proc.tick()
        assert state2["provider_health"]["degraded"] is False
        assert state2["provider_health"]["channel_errors"] == {}
        assert state2["timing_tower"][0]["speed_kmh"] == 290
    finally:
        sqlite.db_path.unlink(missing_ok=True)


def test_all_channels_failing_marks_disconnected_and_recovers(fixed_clock, tmp_path) -> None:
    client = FakeOpenF1Client(latest=_session(), position=[{"driver_number": 1, "position": 1, "date": "2026-03-01T13:29:00Z"}])
    for ch in ("position", "intervals", "race_control", "weather", "car_data", "location", "stints", "pit"):
        client.fail_on_poll[ch] = [_http_error(500)]
    prov = OpenF1LiveProvider(session_key="latest", client=client)
    sqlite = SQLiteStore(tmp_path / "ops.db")
    try:
        proc = LiveStreamProcessor(prov, sqlite=sqlite)
        state = proc.tick()
        health = state["provider_health"]
        assert health["connected"] is False
        assert health["error_kind"] == "provider_error"
        assert health["http_status"] == 500
        assert health["degraded"] is True
        assert set(health["channel_errors"]) == {"position", "intervals", "race_control", "weather", "car_data", "location", "stints", "pit"}
        assert state["connection_health"] == "DISCONNECTED"

        # Clear the exponential retry wall to simulate the next scheduled poll; provider recovers.
        prov._next_retry_wall = 0.0
        state2 = proc.tick()
        assert state2["provider_health"]["connected"] is True
        assert state2["provider_health"]["error_kind"] is None
        assert state2["connection_health"] == "HEALTHY"
        assert state2["timing_tower"][0]["position"] == 1
    finally:
        sqlite.db_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# Honest staleness reporting
# ---------------------------------------------------------------------------


def test_fresh_connection_without_events_is_awaiting_data_not_healthy(fixed_clock, tmp_path) -> None:
    client = FakeOpenF1Client(latest=_session())
    prov = OpenF1LiveProvider(session_key="latest", client=client)
    sqlite = SQLiteStore(tmp_path / "ops.db")
    try:
        proc = LiveStreamProcessor(prov, sqlite=sqlite)
        state = proc.tick()
        assert state["connection_health"] == "AWAITING_DATA"
        assert state["freshness_s"] is None
        assert state["staleness"] == {
            "freshness_s": None,
            "is_stale": False,
            "threshold_s": 15.0,
            "has_received_events": False,
        }
        assert "no telemetry events" in state["connection_reason"].lower()
        assert state["provider_health"]["connected"] is True
    finally:
        sqlite.db_path.unlink(missing_ok=True)


def test_events_age_into_stale_and_recover_with_new_data(fixed_clock, tmp_path) -> None:
    client = FakeOpenF1Client(
        latest=_session(),
        position=[{"driver_number": 1, "position": 1, "date": "2026-03-01T13:29:00Z"}],
    )
    prov = OpenF1LiveProvider(session_key="latest", client=client)
    sqlite = SQLiteStore(tmp_path / "ops.db")
    try:
        proc = LiveStreamProcessor(prov, sqlite=sqlite)
        fresh = proc.tick()
        assert fresh["connection_health"] == "HEALTHY"
        assert fresh["staleness"]["is_stale"] is False

        # Simulate 20s without any new events even though polling still succeeds.
        proc._last_event_wall = time.monotonic() - 20.0
        stale = proc.tick()
        assert stale["connection_health"] == "STALE"
        assert stale["staleness"]["is_stale"] is True
        assert stale["freshness_s"] >= 15.0
        assert "no new telemetry events" in stale["connection_reason"].lower()
        # Provider connection itself is still alive; only data is stale.
        assert stale["provider_health"]["connected"] is True

        client.rows["position"] = [{"driver_number": 1, "position": 1, "date": "2026-03-01T13:29:20Z"}]
        recovered = proc.tick()
        assert recovered["connection_health"] in ("HEALTHY", "DEGRADED_RECOVERED")
        assert recovered["freshness_s"] is not None and recovered["freshness_s"] < 5
        assert recovered["staleness"]["is_stale"] is False
    finally:
        sqlite.db_path.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# API endpoint lifecycle behavior
# ---------------------------------------------------------------------------


@pytest.fixture
def api(tmp_path, monkeypatch):
    sqlite = SQLiteStore(tmp_path / "live_ops.db")
    monkeypatch.setattr(deps, "_live_processor", None)
    monkeypatch.setattr(live, "get_sqlite", lambda: sqlite)
    app = FastAPI()
    app.include_router(live.router)
    with TestClient(app) as client:
        yield client, sqlite


def _use_provider(monkeypatch, prov):
    monkeypatch.setattr(live, "OpenF1LiveProvider", lambda session_key="latest": prov)


def test_connect_endpoint_rejects_inactive_session_and_preserves_existing_stream(api, monkeypatch, fixed_clock) -> None:
    client, _ = api
    sentinel = object()
    monkeypatch.setattr(deps, "_live_processor", sentinel)
    fake = FakeOpenF1Client(latest=_session(session_key=900, start=NOW - timedelta(hours=3), end=NOW - timedelta(hours=1)))
    _use_provider(monkeypatch, OpenF1LiveProvider(session_key="latest", client=fake))

    resp = client.post("/api/v1/live/openf1/connect?session_key=latest")
    assert resp.status_code == 409
    detail = resp.json()["detail"]
    assert detail["code"] == "openf1_session_inactive"
    assert detail["session_phase"] == "ENDED"
    assert "not currently live" in detail["message"]
    assert deps.get_live_processor() is sentinel
    assert fake.calls["close"] == 1


def test_connect_endpoint_reports_auth_and_provider_errors(api, monkeypatch, fixed_clock) -> None:
    client, _ = api
    sentinel = object()
    monkeypatch.setattr(deps, "_live_processor", sentinel)

    auth_fake = FakeOpenF1Client(latest=_session())
    auth_fake.fail_on_poll["position"] = [_http_error(403)]
    _use_provider(monkeypatch, OpenF1LiveProvider(session_key="latest", client=auth_fake))
    resp = client.post("/api/v1/live/openf1/connect?session_key=latest")
    assert resp.status_code == 502
    detail = resp.json()["detail"]
    assert detail["code"] == "openf1_auth"
    assert detail["error_kind"] == "auth" and detail["http_status"] == 403
    assert "OPENF1_API_KEY" in detail["message"]
    assert deps.get_live_processor() is sentinel

    rate_fake = FakeOpenF1Client(session_row=None)
    rate_fake.fail_on_poll["fetch_session"] = [_http_error(429)]
    _use_provider(monkeypatch, OpenF1LiveProvider(session_key="77", client=rate_fake))
    resp2 = client.post("/api/v1/live/openf1/connect?session_key=77")
    assert resp2.status_code == 503
    assert resp2.json()["detail"]["code"] == "openf1_rate_limit"
    assert deps.get_live_processor() is sentinel

    assert client.post("/api/v1/live/openf1/connect?session_key=abc").status_code == 422


def test_connect_endpoint_succeeds_for_live_session_and_serves_state(api, monkeypatch, fixed_clock) -> None:
    client, _ = api
    fake = FakeOpenF1Client(
        latest=_session(session_key=2026),
        drivers=[{"driver_number": 1, "name_acronym": "VER"}],
        position=[{"driver_number": 1, "position": 1, "date": "2026-03-01T13:29:00Z"}],
        intervals=[{"driver_number": 1, "interval": 0, "gap_to_leader": 0, "date": "2026-03-01T13:29:01Z"}],
    )
    _use_provider(monkeypatch, OpenF1LiveProvider(session_key="latest", client=fake))

    resp = client.post("/api/v1/live/openf1/connect?session_key=latest")
    assert resp.status_code == 200
    state = resp.json()
    assert state["mode"] == "LIVE_STREAM"
    assert state["connection_health"] == "HEALTHY"
    assert state["provider_health"]["session_phase"] == "LIVE"
    assert state["timing_tower"][0]["driver_code"] == "VER"
    assert deps.get_live_processor() is not None
    # State endpoint reads the connected processor without re-creating it.
    state_resp = client.get("/api/v1/live/state?tick=false")
    assert state_resp.status_code == 200
    assert state_resp.json()["mode"] == "LIVE_STREAM"
