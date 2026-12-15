from __future__ import annotations

import json
import subprocess
import sys
import warnings
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from apex.acquisition.openf1_pipeline import OpenF1HistoricalPipeline
from apex.api.main import app
from apex.contracts import INTEGRATION_CONTRACT_REGISTRY, PredictionEnvelope
from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.live.providers import OpenF1LiveProvider
from apex.live.prospective_ledger import ProspectiveForecastLedger, StandaloneSQLiteAdapter
from apex.live.stream_processor import LiveStreamProcessor
from apex.models.features import build_laptime_dataset, build_overtake_dataset
from apex.models.leakage_audit_v3 import (
    DataLeakageViolation,
    HoldoutAuditDB,
    audit_no_leakage,
    guard_no_audit_feature_screening,
)
from apex.models.overtake_model import chronological_race_split, train_overtake_tournament
from apex.processing.origin_detector import (
    ObservationBasedOriginDetector,
    SegmentTraceObservation,
    compute_cross_fitted_network_lift,
)
from apex.processing.overtakes import _compute_evidence_confidence
from apex.processing.telemetry import TelemetryEngine
from apex.regulations import SEASON_REGULATIONS, get_season_regulations
from apex.v2_interfaces import (
    CausalOnlineHMMMapMatcher,
    CompetingRiskEncounterModel,
    DynamicBayesianOvertakeUpdater,
    HMMCircuitMapMatcher,
    HierarchicalDriverCircuitModel,
    evaluate_shadow_promotion_gate,
)
from scripts.conformance_runner import audit_real_encounters_csv, run_closed_form_reference_checks


def test_p0_01_fail_closed_when_dev_partition_empty(tmp_path: Path) -> None:
    """P0 #1: Quarantined holdout races (2025-23/24) must NEVER leak into empty dev datasets."""
    rows = []
    for pos, drv in [(1, "VER"), (2, "NOR")]:
        for ln in range(1, 35):
            rows.append({"season": 2025, "round_number": 24, "driver_code": drv, "lap_number": ln, "position": pos, "lap_time_ms": 88000.0 + pos * 100, "interval_s": 0.0 if pos == 1 else 0.7, "compound": "MEDIUM", "tyre_life": ln, "is_pit_in_lap": False, "is_pit_out_lap": False, "track_status": "1"})
    res_df = pd.DataFrame([
        {"season": 2025, "round_number": 24, "driver_code": "VER", "grid_position": 1, "position": 1},
        {"season": 2025, "round_number": 24, "driver_code": "NOR", "grid_position": 2, "position": 2},
    ])
    races_df = pd.DataFrame([{"season": 2025, "round_number": 24, "circuit_id": "yas", "total_laps": 58}])
    ds = build_overtake_dataset(pd.DataFrame(rows), res_df, races_df)
    # Build >=50 rows strictly belonging to quarantined audit race 2025-24
    ds_big = pd.concat([ds, ds], ignore_index=True)
    assert len(ds_big) >= 50
    tr, va, te = chronological_race_split(ds_big)
    assert tr.empty and va.empty and te.empty
    out = train_overtake_tournament(ds_big, leakage_passed=True, models_dir=tmp_path / "models")
    assert out["trained"] is False
    assert "insufficient development partition" in out["reason"].lower()


def test_p0_02_03_04_causal_overtake_eligibility_censoring_and_prerace_laps() -> None:
    """P0 #2, #3, #4: No future (ln+1) eligibility filtering, pre-race scheduled laps preserved, explicit censoring."""
    races_df = pd.DataFrame([{"season": 2022, "round_number": 18, "circuit_id": "suzuka", "total_laps": 53}])
    laps = []
    # Attacker P2 within 0.8s on lap 20, retires on lap 22 (no lap 23 observation); shortened race stops lap 28 of 53
    for ln in range(1, 29):
        laps.append({"season": 2022, "round_number": 18, "driver_code": "VER", "lap_number": ln, "position": 1, "lap_time_ms": 91000.0, "interval_s": 0.0, "compound": "INTERMEDIATE", "tyre_life": ln, "is_pit_in_lap": False, "is_pit_out_lap": False, "track_status": "1"})
        if ln <= 22:
            laps.append({"season": 2022, "round_number": 18, "driver_code": "LEC", "lap_number": ln, "position": 2, "lap_time_ms": 91200.0, "interval_s": 0.8, "compound": "INTERMEDIATE", "tyre_life": ln, "is_pit_in_lap": False, "is_pit_out_lap": False, "track_status": "1"})
    res_df = pd.DataFrame([
        {"season": 2022, "round_number": 18, "driver_code": "VER", "grid_position": 1, "position": 1},
        {"season": 2022, "round_number": 18, "driver_code": "LEC", "grid_position": 2, "position": 20},
    ])
    ds = build_overtake_dataset(pd.DataFrame(laps), res_df, races_df)
    assert not ds.empty
    # Lap 22 must still be emitted (NOT silently dropped because attacker had no lap 23!)
    lap22 = ds[ds["lap_number"] == 22]
    assert len(lap22) == 1
    assert bool(lap22.iloc[0]["is_censored"]) is True
    assert lap22.iloc[0]["censoring_reason"] == "DRIVER_RETIREMENT_BEFORE_HORIZON"
    assert int(lap22.iloc[0]["scheduled_total_laps"]) == 53
    assert int(lap22.iloc[0]["actual_completed_laps"]) == 28
    # Race progress uses scheduled_total_laps (53), not 28!
    assert abs(float(lap22.iloc[0]["race_progress_pct"]) - (22.0 / 53.0)) < 1e-3

    # Also verify unconditional vs conditional_green laptime modes
    uncond = build_laptime_dataset(pd.DataFrame(laps), races_df, mode="unconditional")
    assert not uncond.empty


def test_p0_05_telemetry_preserves_nan_and_no_unbounded_interpolation(tmp_path: Path) -> None:
    """P0 #5: Missing telemetry stays NaN (never zero speed) & gaps >3s / >120m are never interpolated across."""
    sql = SQLiteStore(tmp_path / "p_ops.db")
    duck = DuckStore(tmp_path / "p.duckdb", tmp_path / "pq")
    pipe = OpenF1HistoricalPipeline(sql, duck)

    class _FakeO1:
        def fetch_car_data(self, session_key, driver_number=None):
            return [
                {"date": "2025-03-01T14:00:00Z", "speed": 180, "throttle": 80, "brake": 0, "n_gear": 4, "drs": 0, "rpm": 10000},
                {"date": "2025-03-01T14:00:05Z", "speed": None, "throttle": None, "brake": None, "n_gear": None, "drs": None, "rpm": None},
                {"date": "2025-03-01T14:00:12Z", "speed": 220, "throttle": 100, "brake": 0, "n_gear": 6, "drs": 1, "rpm": 11500},
            ]

        def fetch_location(self, session_key, driver_number=None):
            return [
                {"date": "2025-03-01T14:00:00Z", "x": 10.0, "y": 20.0, "z": 0.0},
                {"date": "2025-03-01T14:00:12Z", "x": 400.0, "y": 50.0, "z": 0.0},
            ]

    pipe.openf1 = _FakeO1()
    laps_df = pd.DataFrame([{"driver_number": 1, "lap_number": 1, "lap_start_time_s": 0.0}])
    out = pipe._acquire_session_telemetry(
        9999, 2025, 1, pd.Timestamp("2025-03-01T14:00:00Z"),
        {1: {"code": "VER", "constructor_id": "red_bull"}}, laps_df,
    )
    assert len(out) == 3
    # Row 1 has None speed + >2.5s loc gap: MUST stay NaN (not 0.0) and MUST NOT linearly interpolate x/y!
    assert pd.isna(out.loc[1, "speed_kmh"])
    assert pd.isna(out.loc[1, "distance_m"])
    assert pd.isna(out.loc[1, "x"])
    assert pd.isna(out.loc[1, "brake"])
    assert pd.isna(out.loc[1, "gear"])
    assert out.loc[1, "provenance_source"] == "missing_speed_gap"

    # Also verify TelemetryEngine refuses to bridge >120m telemetry gaps
    tel_df = pd.DataFrame({
        "season": [2025] * 4, "round_number": [1] * 4, "session_code": ["R"] * 4,
        "driver_code": ["VER"] * 4, "driver_number": [1] * 4, "lap_number": [1] * 4,
        "session_time_s": [0.0, 1.0, 10.0, 11.0],
        "distance_m": [0.0, 50.0, 450.0, 500.0],
        "relative_distance": [0.0, 0.1, 0.9, 1.0],
        "speed_kmh": [180.0, 185.0, 210.0, 220.0],
        "throttle_pct": [80.0, 85.0, 95.0, 100.0],
        "brake": pd.Series([False, False, False, False], dtype="boolean"),
        "gear": pd.Series([4, 4, 5, 5], dtype="Int16"),
        "rpm": [10000.0, 10200.0, 11000.0, 11200.0],
        "drs": pd.Series([0, 0, 1, 1], dtype="Int16"),
        "x": [0.0, 50.0, 450.0, 500.0], "y": [0.0, 0.0, 0.0, 0.0], "z": [0.0] * 4,
        "driver_ahead": [""] * 4, "distance_ahead_m": [np.nan] * 4, "provenance_source": ["car_pos"] * 4,
    })
    duck.write_telemetry_parquet(2025, 1, "R", tel_df)
    cmp_res = TelemetryEngine(sql, duck).compare_lap_telemetry(2025, 1, ["VER"], lap_number=1, points=11)
    assert cmp_res["supported"] is True
    # Midpoint at 250m is 200m away from nearest observation (>120m) -> must stay None, NOT interpolated!
    assert cmp_res["series"]["VER"]["speed_kmh"][5] is None


def test_p0_06_uncalibrated_overtake_heuristic_evidence() -> None:
    """P0 #6: Evidence confidence is distinct, capped cleanly for weak evidence, and marked uncalibrated."""
    c_weak = _compute_evidence_confidence(
        has_telemetry_crossing=False,
        has_interval_obs=False,
        has_lap_pace_obs=False,
        has_rc_or_pit_corroboration=False,
        pos_jump_att=5,
    )
    c_strong = _compute_evidence_confidence(
        has_telemetry_crossing=True,
        has_interval_obs=True,
        has_lap_pace_obs=True,
        has_rc_or_pit_corroboration=False,
        pos_jump_att=1,
    )
    assert c_weak < 0.50
    assert c_strong > 0.85


def test_p0_07_live_provider_auth_recovery_and_session_transition_backpressure(tmp_path: Path) -> None:
    """P0 #7: Auth refresh on 401/403, cursor checkpoint/restore, session transition reset, backpressure preservation."""
    calls = {"n": 0}
    from types import SimpleNamespace

    class _FakeClient:
        def __init__(self):
            self.client = SimpleNamespace(headers={})
            self.api_key = None
            self.session_key = "1001"

        def fetch_latest_session(self):
            return {"session_key": int(self.session_key), "session_name": "Race"}

        def fetch_sessions(self, year=None):
            return [{"session_key": int(self.session_key), "session_name": "Race"}]

        def fetch_position(self, sk, date_gt=None):
            calls["n"] += 1
            if calls["n"] == 1:
                req = httpx.Request("GET", "https://api.openf1.org/v1/position")
                resp = httpx.Response(401, request=req)
                raise httpx.HTTPStatusError("401 Unauthorized", request=req, response=resp)
            return [{"driver_number": 1, "position": 1, "date": "2026-03-01T14:01:00Z"}]

        def fetch_intervals(self, sk, date_gt=None):
            return []

        def fetch_race_control(self, sk, date_gt=None):
            return []

        def fetch_weather(self, sk, date_gt=None):
            return []

        def fetch_car_data(self, sk, date_gt=None):
            return []

        def fetch_location(self, sk, date_gt=None):
            return []

        def fetch_stints(self, sk):
            return []

        def fetch_pit(self, sk):
            return []

    fc = _FakeClient()
    prov = OpenF1LiveProvider(session_key="latest", token_refresh_fn=lambda: "fresh-token", client=fc)
    # First poll triggers 401 -> token refresh succeeds automatically
    prov.poll_events()
    assert fc.client.headers.get("Authorization") == "Bearer fresh-token"
    assert fc.api_key == "fresh-token"
    assert prov.health()["auth_expired"] is False
    # Second poll succeeds and updates cursor
    evs = prov.poll_events()
    assert len(evs) == 1
    snap = prov.checkpoint_cursors()
    assert snap["cursors"]["position"] == "2026-03-01T14:01:00Z"

    # Session transition resets cursors cleanly
    fc.session_key = "1002"
    evs2 = prov.poll_events()
    assert any(e["channel"] == "session_transition" for e in evs2)
    assert prov.health()["session_transitions"] == 1

    # Restore checkpoint
    prov.restore_cursors(snap)
    assert prov.checkpoint_cursors()["active_session_key"] == "1001"

    # Backpressure drops non-critical car_data while preserving ALL race_control & pit events
    sql = SQLiteStore(tmp_path / "live_ops.db")
    proc = LiveStreamProcessor(prov, sqlite=sql)
    proc._max_events_per_tick = 10
    flood = [{"channel": "car_data", "event_ts": f"2026-03-01T14:01:{i:02d}Z", "ingest_ts": "2026", "seq": i + 1, "payload": {"driver_number": 1, "speed": 250}} for i in range(50)]
    flood.append({"channel": "race_control", "event_ts": "2026-03-01T14:02:00Z", "ingest_ts": "2026", "seq": 51, "payload": {"message": "SAFETY CAR DEPLOYED", "category": "SafetyCar"}})
    proc.process_events(flood)
    snap_after = proc.get_state_snapshot()
    assert snap_after["stats"]["backpressure_dropped"] == 41
    assert any("SAFETY CAR" in rc.get("message", "") for rc in snap_after["race_control"])


def test_p0_10_11_20_leakage_audit_14_checks_and_holdout_screening_guard(tmp_path: Path) -> None:
    """P0 #10, #11, #20: Explicit NOT_VERIFIABLE on missing metadata, all 14 checks run incl CHECK-09, audit screening forbidden."""
    rng = np.random.default_rng(7)
    rows = []
    for race_ord in range(1, 9):
        rk = f"2024-{race_ord:02d}"
        for k in range(20):
            ts = 100.0 + k * 5.0
            rows.append({
                "race_key": rk,
                "race_chronological_order": race_ord,
                "forecast_ts_s": ts,
                "outcome_ts_s": ts + 180.0,
                "feature_computed_at_ts": ts,
                "attacker_id": "VER",
                "defender_id": "NOR",
                "lap_number": k + 5,
                "scheduled_total_laps": 57,
                "actual_completed_laps": 40 if race_ord == 2 else 57,
                "laps_remaining": 57 - (k + 5),
                "provenance": "OBSERVED",
                "f1": float(rng.normal()),
                "target": int(rng.random() < 0.25),
            })
    df = pd.DataFrame(rows)
    tr = np.where(df["race_chronological_order"] <= 4)[0]
    va = np.where(df["race_chronological_order"] == 5)[0]
    cal = np.where(df["race_chronological_order"] == 6)[0]
    te = np.where(df["race_chronological_order"] >= 7)[0]
    hdb = HoldoutAuditDB(tmp_path / "holdout.db")

    rep_ok = audit_no_leakage(
        df, ["f1", "laps_remaining"], "forecast_ts_s", "outcome_ts_s", "race_key",
        tr, va, te, target_col="target", cal_idx=cal, expected_provenance="OBSERVED",
        eligibility_filter_tags=["causal_lap_t_only"], holdout_guard_db=hdb,
        task_name="t_p0", strict_require_all_14=True,
    )
    assert rep_ok["passed"] is True
    assert rep_ok["strict_all_verified"] is True
    assert rep_ok["counts"]["PASSED"] == 14
    assert rep_ok["checks"]["CHECK-09"]["status"] == "PASSED"

    # Missing metadata MUST yield NOT_VERIFIABLE (never silent pass!) and strict mode raises
    rep_nv = audit_no_leakage(
        df.drop(columns=["provenance"]), ["f1"], "forecast_ts_s", "outcome_ts_s", "race_key",
        tr, va, te, strict_require_all_14=False, raise_on_failure=True,
    )
    assert rep_nv["checks"]["CHECK-12"]["status"] == "NOT_VERIFIABLE"
    assert rep_nv["checks"]["CHECK-09"]["status"] == "NOT_VERIFIABLE"

    # Feature screening over quarantined holdout races MUST raise
    with pytest.raises(DataLeakageViolation):
        guard_no_audit_feature_screening(["2025-23", "2024-01"], "FEATURE_SELECTION", {"2025-23", "2025-24"})


def test_p0_12_fail_closed_conformance_runner(tmp_path: Path) -> None:
    """P0 #12: Real-data conformance runner fails closed on incomplete schema or insufficient races."""
    bad_csv = tmp_path / "incomplete.csv"
    pd.DataFrame([{"session_id": "2024-01"}]).to_csv(bad_csv, index=False)
    res = audit_real_encounters_csv(str(bad_csv))
    assert res["passed"] is False
    assert res["status"] == "SCHEMA_INCOMPLETE"

    proc = subprocess.run(
        [sys.executable, "backend/scripts/conformance_runner.py", "--encounters-csv", str(bad_csv)],
        cwd=str(Path(__file__).resolve().parents[2]),
        capture_output=True,
        text=True,
    )
    assert proc.returncode != 0


def test_p0_13_14_15_16_17_18_19_v3_audited_algorithms(tmp_path: Path) -> None:
    """P0 #13-#19: Competing-risk IPCW, origin detector, causal HMM vs Viterbi, cluster shadow gate, zero-leak SQLite ledger."""
    # #13 & #14 Reference checks
    ref = run_closed_form_reference_checks()
    assert all(ref.values()), f"Reference mathematical failure: {ref}"

    # #15 & #16 Origin detector incomplete telemetry + uncalibrated + race-grouped network lift
    det = ObservationBasedOriginDetector()
    segs = [
        SegmentTraceObservation("T1", True, 280.0, 280.0, 120.0, 120.0, 0.9, 0.9, 0.0, telemetry_completeness=0.3),
        SegmentTraceObservation("T2_PASS", True, 310.0, 308.0, 290.0, 288.0, 0.5, 0.0, 1.0, telemetry_completeness=1.0),
    ]
    orig = det.detect_origin(segs)
    assert orig.attribution_class == "UNRESOLVED_INSUFFICIENT_TELEMETRY"
    assert orig.confidence_is_calibrated is False

    enc_list = [
        {
            "race_key": f"2024-{r:02d}",
            "outcome": "CONVERTED" if ((k % 2 == 1) and (r % 2 == 0)) else "DEFENDED",
            "tyre_age_delta": float(k % 4),
            "entry_gap_s": 0.4 + 0.1 * (k % 3),
            "start_lap": 10 + k,
            "origin_corner_id": f"T{1 + (k % 2)}",
            "resolution_corner_id": f"T{2 + (k % 2)}",
        }
        for r in range(1, 7)
        for k in range(10)
    ]
    lift = compute_cross_fitted_network_lift(enc_list)
    assert lift["status"] == "OK"
    assert lift["method"] == "RACE_GROUPED_K_FOLD_PRE_EVENT_CONFOUNDER_STANDARDIZATION"
    assert lift["race_clusters"] == 6

    # #17 Shadow promotion gate uses race cluster counts
    sh_cids = np.array([f"2024-{r:02d}" for r in range(1, 8) for _ in range(10)])
    sh_y = np.array([float(i % 2) for r in range(1, 8) for i in range(10)])
    sh_champ = np.full(len(sh_y), 0.5)
    sh_chal = np.where(sh_y == 1.0, 0.9, 0.1)
    sh_lat = np.full(len(sh_y), 2.0)
    gate = evaluate_shadow_promotion_gate(sh_champ, sh_chal, sh_y, sh_lat, cluster_ids=sh_cids)
    assert gate["resampling_method"] == "RACE_OR_ENCOUNTER_CLUSTER_BLOCK_BOOTSTRAP"
    assert gate["clusters"] == 7
    assert gate["eligible_for_review"] is True

    # #18 Causal online HMM produces strictly identical t=0..k output regardless of future t=k+1..N telemetry
    angles = np.linspace(0.0, 2.0 * np.pi, 60, endpoint=False)
    r_m = 500.0
    circ_len = 2.0 * np.pi * r_m
    circuit = {
        "length_m": circ_len,
        "geometry": [
            {"d": float(a * r_m), "x": float(r_m * np.cos(a)), "y": float(r_m * np.sin(a))}
            for a in angles
        ],
        "corners": [{"number": 1, "distance_m": 400.0}],
    }
    causal = CausalOnlineHMMMapMatcher(circuit)
    px = [float(r_m * np.cos(a)) for a in angles[:5]]
    py = [float(r_m * np.sin(a)) for a in angles[:5]]
    prefix = causal.match_trajectory(px[:3], py[:3])
    extended = causal.match_trajectory(px + [9999.0, -9999.0], py + [9999.0, -9999.0])
    assert [p["distance_m"] for p in prefix] == [p["distance_m"] for p in extended[:3]]

    # #19 SQLite ledger emits 0 ResourceWarning & verifies Merkle + causal outcome checks
    ledger_db = StandaloneSQLiteAdapter(tmp_path / "ledger.db")
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        ledger = ProspectiveForecastLedger(ledger_db)
        f_rec = ledger.record_forecast(
            forecast_id="F1",
            mode="HISTORICAL_EMULATION",
            session_id="2024-01",
            model_version_id="m1",
            task_name="ovt_3laps",
            forecast_ts_s=100.0,
            horizon_description="3 laps",
            target_entity={"att": "VER"},
            feature_snapshot={"gap": 0.5},
            prediction={"probability": 0.6},
            uncertainty={"sd": 0.1},
        )
        with pytest.raises(ValueError):
            ledger.record_outcome("F1", {"converted": 1}, outcome_ts_s=50.0)
        ledger.record_outcome("F1", {"converted": 1}, outcome_ts_s=180.0)
        assert ledger.verify_chain_integrity()["chain_valid"] is True
        assert ledger.get_merkle_proof_for_forecast(f_rec["forecast_id"])["verified"] is True
    rw = [w for w in caught if issubclass(w.category, ResourceWarning)]
    assert len(rw) == 0


def test_p1_regulations_and_priority3_api_contracts(isolate_test_environment) -> None:
    """Verify FIA 2022-2027+ regulations and Priority 3 versioned integration contracts endpoint."""
    assert get_season_regulations(2026).component_limits.mgu_k == 3
    assert get_season_regulations(2027).component_limits.mgu_k == 2
    assert 2026 in SEASON_REGULATIONS

    client = TestClient(app)
    r = client.get("/api/v1/contracts")
    assert r.status_code == 200
    data = r.json()
    assert len(data["domains"]) == 8
    assert "predictive_intelligence" in data["domains"]
    assert "gemini_v4_1" in data["reserved_future_modules"]

    ch = client.get("/api/v1/championship/forecast?season=2025&n_monte_carlo=100")
    assert ch.status_code == 200
    assert ch.json()["envelope"]["model_version"]
    PredictionEnvelope(**ch.json()["envelope"])


def test_p1_hardening_censoring_bounds_conflict_abstention_and_json_finiteness(tmp_path: Path) -> None:
    """Verify censoring sensitivity bounds, conflicting duplicate telemetry abstention, and non-finite JSON guard."""
    from apex.api.deps import sanitize_nonfinite_json

    # 1. Censoring Brier sensitivity bounds: 0.01 forecast on retained y=0 looks tiny conditionally (0.0001),
    # while 50% censoring widens worst-case unconditional Brier bound up to ~0.4901.
    bounds = CompetingRiskEncounterModel.compute_censoring_brier_sensitivity_bounds(
        np.array([0.01, 0.01]),
        np.array([0.0, 1.0]),
        np.array([False, True]),
    )
    assert bounds["conditional_retained_brier"] == 0.0001
    assert bounds["unconditional_brier_worst_case"] >= 0.49
    assert bounds["sensitivity_bound_width"] > 0.48

    # 2. LiveStreamProcessor abstains when two payloads share (ch, drv, ev_ts) with conflicting content
    class _StubProv(OpenF1LiveProvider):
        def get_session_metadata(self, force_refresh: bool = False):
            return {"session_key": 7777, "season": 2026, "round_number": 1}

    sql = SQLiteStore(tmp_path / "conflict_ops.db")
    prov = _StubProv(session_key=7777)
    proc = LiveStreamProcessor(prov, sqlite=sql)
    proc.process_events([
        {"channel": "lap", "event_ts": "2026-03-01T14:10:00Z", "seq": 1, "payload": {"driver_code": "VER", "driver_number": 1, "lap_number": 10, "position": 1, "lap_time_ms": 88000.0, "interval_s": 0.0}},
        {"channel": "lap", "event_ts": "2026-03-01T14:10:00Z", "seq": 2, "payload": {"driver_code": "NOR", "driver_number": 4, "lap_number": 10, "position": 2, "lap_time_ms": 87800.0, "interval_s": 0.7}},
        # Conflicting duplicate packet at exact same timestamp for NOR!
        {"channel": "lap", "event_ts": "2026-03-01T14:10:00Z", "seq": 3, "payload": {"driver_code": "NOR", "driver_number": 4, "lap_number": 10, "position": 2, "lap_time_ms": 95000.0, "interval_s": 2.9}},
    ])
    snap = proc.get_state_snapshot()
    assert snap["stats"]["conflicting_duplicates_detected"] == 1
    assert any(f.get("abstained") is True and f.get("abstention_reason") == "CONFLICTING_DUPLICATE_TELEMETRY" for f in snap["overtake_forecasts"])

    # 3. Strict JSON finiteness sanitizer converts NaN/Inf to None cleanly
    cleaned = sanitize_nonfinite_json({"x": float("nan"), "y": [1.0, float("inf"), float("-inf")], "ok": 42})
    assert cleaned == {"x": None, "y": [1.0, None, None], "ok": 42}
    json.dumps(cleaned, allow_nan=False)

    # 4. Operational model missing .pkl proof is downgraded to UNVERIFIED_PROVENANCE cleanly
    import hashlib
    from apex.api import deps
    from apex.api.routers import predictive_research
    iso_sql = SQLiteStore(tmp_path / "prov_ops.db")
    bad_art = tmp_path / "missing_art.pkl"
    good_art = tmp_path / "good_art.pkl"
    good_art.write_bytes(b"opaque model bytes; listing must not deserialize")
    registry_dir = tmp_path / "registry"
    registry_dir.mkdir()
    (registry_dir / "model_provenance_report.json").write_text(json.dumps({"artifacts": [{"file": str(good_art), "sha256": hashlib.sha256(good_art.read_bytes()).hexdigest(), "provenance": {"model_id": "m_good", "dataset_sha256": "abc123", "codex_audit_excluded": True}}]}))
    iso_sql.register_model({"model_id": "m_bad", "model_family": "HGB", "target": "overtake_3laps", "version": "1", "stage": "OPERATIONAL", "metrics": {}, "artifact_path": str(bad_art), "release_gate_passed": True})
    iso_sql.register_model({"model_id": "m_good", "model_family": "HGB", "target": "overtake_3laps", "version": "1", "stage": "OPERATIONAL", "metrics": {}, "artifact_path": str(good_art), "release_gate_passed": True})
    orig_sql = deps._sqlite
    orig_registry = predictive_research.settings.apex_registry_dir
    try:
        deps._sqlite = iso_sql
        predictive_research.settings.apex_registry_dir = registry_dir
        client = TestClient(app)
        resp = client.get("/api/v1/predictive/models")
        assert resp.status_code == 200
        by_id = {m["model_id"]: m for m in resp.json()["models"]}
        assert by_id["m_bad"]["provenance_verified"] is False
        assert by_id["m_bad"]["effective_stage"] == "UNVERIFIED_PROVENANCE"
        assert by_id["m_good"]["provenance_verified"] is True
        assert by_id["m_good"]["effective_stage"] == "INSUFFICIENT_EVIDENCE"
        assert by_id["m_good"]["release_readiness"] == "INSUFFICIENT_EVIDENCE"
        (registry_dir / "model_readiness.json").write_text(json.dumps({"targets": {"overtake_3laps": {"status": "RESEARCH_ONLY"}}}))
        reviewed = {m["model_id"]: m for m in client.get("/api/v1/predictive/models").json()["models"]}
        assert reviewed["m_good"]["effective_stage"] == "RESEARCH_ONLY"
        assert reviewed["m_bad"]["effective_stage"] == "UNVERIFIED_PROVENANCE"
    finally:
        deps._sqlite = orig_sql
        predictive_research.settings.apex_registry_dir = orig_registry


def test_gemini_v4_1_v5_validation_integration_and_contracts(tmp_path: Path) -> None:
    """Verify Gemini V4.1, V5, and Validation Framework contract status & finite validation endpoint."""
    from fastapi.testclient import TestClient
    from apex.api.main import app
    from apex.api.routers import predictive_research
    from apex.research_v4.tyre_cliff_forecaster import StateSpaceTyreCliffForecaster
    from apex.science_v5.vehicle_physics import VehiclePhysicsEngine
    from apex.validation.schemas import FROZEN_CRITERIA_SHA256

    assert StateSpaceTyreCliffForecaster is not None
    assert VehiclePhysicsEngine is not None
    assert len(FROZEN_CRITERIA_SHA256) == 64

    reg_dir = tmp_path / "reg"
    reg_dir.mkdir()
    (reg_dir / "v4_1_v5_real_validation.json").write_text(
        json.dumps({"data_scope": "DEV_ONLY", "quarantined_codex_holdout_untouched": True, "score": 0.89}),
        encoding="utf-8",
    )
    orig_reg = predictive_research.settings.apex_registry_dir
    try:
        predictive_research.settings.apex_registry_dir = reg_dir
        c = TestClient(app)
        rc = c.get("/api/v1/contracts").json()
        assert rc["integrated_research_modules"]["gemini_v4_1"]["status"] == "INTEGRATED"
        assert rc["integrated_research_modules"]["gemini_v5"]["status"] == "INTEGRATED"
        assert rc["integrated_research_modules"]["independent_validation_framework"]["status"] == "INTEGRATED"

        rv = c.get("/api/v1/research/v4-1-v5-validation").json()
        assert rv["quarantined_codex_holdout_untouched"] is True
        assert rv["score"] == 0.89
    finally:
        predictive_research.settings.apex_registry_dir = orig_reg
