from __future__ import annotations

import json

import duckdb
from fastapi.testclient import TestClient

from apex.api.workstation_main import app
from apex.config import settings
from apex.db.workstation_archive import telemetry_file


def test_workstation_partitions_are_scoped_and_preserve_sample_provenance(tmp_path, monkeypatch):
    root = tmp_path / "archive"
    root.mkdir()
    races = [
        {"season": 2024, "round_number": 1, "name": "Allowed fixture",
         "telemetry_sessions": ["R"], "registration": None},
        {"season": 2025, "round_number": 23, "name": "Sealed fixture",
         "telemetry_sessions": ["R"], "registration": None},
    ]
    (root / "manifest.json").write_text(json.dumps({"version": 1, "races": races}))
    path = telemetry_file(root, 2024, 1, "R")
    path.parent.mkdir(parents=True)
    with duckdb.connect(str(root / "workstation.duckdb")) as connection:
        connection.execute("""
            CREATE TABLE laps AS SELECT 2024 AS season, 1 AS round_number, 'R' AS session_code,
                'VER' AS driver_code, 10 AS lap_number, 'SOFT' AS compound, 7 AS tyre_life, 94000 AS lap_time_ms;
            CREATE TABLE telemetry(
                season INTEGER, round_number INTEGER, session_code VARCHAR, driver_code VARCHAR,
                lap_number INTEGER, session_time_s DOUBLE, distance_m DOUBLE, x DOUBLE, y DOUBLE,
                speed_kmh DOUBLE, throttle_pct DOUBLE, brake BOOLEAN, provenance_source VARCHAR
            );
            INSERT INTO telemetry VALUES
                (2024, 1, 'R', 'VER', 10, 1.1, 5, 0, 10, 100, 90, FALSE, 'car_pos'),
                (2024, 1, 'R', 'VER', 10, 1.9, 35, 3, 20, 130, 95, FALSE, 'interpolation'),
                (2024, 1, 'R', 'VER', 10, 5.1, 95, 6, 40, 150, 100, NULL, 'car_pos'),
                (2025, 23, 'R', 'VER', 10, 5.2, 98, 7, 45, 200, 100, FALSE, 'car_pos');
        """)
        connection.execute("COPY telemetry TO ? (FORMAT PARQUET)", [str(path)])
    monkeypatch.setattr(settings, "apex_workstation_dir", root)
    with TestClient(app) as client:
        base = "/api/v1/workstation/races"
        assert [race["name"] for race in client.get(base).json()["races"]] == ["Allowed fixture"]
        for endpoint in ("", "/laps", "/telemetry?laps=VER-10", "/replay?start_s=1"):
            assert client.get(base + "/2025/23" + endpoint).status_code == 404
        catalogue = client.get(base + "/2024/1/laps").json()
        assert catalogue["laps"][0]["samples"] == 3
        assert catalogue["bounds"]["end_s"] == 5.1
        result = client.get(base + "/2024/1/telemetry?laps=VER-10").json()
        rows = result["traces"][0]["rows"]
        assert len(rows) == 3 and rows[1][-1] == "interpolation" and rows[2][-2] is None
        assert client.get(base + "/2024/1/telemetry?laps=VER-10&laps=VER-10").status_code == 422
        frames = client.get(base + "/2024/1/replay?start_s=1&duration_s=6").json()["frames"]
        assert frames[0][0]["t"] == 1.9 and frames[0][0]["source"] == "interpolation"
        assert frames[1:4] == [[], [], []]
        assert frames[4][0]["t"] == 5.1


def test_workstation_reports_missing_archive_without_opening_live_store(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "apex_workstation_dir", tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/v1/workstation/races").status_code == 503
        assert client.get("/api/v1/predictive/backtest").status_code == 404
