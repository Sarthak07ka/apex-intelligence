from __future__ import annotations

import json
import math
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List

import httpx
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from apex.acquisition.jolpica_client import JolpicaClient
from apex.acquisition.manifest import RetryPolicy
from apex.acquisition.openf1_client import OpenF1Client
from apex.api import deps, main
from apex.api.routers import core, predictive_research
from apex.config import ROOT_DIR, Settings
from apex.contracts import PredictionEnvelope, PredictiveIntelligenceContract
from apex.db.duck_store import DuckStore, validate_session_code
from apex.db.sqlite_store import SQLiteStore
from apex.live import providers as live_providers
from apex.live.emulator import HistoricalStreamEmulator, MAX_SIM_ADVANCE_PER_POLL_S
from apex.live.providers import LiveStreamProvider, OpenF1LiveProvider
from apex.live.stream_processor import LiveStreamProcessor
from apex.live.weekend_detector import WeekendDetector
from apex.processing.key_moments import KeyMomentsEngine
from apex.processing.reconstruction import RaceReconstructionEngine
from apex.processing.reliability import ReliabilityIntelligenceEngine
from apex.processing.telemetry import TelemetryEngine
from apex.research.copilot import ResearchCopilotEngine


# ---------------------------------------------------------------------------
# B01: Path traversal via session_code
# ---------------------------------------------------------------------------


@pytest.mark.parametrize("bad_code", ["../secret", "../../etc/passwd", "R/..", "r", "FP123", "R;DROP", "", "R\x00"])
def test_b01_duck_store_rejects_invalid_session_code(tmp_path: Path, bad_code: str) -> None:
    duck = DuckStore(tmp_path / "a.duckdb", tmp_path / "pq")
    with pytest.raises(ValueError):
        validate_session_code(bad_code)
    with pytest.raises(ValueError):
        duck.telemetry_path(2024, 1, bad_code)
    with pytest.raises(ValueError):
        duck.query_telemetry_parquet(2024, 1, bad_code)
    with pytest.raises(ValueError):
        duck.write_telemetry_parquet(2024, 1, bad_code, pd.DataFrame({"x": [1]}))


@pytest.mark.parametrize("good_code", ["R", "Q", "S", "SQ", "FP1", "FP2", "FP3"])
def test_b01_duck_store_allows_valid_session_codes(tmp_path: Path, good_code: str) -> None:
    duck = DuckStore(tmp_path / "a.duckdb", tmp_path / "pq")
    p = duck.telemetry_path(2024, 1, good_code)
    root = (tmp_path / "pq" / "telemetry").resolve()
    assert p.resolve().is_relative_to(root)


def test_b01_routes_and_engines_reject_traversal(tmp_path: Path, monkeypatch) -> None:
    duck = DuckStore(tmp_path / "a.duckdb", tmp_path / "pq")
    sqlite = SQLiteStore(tmp_path / "ops.db")
    monkeypatch.setattr(core, "get_duck", lambda: duck)
    monkeypatch.setattr(core, "get_sqlite", lambda: sqlite)

    with pytest.raises(ValueError):
        TelemetryEngine(sqlite, duck).compare_lap_telemetry(2024, 1, ["VER"], session_code="../x")
    with pytest.raises(ValueError):
        KeyMomentsEngine(duck).get_key_moments(2024, 1, session_code="../x")
    with pytest.raises(ValueError):
        RaceReconstructionEngine(sqlite, duck).get_snapshot_at_time(2024, 1, 10.0, session_code="../x")

    with TestClient(main.app) as client:
        assert client.get("/api/v1/races/2024/1/key-moments?session_code=../x").status_code == 422
        assert client.get("/api/v1/races/2024/1/telemetry/compare?drivers=VER&session_code=../x").status_code == 422
        assert client.get("/api/v1/races/2024/1/key-moments?session_code=bad").status_code == 422


# ---------------------------------------------------------------------------
# B02 & B04: Non-finite JSON 422s, generic 500 handler, typed Copilot context
# ---------------------------------------------------------------------------


def test_b02_non_finite_json_and_query_params_return_422(tmp_path: Path, monkeypatch) -> None:
    duck = DuckStore(tmp_path / "a.duckdb", tmp_path / "pq")
    sqlite = SQLiteStore(tmp_path / "ops.db")
    monkeypatch.setattr(core, "get_duck", lambda: duck)
    monkeypatch.setattr(core, "get_sqlite", lambda: sqlite)

    with TestClient(main.app) as client:
        for raw_body in (
            '{"season":2024,"round_number":1,"driver_code":"VER","deg_multiplier":NaN}',
            '{"season":2024,"round_number":1,"driver_code":"VER","deg_multiplier":Infinity}',
            '{"season":2024,"round_number":1,"driver_code":"VER","deg_multiplier":-Infinity}',
            '{"season":2024,"round_number":1,"driver_code":"VER","deg_multiplier":1e309}',
        ):
            resp = client.post(
                "/api/v1/strategy/simulate",
                content=raw_body,
                headers={"Content-Type": "application/json"},
            )
            assert resp.status_code == 422, raw_body

        # Non-finite query parameters must return valid JSON 422 (never 500)
        for url in (
            "/api/v1/races/2024/1/snapshot?t_s=nan",
            "/api/v1/races/2024/1/snapshot?t_s=inf",
            "/api/v1/races/2024/1/replay?start_s=1e309&end_s=300",
            "/api/v1/telemetry/counterfactual?start_fraction=nan&end_fraction=0.5",
        ):
            resp = client.get(url)
            assert resp.status_code == 422, url
            # Ensure response body itself is strictly RFC 8259 JSON parseable
            json.dumps(resp.json(), allow_nan=False)


def test_b02_global_500_handler_hides_internal_details(monkeypatch) -> None:
    def boom(*args, **kwargs):
        raise RuntimeError("SELECT secret_token FROM internal_table -- leak")

    monkeypatch.setattr(core, "get_duck", boom)
    with TestClient(main.app, raise_server_exceptions=False) as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 500
        body = resp.json()
        assert body == {
            "error": "internal_server_error",
            "detail": "An unexpected internal error occurred.",
        }
        assert "secret_token" not in resp.text
        assert "SELECT" not in resp.text


def test_b04_copilot_context_validation_and_fixes(tmp_path: Path, monkeypatch) -> None:
    duck = DuckStore(tmp_path / "a.duckdb", tmp_path / "pq")
    sqlite = SQLiteStore(tmp_path / "ops.db")
    monkeypatch.setattr(predictive_research, "get_duck", lambda: duck)
    monkeypatch.setattr(predictive_research, "get_sqlite", lambda: sqlite)

    duck.upsert_df(
        "session_results",
        pd.DataFrame(
            [
                {
                    "season": 2024,
                    "round_number": 1,
                    "session_code": "R",
                    "driver_code": "VER",
                    "driver_number": 1,
                    "driver_name": "Max Verstappen",
                    "constructor_id": "red_bull",
                    "constructor_name": "Red Bull",
                    "grid_position": 1,
                    "position": 1,
                    "status": "Finished",
                    "points": 25.0,
                    "laps_completed": 57,
                    "time_text": "1:30:00",
                    "q1_ms": None,
                    "q2_ms": None,
                    "q3_ms": None,
                    "fastest_lap_rank": 1,
                    "source": "test",
                },
                {
                    "season": 2024,
                    "round_number": 1,
                    "session_code": "R",
                    "driver_code": "HAM",
                    "driver_number": 44,
                    "driver_name": "Lewis Hamilton",
                    "constructor_id": "rb",
                    "constructor_name": "RB",
                    "grid_position": 5,
                    "position": 5,
                    "status": "Finished",
                    "points": 10.0,
                    "laps_completed": 57,
                    "time_text": "1:30:30",
                    "q1_ms": None,
                    "q2_ms": None,
                    "q3_ms": None,
                    "fastest_lap_rank": 5,
                    "source": "test",
                },
            ]
        ),
    )
    # 10 overtakes for VER so LIMIT 8 must NOT be reported as total! Also test null tyre_age_delta.
    ov_rows = []
    for i in range(10):
        ov_rows.append(
            {
                "overtake_id": f"OV-{i}",
                "encounter_id": f"ENC-{i}",
                "season": 2024,
                "round_number": 1,
                "circuit_id": "bahrain",
                "lap_number": i + 2,
                "event_time_s": float(100 + i * 20),
                "attacker": "VER",
                "defender": "HAM",
                "attacker_constructor": "red_bull",
                "defender_constructor": "rb",
                "new_position": 1,
                "event_class": "ON_TRACK",
                "is_genuine_on_track": True,
                "confidence": 0.9 if i > 0 else None,
                "origin_corner": 1,
                "completion_corner": 4,
                "track_distance_m": 1000.0,
                "speed_delta_kmh": 12.0,
                "closing_rate_sps": 0.5,
                "attacker_compound": "SOFT",
                "defender_compound": "MEDIUM",
                "tyre_age_delta": None if i == 0 else -2,
                "drs_or_assist": True,
                "autopsy_json": "{}",
            }
        )
    duck.upsert_df("overtakes", pd.DataFrame(ov_rows))

    # Validation checks on CopilotRequest.context
    with TestClient(main.app) as client:
        bad = client.post(
            "/api/v1/research/copilot",
            json={"question": "How did VER defend?", "context": {"season": 99999999999999999999}},
        )
        assert bad.status_code == 422
        bad_drv = client.post(
            "/api/v1/research/copilot",
            json={"question": "How did VER defend?", "context": {"driver_code": "12345"}},
        )
        assert bad_drv.status_code == 422
        ok = client.post(
            "/api/v1/research/copilot",
            json={"question": "How did VER overtake?", "context": {"season": 2024, "extra_ignored": 123}},
        )
        assert ok.status_code == 200
        ans = ok.json()["answer"]
        assert "Found 10 classified position-exchange events (10 genuine on-track)" in ans
        assert "Defended 0/0 encounters; converted 0/0 attacks." in ans

    # Regex word-boundary check: "verb" must NOT match constructor "rb"
    # Seed 3 other constructors with more points so "rb" is not in the default top-3 fallback
    extra_results = []
    for cid, cname, pts in (("ferrari", "Ferrari", 18.0), ("mclaren", "McLaren", 15.0), ("mercedes", "Mercedes", 12.0)):
        extra_results.append(
            {
                "season": 2024,
                "round_number": 1,
                "session_code": "R",
                "driver_code": cid[:3].upper(),
                "driver_number": 10 + len(extra_results),
                "driver_name": cname,
                "constructor_id": cid,
                "constructor_name": cname,
                "grid_position": 2,
                "position": 2 + len(extra_results),
                "status": "Finished",
                "points": pts,
                "laps_completed": 57,
                "time_text": "1:30:10",
                "q1_ms": None,
                "q2_ms": None,
                "q3_ms": None,
                "fastest_lap_rank": 3,
                "source": "test",
            }
        )
    duck.upsert_df("session_results", pd.DataFrame(extra_results))

    cp = ResearchCopilotEngine(sqlite, duck)
    res_unmatched = cp.ask("What team strategy verb is used?")
    assert not any(c["id"] == "rb" for c in res_unmatched["citations"])
    res_matched = cp.ask("What team strategy weakness does RB have?")
    assert any(c["id"] == "rb" for c in res_matched["citations"])


# ---------------------------------------------------------------------------
# B03: Unbounded int / non-finite float params -> 422
# ---------------------------------------------------------------------------


def test_b03_unbounded_ints_and_non_finite_floats_rejected(tmp_path: Path, monkeypatch) -> None:
    duck = DuckStore(tmp_path / "a.duckdb", tmp_path / "pq")
    sqlite = SQLiteStore(tmp_path / "ops.db")
    monkeypatch.setattr(core, "get_duck", lambda: duck)
    monkeypatch.setattr(core, "get_sqlite", lambda: sqlite)
    monkeypatch.setattr(predictive_research, "get_duck", lambda: duck)
    monkeypatch.setattr(predictive_research, "get_sqlite", lambda: sqlite)

    huge = 2**63
    with TestClient(main.app) as client:
        for url in (
            f"/api/v1/observatory/coverage?season={huge}",
            f"/api/v1/overview?season={huge}",
            f"/api/v1/races?season={huge}",
            f"/api/v1/races/{huge}/1",
            "/api/v1/races/2024/99/laps",
            "/api/v1/circuits/silverstone/corners/99",
            f"/api/v1/overtakes?season={huge}",
            f"/api/v1/encounters?round_number=99",
            f"/api/v1/incidents?season={huge}",
            f"/api/v1/drivers?season={huge}",
            f"/api/v1/constructors?season={huge}",
            f"/api/v1/constructors/reliability?season={huge}",
            f"/api/v1/predictive/backtest?season={huge}&round_number=1",
            "/api/v1/races/2024/1/replay?start_s=200&end_s=100",
        ):
            assert client.get(url).status_code == 422, url

    recon = RaceReconstructionEngine(sqlite, duck)
    with pytest.raises(ValueError):
        recon.get_snapshot_at_time(2024, 1, float("nan"))
    with pytest.raises(ValueError):
        recon.get_replay_keyframes(2024, 1, 0.0, float("inf"), 1.0)
    with pytest.raises(ValueError):
        recon.get_replay_keyframes(2024, 1, 10.0, 5.0, 1.0)


# ---------------------------------------------------------------------------
# B05: Concurrent SHA-256 hash-chain integrity
# ---------------------------------------------------------------------------


def test_b05_concurrent_hash_chain_writes_never_fork(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "chain.db")
    n_writes = 32

    def write_one(i: int) -> None:
        sqlite.record_prospective_forecast(
            {
                "forecast_id": f"FC-{i:03d}",
                "mode": "EMULATOR",
                "model_id": "m1",
                "season": 2024,
                "round_number": 1,
                "session_code": "R",
                "prediction_ts": f"2024-03-02T15:00:{i:02d}Z",
                "lap_number": i + 1,
                "horizon": "3_LAPS",
                "subject_key": "VER>HAM",
                "predicted_prob": 0.5,
                "features": {"i": i},
            }
        )

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(write_one, range(n_writes)))

    res = sqlite.verify_forecast_hash_chain()
    assert res["valid"] is True
    assert res["verified_count"] == n_writes
    with sqlite.connection() as conn:
        dups = conn.execute(
            "SELECT prev_hash, COUNT(*) AS c FROM prospective_forecasts GROUP BY prev_hash HAVING c > 1"
        ).fetchall()
        assert dups == []


# ---------------------------------------------------------------------------
# B06, B08, B09, B10, B11: Live & Emulator stability + B19 Jolpica
# ---------------------------------------------------------------------------


class _ClosableProvider(LiveStreamProvider):
    provider_name = "closable"
    is_emulated = False

    def __init__(self, delay_s: float = 0.0) -> None:
        self.closed = False
        self.poll_calls = 0
        self.delay_s = delay_s
        self._lock = threading.Lock()

    def get_session_metadata(self) -> Dict[str, Any]:
        return {"season": 2026, "round_number": 1}

    def poll_events(self) -> List[Dict[str, Any]]:
        with self._lock:
            self.poll_calls += 1
        if self.delay_s > 0:
            time.sleep(self.delay_s)
        return []

    def health(self) -> Dict[str, Any]:
        return {"provider": self.provider_name, "connected": True}

    def close(self) -> None:
        self.closed = True


def test_b06_set_live_processor_closes_previous_outside_lock(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    p1 = _ClosableProvider()
    p2 = _ClosableProvider()
    proc1 = LiveStreamProcessor(p1, sqlite)
    proc2 = LiveStreamProcessor(p2, sqlite)

    deps.set_live_processor(None)
    deps.set_live_processor(proc1)
    assert not p1.closed
    deps.set_live_processor(proc2)
    assert p1.closed is True
    assert not p2.closed
    deps.set_live_processor(None)
    assert p2.closed is True


def test_b08_tick_coalesces_concurrent_polls_and_respects_cooldown(tmp_path: Path) -> None:
    sqlite = SQLiteStore(tmp_path / "ops.db")
    prov = _ClosableProvider(delay_s=0.15)
    proc = LiveStreamProcessor(prov, sqlite, min_poll_interval_s=2.0)

    def call_tick(_: int) -> Dict[str, Any]:
        return proc.tick()

    with ThreadPoolExecutor(max_workers=12) as pool:
        results = list(pool.map(call_tick, range(12)))
    assert len(results) == 12
    assert prov.poll_calls == 1
    # Immediate follow-up within cooldown returns cached snapshot without re-polling
    proc.tick()
    assert prov.poll_calls == 1


def test_b09_provider_never_caches_empty_metadata_and_throttles_latest(monkeypatch) -> None:
    now = datetime(2026, 3, 1, 13, 30, 0, tzinfo=timezone.utc)
    clock = {"now": now}
    monkeypatch.setattr(live_providers, "_utc_now", lambda: clock["now"])

    class _Client:
        api_key = None

        def __init__(self) -> None:
            self.meta_calls = 0
            self.pos_calls = 0
            self.payload: Any = None

        def fetch_latest_session(self):
            self.meta_calls += 1
            return self.payload

        def fetch_session(self, sk):
            self.meta_calls += 1
            return self.payload

        def fetch_position(self, sk, date_gt=None):
            self.pos_calls += 1
            return []

    # Empty metadata must stay flagged for refresh with backoff
    c1 = _Client()
    prov_empty = OpenF1LiveProvider(session_key="latest", client=c1)
    assert prov_empty.get_session_metadata() == {}
    assert prov_empty._needs_metadata_refresh is True
    assert prov_empty._next_retry_wall > time.monotonic()

    # Live 'latest' metadata is NOT re-fetched on every tick within TTL
    c2 = _Client()
    c2.payload = {
        "session_key": 100,
        "session_name": "Race",
        "year": 2026,
        "date_start": (now - timedelta(hours=1)).isoformat(),
        "date_end": (now + timedelta(hours=1)).isoformat(),
    }
    prov_live = OpenF1LiveProvider(session_key="latest", client=c2)
    prov_live.poll_events()
    prov_live.poll_events()
    assert c2.meta_calls == 1
    assert c2.pos_calls == 2

    # Numeric session_key ENDED refreshes metadata before suppressing channels on next tick
    c3 = _Client()
    c3.payload = {
        "session_key": 200,
        "session_name": "Race",
        "year": 2026,
        "date_start": (now - timedelta(hours=3)).isoformat(),
        "date_end": (now - timedelta(minutes=5)).isoformat(),
    }
    prov_ended = OpenF1LiveProvider(session_key="200", client=c3)
    prov_ended.poll_events()
    assert c3.meta_calls == 1
    assert c3.pos_calls == 0
    # Race extended by FIA red flag -> metadata updated
    c3.payload = {
        "session_key": 200,
        "session_name": "Race",
        "year": 2026,
        "date_start": (now - timedelta(hours=3)).isoformat(),
        "date_end": (now + timedelta(hours=1)).isoformat(),
    }
    prov_ended.poll_events()
    assert c3.meta_calls == 2
    assert c3.pos_calls == 1


def test_b10_bounded_retry_for_online_checks(monkeypatch, tmp_path: Path) -> None:
    captured: list[tuple[float, RetryPolicy]] = []
    real_init = OpenF1Client.__init__

    def spy_init(self, base_url=None, api_key=None, timeout_s=20.0, retry_policy=None):
        captured.append((timeout_s, retry_policy))
        return real_init(self, base_url=base_url, api_key=api_key, timeout_s=timeout_s, retry_policy=retry_policy)

    monkeypatch.setattr(OpenF1Client, "__init__", spy_init)
    monkeypatch.setattr(OpenF1Client, "fetch_latest_session", lambda self: None)

    duck = DuckStore(tmp_path / "a.duckdb", tmp_path / "pq")
    WeekendDetector(duck).detect_status(check_online=True)
    assert len(captured) == 1
    timeout_s, policy = captured[0]
    assert timeout_s <= 4.0
    assert policy is not None and policy.max_attempts == 2 and policy.max_delay_s <= 2.0

    # OpenF1LiveProvider default client also uses bounded fast retry policy
    prov = OpenF1LiveProvider(session_key="latest")
    try:
        assert prov.client.retry.max_attempts == 2
        assert prov.client.retry.max_delay_s <= 2.0
    finally:
        prov.close()


def test_b11_emulator_clamps_advance_and_preserves_critical_events(tmp_path: Path) -> None:
    duck = DuckStore(tmp_path / "a.duckdb", tmp_path / "pq")
    sqlite = SQLiteStore(tmp_path / "ops.db")
    duck.upsert_df(
        "races",
        pd.DataFrame(
            [
                {
                    "season": 2024,
                    "round_number": 1,
                    "race_name": "Test GP",
                    "official_name": "Test GP",
                    "circuit_id": "test",
                    "circuit_name": "Test",
                    "country": "X",
                    "locality": "Y",
                    "race_date": "2024-03-02",
                    "status": "COMPLETED",
                    "total_laps": 10,
                    "format": "conventional",
                    "source": "test",
                }
            ]
        ),
    )
    duck.upsert_df(
        "laps",
        pd.DataFrame(
            [
                {
                    "season": 2024,
                    "round_number": 1,
                    "session_code": "R",
                    "driver_code": "VER",
                    "driver_number": 1,
                    "constructor_id": "red_bull",
                    "lap_number": 1,
                    "position": 1,
                    "lap_time_ms": 90000.0,
                    "compound": "SOFT",
                    "tyre_life": 1,
                    "stint": 1,
                    "is_pit_in_lap": False,
                    "is_pit_out_lap": False,
                    "track_status": "1",
                    "lap_start_time_s": 0.0,
                }
            ]
        ),
    )
    em = HistoricalStreamEmulator(2024, 1, speed_multiplier=120.0, duck=duck, sqlite=sqlite)
    start_t = em._sim_t_s
    # Simulate a huge wall-clock stall (e.g., 10 seconds elapsed at 120x = 1200s unclamped)
    em._last_wall_ts = time.monotonic() - 10.0
    em.poll_events()
    assert (em._sim_t_s - start_t) <= MAX_SIM_ADVANCE_PER_POLL_S + 1.0

    # Processor backpressure must preserve lap events as critical
    proc = LiveStreamProcessor(em, sqlite)
    big_batch = [
        {"channel": "telemetry", "event_ts": f"2024-03-02T13:00:{i%60:02d}.{i:04d}Z", "payload": {"driver_code": "VER", "speed_kmh": 300.0}}
        for i in range(2600)
    ]
    big_batch.insert(
        0,
        {
            "channel": "lap",
            "event_ts": "2024-03-02T13:00:00Z",
            "payload": {"driver_code": "HAM", "driver_number": 44, "lap_number": 2, "position": 2},
        },
    )
    proc.process_events(big_batch)
    assert "HAM" in proc.drivers
    assert proc.drivers["HAM"]["lap_number"] == 2


def test_b19_jolpica_raises_before_empty_body_check() -> None:
    class _EmptyErrorResp:
        status_code = 500
        content = b""

        def raise_for_status(self) -> None:
            req = httpx.Request("GET", "http://mock.invalid/2024.json")
            resp = httpx.Response(500, request=req)
            raise httpx.HTTPStatusError("500 error", request=req, response=resp)

    class _NoContentResp:
        status_code = 204
        content = b""

        def raise_for_status(self) -> None:
            return None

        def json(self):
            raise AssertionError("204 must not parse JSON")

    client = JolpicaClient(base_url="http://mock.invalid")
    client.retry = RetryPolicy(max_attempts=1, base_delay_s=0.0, max_delay_s=0.0)
    client.client = type("_H1", (), {"get": lambda self, url, params=None: _EmptyErrorResp()})()  # type: ignore[assignment]
    with pytest.raises(httpx.HTTPStatusError):
        client._get_json("2024.json")

    client.client = type("_H2", (), {"get": lambda self, url, params=None: _NoContentResp()})()  # type: ignore[assignment]
    assert client._get_json("2024.json") == {}


# ---------------------------------------------------------------------------
# B15: Atomic DuckDB upsert_df() + true inserted count
# ---------------------------------------------------------------------------


def test_b15_duck_upsert_atomic_rollback_and_true_count(tmp_path: Path) -> None:
    duck = DuckStore(tmp_path / "a.duckdb", tmp_path / "pq")
    row = {
        "season": 2024,
        "round_number": 1,
        "session_code": "R",
        "driver_code": "VER",
        "driver_number": 1,
        "constructor_id": "red_bull",
        "lap_number": 1,
        "position": 1,
        "lap_time_ms": 90000.0,
    }
    # Duplicate rows in single batch must deduplicate and report true count
    inserted = duck.upsert_df(
        "laps",
        pd.DataFrame([row, dict(row)]),
        delete_where="season=? AND round_number=?",
        params=[2024, 1],
    )
    assert inserted == 1
    assert duck.query("SELECT COUNT(*) AS n FROM laps")[0]["n"] == 1

    # Invalid column on insert must ROLLBACK the DELETE so existing row survives
    with pytest.raises(Exception):
        duck.upsert_df(
            "laps",
            pd.DataFrame([{"nonexistent_column": 123}]),
            delete_where="season=? AND round_number=?",
            params=[2024, 1],
        )
    assert duck.query("SELECT COUNT(*) AS n FROM laps")[0]["n"] == 1


# ---------------------------------------------------------------------------
# B21-M9 & B21-M10: Contract validator, relative config path, lazy DuckStore
# ---------------------------------------------------------------------------


def test_b21_m9_contract_abstention_validator() -> None:
    with pytest.raises(ValidationError):
        PredictionEnvelope(model_version="v1", as_of_timestamp="2026-01-01T00:00:00Z", abstained=True)

    env_ok = PredictionEnvelope(
        model_version="v1",
        as_of_timestamp="2026-01-01T00:00:00Z",
        abstained=False,
    )
    with pytest.raises(ValidationError):
        PredictiveIntelligenceContract(
            envelope=env_ok,
            task="overtake",
            subject_key="VER>HAM",
            season=2026,
            round_number=1,
            horizon="3_LAPS",
            feature_completeness=0.9,
        )

    env_abs = PredictionEnvelope(
        model_version="v1",
        as_of_timestamp="2026-01-01T00:00:00Z",
        abstained=True,
        abstention_reason="Insufficient features",
    )
    with pytest.raises(ValidationError):
        PredictiveIntelligenceContract(
            envelope=env_abs,
            task="overtake",
            subject_key="VER>HAM",
            season=2026,
            round_number=1,
            probability=0.5,
            horizon="3_LAPS",
            feature_completeness=0.2,
        )

    valid = PredictiveIntelligenceContract(
        envelope=env_abs,
        task="overtake",
        subject_key="VER>HAM",
        season=2026,
        round_number=1,
        horizon="3_LAPS",
        feature_completeness=0.2,
    )
    assert valid.envelope.abstained is True


def test_b21_m10_config_resolves_relative_paths_against_repo_root(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    s_rel = Settings(apex_data_dir=Path("custom_data"), apex_registry_dir=Path("custom_reg"))
    assert s_rel.apex_data_dir == (ROOT_DIR / "custom_data").resolve()
    assert s_rel.apex_registry_dir == (ROOT_DIR / "custom_reg").resolve()

    abs_data = tmp_path / "abs_data"
    s_abs = Settings(apex_data_dir=abs_data, apex_registry_dir=tmp_path / "abs_reg")
    assert s_abs.apex_data_dir == abs_data


def test_b21_reliability_lazy_init_creates_no_duckdb_file(tmp_path: Path) -> None:
    eng = ReliabilityIntelligenceEngine()
    res = eng.compute_grid_penalty(2026, "MGU_K", 2)
    assert res["own_penalty_places"] == 0
    assert eng._duck is None
