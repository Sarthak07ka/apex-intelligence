from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from apex.api import deps
from apex.api.main import app
from apex.db.duck_store import DuckStore


def _insert_race(duck: DuckStore, season: int, round_number: int, name: str = "Test Grand Prix") -> None:
    duck.query(
        """
        INSERT INTO races (season, round_number, race_name, circuit_id, circuit_name, country, locality, race_date, status)
        VALUES (?, ?, ?, 'test_circuit', 'Test Circuit', 'Testland', 'Testville', '2025-03-02', 'COMPLETED')
        """,
        [season, round_number, name],
    )


def _insert_lap(
    duck: DuckStore,
    season: int,
    round_number: int,
    driver: str,
    lap: int,
    *,
    start: float | None,
    lap_time_ms: float | None = 90000.0,
    position: int = 1,
    compound: str = "MEDIUM",
    tyre_life: int = 1,
    stint: int = 1,
    pit_in: bool = False,
    pit_out: bool = False,
    pit_duration_ms: float | None = None,
) -> None:
    duck.query(
        """
        INSERT INTO laps (season, round_number, session_code, driver_code, driver_number,
                          constructor_id, lap_number, position, lap_time_ms, compound, tyre_life,
                          stint, is_pit_in_lap, is_pit_out_lap, pit_duration_ms, lap_start_time_s)
        VALUES (?, ?, 'R', ?, 1, 'test_team', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        [
            season,
            round_number,
            driver,
            lap,
            position,
            lap_time_ms,
            compound,
            tyre_life,
            stint,
            pit_in,
            pit_out,
            pit_duration_ms,
            start,
        ],
    )


@pytest.fixture
def seeded_duck(tmp_path, monkeypatch):
    duck = DuckStore(tmp_path / "race.duckdb", tmp_path / "pq")
    monkeypatch.setattr(deps, "_duck", duck)
    _insert_race(duck, 2025, 1)

    # VER: recorded pit stop with comparable duration on lap 2 (in-lap).
    _insert_lap(duck, 2025, 1, "VER", 1, start=100.0, compound="SOFT", tyre_life=1, stint=1)
    _insert_lap(
        duck, 2025, 1, "VER", 2, start=190.0, lap_time_ms=92000.0, compound="SOFT",
        tyre_life=2, stint=1, pit_in=True, pit_duration_ms=24000.0,
    )
    _insert_lap(
        duck, 2025, 1, "VER", 3, start=282.0, lap_time_ms=88000.0, compound="HARD",
        tyre_life=1, stint=2, pit_out=True,
    )

    # NOR: recorded pit lap whose duration is missing from the archive.
    _insert_lap(duck, 2025, 1, "NOR", 1, start=100.0, compound="MEDIUM", tyre_life=1, stint=1, position=2)
    _insert_lap(
        duck, 2025, 1, "NOR", 2, start=191.0, compound="MEDIUM", tyre_life=2, stint=1,
        position=2, pit_in=True, pit_duration_ms=None,
    )
    _insert_lap(
        duck, 2025, 1, "NOR", 3, start=281.0, compound="HARD", tyre_life=1, stint=2,
        position=2, pit_out=True,
    )

    # PIA: ambiguous lap-1 pit flag without a duration must not become a key moment.
    _insert_lap(
        duck, 2025, 1, "PIA", 1, start=100.0, compound="MEDIUM", tyre_life=1, stint=1,
        pit_in=True, pit_duration_ms=None, position=3,
    )

    # LEC: pit duration includes a race stoppage and is excluded as non-comparable.
    _insert_lap(duck, 2025, 1, "LEC", 3, start=300.0, compound="HARD", tyre_life=9, stint=2, pit_in=True, pit_duration_ms=2_400_000.0, position=4)
    _insert_lap(duck, 2025, 1, "LEC", 4, start=390.0, compound="HARD", tyre_life=1, stint=3, pit_out=True, position=4)

    duck.query(
        """
        INSERT INTO overtakes (overtake_id, season, round_number, lap_number, event_time_s,
                               attacker, defender, new_position, event_class, is_genuine_on_track,
                               confidence, attacker_compound, defender_compound, tyre_age_delta, drs_or_assist)
        VALUES
          ('OVT-2025-01-L2-VER-NOR', 2025, 1, 2, 250.0, 'VER', 'NOR', 1, 'GENUINE_ON_TRACK', TRUE, 0.82, 'SOFT', 'HARD', -3, TRUE),
          ('OVT-2025-01-L2-NOR-PIA', 2025, 1, 2, 260.0, 'NOR', 'PIA', 2, 'PIT_CYCLE', FALSE, 0.40, 'HARD', 'MEDIUM', 5, FALSE),
          ('OVT-2025-01-L3-PIA-LEC', 2025, 1, 3, NULL, 'PIA', 'LEC', 3, 'GENUINE_ON_TRACK', TRUE, 0.70, 'HARD', 'HARD', 0, FALSE)
        """
    )
    duck.query(
        """
        INSERT INTO race_control (season, round_number, session_code, event_time_s, lap_number, category, flag, scope, message, source)
        VALUES
          (2025, 1, 'R', -300.0, 1, 'Flag', 'GREEN', 'Track', 'GREEN LIGHT - PIT EXIT OPEN', 'test'),
          (2025, 1, 'R', 252.0, 2, 'Other', NULL, NULL, 'CAR 1 (VER) OFF TRACK AND CONTINUED AT TURN 4', 'test'),
          (2025, 1, 'R', 270.0, 2, 'Flag', 'YELLOW', 'Track', 'YELLOW IN TRACK SECTOR 2', 'test'),
          (2025, 1, 'R', 275.0, 2, 'Flag', 'BLUE', 'Driver', 'WAVED BLUE FLAG FOR CAR 3', 'test'),
          (2025, 1, 'R', 276.0, 2, 'Flag', 'CLEAR', 'Track', 'CLEAR IN TRACK SECTOR 2', 'test'),
          (2025, 1, 'R', 400.0, 4, 'SafetyCar', NULL, NULL, 'SAFETY CAR DEPLOYED', 'test'),
          (2025, 1, 'R', 405.0, 4, 'CarEvent', NULL, NULL, 'CAR 4 (LEC) STOPPED ON TRACK', 'test')
        """
    )
    return duck


def _get(duck, season=2025, round_number=1, **params):
    deps._duck = duck
    with TestClient(app) as client:
        return client.get(f"/api/v1/races/{season}/{round_number}/key-moments", params=params)


def test_key_moments_route_returns_recorded_overtakes_pits_and_flags(seeded_duck):
    resp = _get(seeded_duck)
    assert resp.status_code == 200
    payload = resp.json()

    moments = payload["moments"]
    assert [m["kind"] for m in moments] == ["overtake", "pit", "flag", "pit", "pit", "safety_car"]
    assert payload["counts"]["total"] == 6
    assert payload["counts"]["overtakes"] == 1
    assert payload["counts"]["pit_stops"] == 3
    assert payload["counts"]["flags"] == 1
    assert payload["counts"]["safety_car"] == 1
    assert payload["counts"]["excluded_non_genuine_overtakes"] == 1
    assert payload["counts"]["excluded_overtakes_without_time"] == 1
    assert payload["counts"]["excluded_ambiguous_lap1_pits"] == 1
    assert payload["counts"]["excluded_pre_race_race_control"] == 1
    # Non-key race-control rows (incident note "Other", BLUE, CLEAR, CarEvent) are routine
    # for the rail; they remain eligible as observed context. The pre-race GREEN is separate.
    assert payload["counts"]["excluded_routine_race_control"] == 4
    assert payload["replay_available"] is True
    assert payload["min_time_s"] == 100.0
    assert payload["max_time_s"] == 480.0

    # Genuine overtake facts, no invented cause, observed context only.
    overtake = moments[0]
    assert overtake["title"] == "VER passes NOR for P1"
    assert overtake["lap_number"] == 2
    assert overtake["event_time_s"] == 250.0
    assert overtake["facts"]["attacker_compound"] == "SOFT"
    assert overtake["facts"]["defender_compound"] == "HARD"
    assert overtake["facts"]["drs_or_assist"] is True
    assert overtake["motive"]["label"] == "Unknown"
    assert overtake["motive"]["inferred"] is False
    assert overtake["seekable"] is True and overtake["seek_time_s"] == 250.0
    ctx_msgs = [c["message"] for c in overtake["context"]["race_control"]]
    assert ctx_msgs == [
        "CAR 1 (VER) OFF TRACK AND CONTINUED AT TURN 4",
        "YELLOW IN TRACK SECTOR 2",
    ]
    assert all(c["flag"] not in {"BLUE", "CLEAR"} for c in overtake["context"]["race_control"])


def test_key_moments_pit_facts_use_real_lap_compounds_and_duration(seeded_duck):
    payload = _get(seeded_duck).json()
    pits = {m["driver_code"]: m for m in payload["moments"] if m["kind"] == "pit"}

    ver = pits["VER"]
    assert ver["lap_number"] == 2
    assert ver["event_time_s"] == 258.0  # 282s in-lap end - 24s recorded pit duration
    assert ver["facts"]["compound"] == "SOFT"
    assert ver["facts"]["compound_after"] == "HARD"
    assert ver["facts"]["duration_s"] == 24.0
    assert ver["facts"]["duration_status"] == "observed"
    assert ver["facts"]["tyre_age_laps"] == 2
    assert ver["facts"]["stint"] == 1
    assert ver["facts"]["event_time_basis"] == "in_lap_end_minus_recorded_pit_duration"
    assert ver["motive"] == {
        "label": "Unknown",
        "status": "unknown",
        "inferred": False,
        "note": "Pit-in lap is recorded; the reason for stopping (strategy, damage, penalty, etc.) is not recorded and is not inferred.",
    }
    assert [c["message"] for c in ver["context"]["race_control"]] == [
        "CAR 1 (VER) OFF TRACK AND CONTINUED AT TURN 4",
        "YELLOW IN TRACK SECTOR 2",
    ]

    nor = pits["NOR"]
    assert nor["event_time_s"] == 281.0  # falls back to the recorded in-lap end
    assert nor["facts"]["duration_s"] is None
    assert nor["facts"]["duration_status"] == "not_recorded"
    assert nor["facts"]["compound"] == "MEDIUM"
    assert nor["facts"]["compound_after"] == "HARD"
    assert nor["facts"]["event_time_basis"] == "in_lap_end"
    assert "pit duration not recorded" in nor["summary"]

    lec = pits["LEC"]
    assert lec["event_time_s"] == 390.0
    assert lec["facts"]["duration_s"] is None
    assert lec["facts"]["duration_status"] == "excluded_outlier"
    assert lec["facts"]["pit_duration_ms"] == 2_400_000.0
    assert "excluded as non-comparable" in lec["summary"]

    # NOR's 281s pit has the two race-control notes within 60s; routine BLUE/CLEAR are omitted.
    assert [c["message"] for c in nor["context"]["race_control"]] == [
        "CAR 1 (VER) OFF TRACK AND CONTINUED AT TURN 4",
        "YELLOW IN TRACK SECTOR 2",
    ]


def test_key_moments_flags_and_safety_car_keep_observed_context(seeded_duck):
    payload = _get(seeded_duck).json()
    yellow = next(m for m in payload["moments"] if m["kind"] == "flag")
    assert yellow["title"] == "Yellow flag"
    assert yellow["facts"]["flag"] == "YELLOW"
    assert yellow["summary"] == "Lap 2: YELLOW IN TRACK SECTOR 2."
    assert yellow["motive"]["label"] == "Unknown" and yellow["motive"]["inferred"] is False
    # Its own row is not repeated as context; nearby incident note is kept.
    assert [c["message"] for c in yellow["context"]["race_control"]] == [
        "CAR 1 (VER) OFF TRACK AND CONTINUED AT TURN 4"
    ]

    safety_car = next(m for m in payload["moments"] if m["kind"] == "safety_car")
    assert safety_car["title"] == "SAFETY CAR DEPLOYED"
    assert safety_car["lap_number"] == 4
    assert safety_car["seekable"] is True and safety_car["seek_time_s"] == 400.0
    assert [c["message"] for c in safety_car["context"]["race_control"]] == [
        "CAR 4 (LEC) STOPPED ON TRACK"
    ]
    assert safety_car["context"]["race_control"][0]["relation"] == "after"
    assert safety_car["motive"]["inferred"] is False


def test_key_moments_context_window_and_limit_are_respected(seeded_duck):
    payload = _get(seeded_duck, context_window_s=10.0, max_context=1).json()
    overtake = payload["moments"][0]
    assert overtake["context"]["window_s"] == 10.0
    # Only the 252s message is within +/-10s of the 250s pass.
    assert [c["message"] for c in overtake["context"]["race_control"]] == [
        "CAR 1 (VER) OFF TRACK AND CONTINUED AT TURN 4"
    ]
    assert overtake["context"]["omitted_count"] == 0


def test_key_moments_without_laps_are_listed_but_not_seekable(tmp_path, monkeypatch):
    duck = DuckStore(tmp_path / "race.duckdb", tmp_path / "pq")
    monkeypatch.setattr(deps, "_duck", duck)
    _insert_race(duck, 2025, 9)
    duck.query(
        """
        INSERT INTO race_control (season, round_number, session_code, event_time_s, lap_number, category, flag, scope, message)
        VALUES (2025, 9, 'R', 120.0, 1, 'Flag', 'RED', 'Track', 'RED FLAG')
        """
    )
    payload = _get(duck, season=2025, round_number=9).json()
    assert payload["replay_available"] is False
    assert payload["min_time_s"] is None
    assert len(payload["moments"]) == 1
    moment = payload["moments"][0]
    assert moment["kind"] == "flag"
    assert moment["seekable"] is False
    assert moment["seek_time_s"] is None
    assert moment["context"]["race_control"] == []


def test_key_moments_unknown_race_returns_404(seeded_duck):
    deps._duck = seeded_duck
    with TestClient(app) as client:
        resp = client.get("/api/v1/races/2025/30/key-moments")
    assert resp.status_code == 404
