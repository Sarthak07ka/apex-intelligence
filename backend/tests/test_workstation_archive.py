from __future__ import annotations

import json

import duckdb
from fastapi.testclient import TestClient

from apex.api.workstation_main import app
from apex.config import ROOT_DIR, settings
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
                'VER' AS driver_code, 10 AS lap_number, 'SOFT' AS compound, 7 AS tyre_life,
                4200 AS lap_time_ms, 1.0 AS lap_start_time_s;
            CREATE TABLE telemetry(
                season INTEGER, round_number INTEGER, session_code VARCHAR, driver_code VARCHAR,
                lap_number INTEGER, session_time_s DOUBLE, distance_m DOUBLE, x DOUBLE, y DOUBLE,
                speed_kmh DOUBLE, throttle_pct DOUBLE, brake BOOLEAN, provenance_source VARCHAR
            );
            INSERT INTO telemetry VALUES
                (2024, 1, 'R', 'VER', 10, 1.1, 5, 0, 10, 100, 90, FALSE, 'car_pos'),
                (2024, 1, 'R', 'VER', 10, 1.9, 35, 3, 20, 130, 95, FALSE, 'interpolation'),
                (2024, 1, 'R', 'VER', 10, 5.1, 95, 6, 40, 150, 100, NULL, 'car_pos'),
                (2024, 1, 'R', 'VER', 10, 0.1, -10, 0, 0, 0, 0, NULL, 'car'),
                (2024, 1, 'R', 'VER', 10, 5.2, 100, 7, 41, 150, 100, NULL, 'car'),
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
        assert catalogue["bounds"]["end_s"] == 5.2
        result = client.get(base + "/2024/1/telemetry?laps=VER-10").json()
        rows = result["traces"][0]["rows"]
        assert len(rows) == 3 and rows[1][-1] == "interpolation" and rows[2][-2] is None
        assert client.get(base + "/2024/1/telemetry?laps=VER-10&laps=VER-10").status_code == 422
        frames = client.get(base + "/2024/1/replay?start_s=1&duration_s=6").json()["frames"]
        assert frames[0][0]["t"] == 1.9 and frames[0][0]["source"] == "interpolation"
        assert frames[1:4] == [[], [], []]
        assert frames[4][0]["t"] == 5.1
        assert client.get("/api/v1/workstation/coverage/evidence").status_code == 503


def test_workstation_reports_missing_archive_without_opening_live_store(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "apex_workstation_dir", tmp_path)
    with TestClient(app) as client:
        assert client.get("/api/v1/workstation/races").status_code == 503
        assert client.get("/api/v1/predictive/backtest").status_code == 404


def test_aggregate_evidence_has_explicit_development_scope_and_no_archive_dependency(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "apex_workstation_dir", tmp_path)
    monkeypatch.setattr(settings, "apex_registry_dir", ROOT_DIR / "registry")
    with TestClient(app) as client:
        predictions = client.get("/api/v1/workstation/prediction-evidence")
        science = client.get("/api/v1/workstation/scientific-evidence")
        prospective = client.get("/api/v1/workstation/prospective-readiness")
    assert predictions.status_code == science.status_code == prospective.status_code == 200
    assert prospective.json()["prospective_sample_count"] is None
    archived = predictions.json()
    assert set(archived["model_validation"]) == {"next_lap_time", "overtake_3laps", "top10_finish"}
    assert all(entry["test_races"] == 11 for entry in archived["model_validation"].values())
    research = science.json()
    assert research["scope"] == "Archived development research, 2022 through 2025 round 22"
    assert set(research) == {"generated_at_utc", "scope", "tyre_cliff", "vehicle_physics", "driver_constructor"}
    cliff = research["tyre_cliff"]
    assert cliff["decision"] == "REMAINS_RESEARCH_ONLY"
    assert cliff["benchmark"]["kalman_state_space_mae_s"] > cliff["benchmark"]["persistence_baseline_mae_s"]
    assert research["driver_constructor"]["independent_decision"] == "FAILED_VALIDATION"
    assert research["vehicle_physics"]["sample_lap"] == "2025_R01_BOR_L39"


def test_aggregate_evidence_fails_closed_on_relabelled_evaluation_scope(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "apex_registry_dir", tmp_path)
    (tmp_path / "backend_release_candidate.json").write_text(json.dumps({
        "validation_scope": "2026 protected scope", "model_validation": {},
    }))
    (tmp_path / "v4_1_v5_real_validation.json").write_text(json.dumps({
        "data_scope": "2026 protected scope", "v4_1_real_data": {}, "v5_real_data": {},
    }))
    with TestClient(app) as client:
        assert client.get("/api/v1/workstation/prediction-evidence").status_code == 503
        assert client.get("/api/v1/workstation/scientific-evidence").status_code == 503


def test_points_and_tyre_encounters_stay_within_race_manifest(tmp_path, monkeypatch):
    (tmp_path / "manifest.json").write_text(json.dumps({"version": 1, "races": [
        {"season": 2025, "round_number": 1, "telemetry_sessions": ["R"]},
        {"season": 2025, "round_number": 23, "telemetry_sessions": ["R"]},
    ]}))
    with duckdb.connect(str(tmp_path / "workstation.duckdb")) as connection:
        connection.execute("""
            CREATE TABLE races AS SELECT 2025 season, 1 AS round_number, 'Development' race_name
                UNION ALL SELECT 2025, 2, 'Not materialized in manifest'
                UNION ALL SELECT 2025, 23, 'Sealed test fixture';
            CREATE TABLE session_results AS SELECT 2025 season, round_number, 'R' session_code,
                'VER' driver_code, 'Driver' driver_name, 'Team' constructor_name, 25.0 points,
                1 AS position, 91000 AS q1_ms, NULL::DOUBLE AS q2_ms, 90000 AS q3_ms, 'timing fixture' AS source
                FROM races;
            INSERT INTO session_results SELECT season, round_number, 'Q', driver_code, driver_name,
                constructor_name, points, position, q1_ms, q2_ms, q3_ms, source FROM session_results;
            CREATE TABLE weather (season INT, round_number INT, session_code VARCHAR, event_time_s DOUBLE,
                air_temp_c DOUBLE, track_temp_c DOUBLE, humidity_pct DOUBLE, rainfall BOOL, source VARCHAR);
            INSERT INTO weather VALUES (2025, 1, 'R', 15, 26, NULL, 25, NULL, 'weather fixture'),
                (2025, 1, 'Q', 15, 40, 30, 86, TRUE, 'exclude non-race'),
                (2025, 23, 'R', 12, 40, 30, 86, TRUE, 'exclude sealed fixture');
            CREATE TABLE competitive_encounters AS SELECT 'TEST-' || i encounter_id, 2025 season,
                1 AS round_number, 'AAA' attacker, 'BBB' defender, 10 lap_start,
                'SUCCESSFUL_DEFENCE' event_class, 'SOFT' attacker_compound, 'HARD' defender_compound,
                2 attacker_tyre_age, 8 defender_tyre_age, i start_time_s FROM range(51) t(i);
            INSERT INTO competitive_encounters SELECT 'SEALED', 2025, 23, 'AAA', 'BBB', 10,
                'CONVERTED_PASS', 'SOFT', 'HARD', 2, 8, 0;
        """)
    monkeypatch.setattr(settings, "apex_workstation_dir", tmp_path)
    with TestClient(app) as client:
        base = "/api/v1/workstation"
        points = client.get(base + "/research/archived-points/2025").json()
        assert points["catalogued_rounds"] == 1
        assert [(row["round_number"], row["points"]) for row in points["rows"]] == [(1, 25.0)]
        rows = client.get(base + "/races/2025/1/tyre-encounters").json()["rows"]
        assert len(rows) == 51
        assert rows[49]["event_page"] == 0
        assert rows[50]["event_page"] == 50
        assert client.get(base + "/races/2025/23/tyre-encounters").status_code == 404
        q = client.get(base + "/races/2025/1/qualifying").json()
        assert len(q["rows"]) == 1 and q["rows"][0]["q2_ms"] is None and not q["telemetry_available"]
        conditions = client.get(base + "/races/2025/1/conditions").json()
        assert len(conditions["rows"]) == 1 and conditions["rows"][0]["rainfall"] is None
        for endpoint in ["qualifying", "conditions"]:
            assert client.get(f"{base}/races/2025/23/{endpoint}").status_code == 404


def test_origin_coverage_distinguishes_missing_origin_from_missing_encounters(tmp_path, monkeypatch):
    (tmp_path / "manifest.json").write_text(json.dumps({"version": 1, "races": [
        {"season": 2022, "round_number": 1, "name": "Observed", "registration": {"layout": "test"}},
        {"season": 2022, "round_number": 2, "name": "No detector coverage"},
    ]}))
    with duckdb.connect(str(tmp_path / "workstation.duckdb")) as connection:
        connection.execute("""
            CREATE TABLE competitive_encounters (season INT, round_number INT, origin_corner INT, event_class VARCHAR);
            INSERT INTO competitive_encounters VALUES (2022, 1, NULL, 'CONVERTED_PASS'),
                (2022, 1, NULL, 'SUCCESSFUL_DEFENCE'), (2022, 3, 1, 'CONVERTED_PASS'),
                (2025, 23, 3, 'CONVERTED_PASS');
        """)
    monkeypatch.setattr(settings, "apex_workstation_dir", tmp_path)
    with TestClient(app) as client:
        path = "/api/v1/workstation/research/origin-coverage"
        rows = client.get(path + "?season=2022").json()["races"]
        assert rows[0]["has_layout"]
        assert rows[0]["counts"]["with_origin"] == 0 and rows[0]["counts"]["encountered"] == 2
        assert rows[0]["counts"]["converted_with_origin"] == 0
        assert rows[0]["counts"]["defended_with_origin"] == 0
        assert rows[1]["counts"] is None
        assert len(rows) == 2
        assert client.get(path + "?season=2025").status_code == 422


def test_catalogue_rejects_duplicate_identity_and_reports_only_existing_files(tmp_path, monkeypatch):
    duckdb.connect(str(tmp_path / "workstation.duckdb")).close()
    manifest = tmp_path / "manifest.json"
    race = {"season": 2025, "round_number": 4, "telemetry_sessions": ["R"]}
    monkeypatch.setattr(settings, "apex_workstation_dir", tmp_path)
    with TestClient(app) as client:
        route = "/api/v1/workstation/races"
        manifest.write_text(json.dumps({"version": 1, "races": [race]}))
        assert client.get(route).json()["races"][0]["telemetry_sessions"] == []
        manifest.write_text(json.dumps({"version": 1, "races": [race, race]}))
        assert client.get(route).status_code == 503
        manifest.write_text("[]")
        assert client.get(route).status_code == 503


def test_corner_history_excludes_other_layouts_and_keeps_unmapped_counts(tmp_path, monkeypatch):
    def race(year, round_, layout):
        return {"season": year, "round_number": round_, "circuit_id": "example",
                "registration": {"layout": layout, "geometrySource": "fixture", "corners": [{"number": 8}]}}
    (tmp_path / "manifest.json").write_text(json.dumps({"version": 1, "races": [
        race(2024, 1, "A"), race(2025, 1, "A"), race(2023, 1, "B"), race(2025, 23, "A"),
    ]}))
    with duckdb.connect(str(tmp_path / "workstation.duckdb")) as db:
        db.execute("""CREATE TABLE overtakes (season INT, round_number INT, completion_corner INT, is_genuine_on_track BOOL);
        INSERT INTO overtakes VALUES (2024,1,8,true), (2024,1,NULL,true), (2025,1,9,true),
            (2025,1,8,false), (2023,1,8,true), (2025,23,8,true);""")
    monkeypatch.setattr(settings, "apex_workstation_dir", tmp_path)
    with TestClient(app) as client:
        base = "/api/v1/workstation/races/2025/1/corner-history"
        rows = client.get(base + "?corner=8").json()["races"]
        assert [(r["season"], r["detected"], r["mapped"], r["at_turn"]) for r in rows] == [
            (2024, 2, 1, 1), (2025, 1, 1, 0)]
        assert client.get(base + "?corner=7").json()["races"] == []
