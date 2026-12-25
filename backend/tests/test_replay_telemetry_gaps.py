import pandas as pd
import pytest
from fastapi.testclient import TestClient

from apex.api import deps
from apex.api.main import app
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore


@pytest.fixture
def stores(tmp_path, monkeypatch):
    duck = DuckStore(tmp_path / "race.duckdb", tmp_path / "parquet")
    sql = SQLiteStore(tmp_path / "ops.db")
    monkeypatch.setattr(deps, "_duck", duck)
    monkeypatch.setattr(deps, "_sqlite", sql)
    return duck, sql


def trace(driver, times, distances):
    return pd.DataFrame(dict(
        driver_code=driver, lap_number=1, session_time_s=times, distance_m=distances,
        x=distances, y=0., speed_kmh=180., throttle_pct=80., brake=False, gear=4, rpm=10000.,
    ))


def test_replay_respects_gaps_and_window_edges(stores):
    duck, _ = stores
    duck.write_telemetry_parquet(2025, 1, "R", trace("VER", [0., 2., 6., 8.], [0., 100., 300., 400.]))
    client = TestClient(app)
    url = "/api/v1/races/2025/1/replay"
    frames = client.get(url, params=dict(start_s=0, end_s=8)).json()["frames"]
    assert frames[2]["cars"][0]["x"] == 100
    assert all(not f["cars"] for f in frames[3:6])
    edge = client.get(url, params=dict(start_s=1.5, end_s=2)).json()["frames"][0]
    assert edge["cars"][0]["x"] == 75


def test_compare_requires_reference_coverage(stores):
    duck, _ = stores
    duck.write_telemetry_parquet(2025, 1, "R", pd.concat([
        trace("VER", [0., 1., 9., 10.], [0., 50., 450., 500.]),
        trace("NOR", list(range(13)), list(range(0, 601, 50))),
    ]))
    series = TestClient(app).get(
        "/api/v1/races/2025/1/telemetry/compare",
        params=dict(drivers=["VER", "NOR"], lap_number=1),
    ).json()["series"]
    assert series["NOR"]["delta_to_ref_s"][0] == 0
    assert series["NOR"]["rel_time_s"][-1] == 12
    assert series["NOR"]["delta_to_ref_s"][-1] is None
    assert series["NOR"]["delta_to_ref_s"][100] is None
    assert series["VER"]["speed_kmh"][40] is None


def test_replay_keeps_positions_when_only_speed_is_missing(stores):
    duck, _ = stores
    data = trace("VER", [0., 1., 2., 3.], [0., 50., 100., 150.])
    data.loc[1:2, "speed_kmh"] = None
    duck.write_telemetry_parquet(2025, 1, "R", data)
    frames = TestClient(app).get("/api/v1/races/2025/1/replay?end_s=3").json()["frames"]
    assert [f["cars"][0]["spd"] for f in frames] == [180., None, None, 180.]
    assert frames[1]["cars"][0]["x"] == 50
