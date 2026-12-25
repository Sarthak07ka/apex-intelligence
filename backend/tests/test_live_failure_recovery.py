import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from apex.api import deps
from apex.api.routers import live
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore

START = "/api/v1/live/emulator/start"
CONTROL = "/api/v1/live/emulator/control"
STATE = "/api/v1/live/state?tick=false"


@pytest.fixture
def client(tmp_path, monkeypatch):
    duck = DuckStore(tmp_path / "race.duckdb", tmp_path / "pq")
    sqlite = SQLiteStore(tmp_path / "ops.db")
    monkeypatch.setattr(deps, "_live_processor", None)
    monkeypatch.setattr(live, "get_duck", lambda: duck)
    monkeypatch.setattr(live, "get_sqlite", lambda: sqlite)
    duck.query("INSERT INTO races (season, round_number) VALUES (2024, 1), (2024, 2)")
    duck.query("""
        INSERT INTO laps (season, round_number, session_code, driver_code, lap_number,
                          position, lap_start_time_s, is_pit_in_lap, is_pit_out_lap)
        SELECT 2024, 1, 'R', 'VER', n, 1, (n - 1) * 90, NULL, NULL
        FROM range(1, 5) t(n)
    """)
    duck.query("""
        INSERT INTO laps (season, round_number, session_code, driver_code, lap_number)
        VALUES (2024, 4, 'R', 'VER', NULL), (2024, 4, 'R', '', 1)
    """)
    app = FastAPI()
    app.include_router(live.router)
    with TestClient(app) as api:
        response = api.post(START, json={"season": 2024, "round_number": 1})
        assert response.json()["timing_tower"][0]["lap_number"] == 1
        yield api


def test_missing_race_or_laps_preserves_stream(client):
    for race in (2, 3, 4):
        response = client.post(START, json={"season": 2024, "round_number": race})
        assert response.status_code == 404
        assert client.get(STATE).json()["session"]["round_number"] == 1


def test_invalid_controls_leave_playback_unchanged(client):
    before = client.get(STATE).json()["provider_health"]
    for body in (
        {"action": "pause", "speed_multiplier": 2},
        {"action": "set_speed"},
        {"action": "seek_lap"},
        {"action": "fault_inject"},
        {"action": "step", "step_seconds": None},
        {"action": "step", "lap_number": 3},
        {"action": "seek_lap", "lap_number": 5},
    ):
        assert client.post(CONTROL, json=body).status_code == 422, body
        assert client.get(STATE).json()["provider_health"] == before


def test_rewind_after_simulated_outage(client):
    def control(action, **kwargs):
        response = client.post(CONTROL, json={"action": action, **kwargs})
        assert response.status_code == 200
        return response.json()

    control("pause")
    assert control("step", step_seconds=230)["timing_tower"][0]["lap_number"] == 4
    assert control("fault_inject", outage_active=True)["connection_health"] == "DISCONNECTED"
    assert client.post(CONTROL, json={"action": "seek_lap", "lap_number": 1}).status_code == 409
    recovered = control("fault_inject", outage_active=False)
    assert recovered["connection_health"] == "HEALTHY"
    assert recovered["timing_tower"][0]["lap_number"] == 4
    rewind = control("seek_lap", lap_number=1)
    assert rewind["timing_tower"][0]["lap_number"] == 1
    assert rewind["provider_health"]["paused"]
    assert control("step", step_seconds=90)["timing_tower"][0]["lap_number"] == 2
