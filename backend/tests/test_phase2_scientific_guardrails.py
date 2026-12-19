from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pandas as pd
import pytest

from apex.api.routers import predictive_research
from apex.live.stream_processor import LiveStreamProcessor
from apex.models.features import build_laptime_dataset
from apex.validation.phase2_prospective import (
    FeatureSnapshot, ForecastReceipt, OutcomeReceipt, ProspectivePlan, WitnessReceipt,
    validate_follow_up, validate_issue,
)


class FixtureProvider:
    is_emulated = True

    def get_session_metadata(self):
        return {"season": 2024, "round_number": 1}

    def health(self):
        return {"connected": True}


def test_stale_operational_stage_cannot_start_issuing_forecasts(tmp_path):
    artifact = tmp_path / "legacy.pkl"
    artifact.write_bytes(b"deliberately invalid fixture artifact")
    calls = []

    class RecordedModelStore:
        def list_models(self, target=None):
            calls.append("list")
            return [{"stage": "OPERATIONAL", "artifact_path": str(artifact), "target": target}]

        def record_prospective_forecast(self, value):
            calls.append("write")

    processor = LiveStreamProcessor(FixtureProvider(), RecordedModelStore())
    events = [
        {"channel": "lap", "event_ts": "2024-01-01T00:01:00Z", "payload": {
            "driver_code": code, "lap_number": 10, "position": position,
            "lap_time_ms": 88000, "interval_s": gap,
        }}
        for code, position, gap in [("AAA", 1, 0.0), ("BBB", 2, 0.7)]
    ]
    result = processor.process_events(events)
    assert calls == []
    assert len(result["timing_tower"]) == 2
    assert result["intelligence_radar"]["active_close_battles"] == 1
    assert result["overtake_forecasts"] == []


def test_verified_artifact_list_downgrades_unusable_operational_stage(tmp_path, monkeypatch):
    model = tmp_path / "stale.pkl"
    data = b"fixture model metadata only"
    model.write_bytes(data)

    class RecordedModelStore:
        def list_models(self, target=None):
            return [{"target": "overtake_3laps", "stage": "OPERATIONAL", "model_id": "stale", "artifact_path": str(model)}]

    monkeypatch.setattr(predictive_research, "get_sqlite", lambda: RecordedModelStore())
    monkeypatch.setattr(predictive_research.settings, "apex_registry_dir", tmp_path)
    proof = {"artifacts": [{"file": model.name, "sha256": hashlib.sha256(data).hexdigest(),
                           "provenance": {"model_id": "stale", "dataset_sha256": "fixture", "codex_audit_excluded": True}}]}
    readiness = {"independent_approval": "NOT_GRANTED", "targets": {"overtake_3laps": {"status": "OPERATIONAL"}}}
    (tmp_path / "model_provenance_report.json").write_text(json.dumps(proof))
    (tmp_path / "model_readiness.json").write_text(json.dumps(readiness))
    item = predictive_research.list_models()["models"][0]
    assert item["provenance_verified"] is True
    assert item["stage"] == "OPERATIONAL"
    assert item["effective_stage"] == "INSUFFICIENT_EVIDENCE"
    assert item["release_readiness"] == "INSUFFICIENT_EVIDENCE"


@pytest.mark.parametrize("mode", ["unconditional", "conditional_green"])
def test_next_lap_target_never_jumps_a_missing_lap(mode):
    data = pd.DataFrame([
        {"season": 2024, "round_number": 1, "driver_code": "AAA", "lap_number": number, "lap_time_ms": 89000 + number,
         "compound": "SOFT", "tyre_life": number, "position": 2, "interval_s": 1,
         "track_status": "1", "is_pit_in_lap": False, "is_pit_out_lap": False}
        for number in [1, 2, 3, 5, 6]
    ])
    rows = build_laptime_dataset(data, mode=mode)
    assert rows["lap_number"].tolist() == [2, 5]
    assert rows["target_next_lap_ms"].tolist() == [89003.0, 89006.0]


T0 = datetime(2030, 1, 1, tzinfo=timezone.utc)


def _receipts():
    plan = ProspectivePlan(
        "fixture-study", "pass", "next-lap", "fixture-v1", "a" * 64,
        "fixture-manifest", frozenset({"gap_s", "recent_pace_delta"}), "fixture-witness",
    )
    feature = FeatureSnapshot("gap_s", 1.0, T0 - timedelta(seconds=3), T0, "fixture-timing")
    pace = replace(feature, name="recent_pace_delta", value=-.2)
    receipt = ForecastReceipt(
        "fixture-0001", plan.study_id, plan.target_id, plan.horizon_id, "fixture-stream", "AAA/BBB",
        "SYNTHETIC", plan.model_version, plan.model_sha256, plan.source_manifest_id,
        T0, T0 + timedelta(seconds=2), (feature, pace), .2, (.1, .3),
    )
    outcome = OutcomeReceipt(
        receipt.forecast_id, plan.target_id, plan.horizon_id, receipt.stream_id, receipt.subject_id,
        "OBSERVED", T0 + timedelta(seconds=60), T0 + timedelta(minutes=2), "fixture-outcomes", 0,
    )
    return plan, receipt, outcome


def test_receipt_checks_missing_late_and_misordered_features():
    plan, receipt, _ = _receipts()
    first, second = receipt.features
    assert validate_issue(plan, receipt) == validate_issue(plan, replace(receipt, features=(second, first)))
    with pytest.raises(ValueError, match="match the frozen plan"):
        validate_issue(plan, replace(receipt, features=(first, first)))
    with pytest.raises(ValueError, match="unavailable at the cutoff"):
        late = replace(first, available_at=T0 + timedelta(seconds=1))
        validate_issue(plan, replace(receipt, features=(late, second)))
    with pytest.raises(ValueError, match="unavailable at the cutoff"):
        misordered = replace(first, event_at=T0 + timedelta(seconds=1))
        validate_issue(plan, replace(receipt, features=(misordered, second)))
    with pytest.raises(ValueError, match="timezone-aware"):
        validate_issue(plan, replace(receipt, issued_at=T0.replace(tzinfo=None)))


def test_replay_and_synthetic_receipts_never_become_prospective_results():
    plan, synthetic, outcome = _receipts()
    synthetic_result = validate_follow_up(plan, synthetic, None, outcome)
    replay_result = validate_follow_up(plan, replace(synthetic, mode="REPLAY"), None, outcome)
    assert synthetic_result.scope == "SYNTHETIC_ONLY"
    assert replay_result.scope == "REPLAY_ONLY"
    assert not replay_result.scoring_candidate and not synthetic_result.scoring_candidate


def test_live_precheck_requires_witness_first_and_linked_outcome_identity():
    plan, synthetic, outcome = _receipts()
    live = replace(synthetic, mode="LIVE")
    with pytest.raises(ValueError, match="external witness receipt"):
        validate_follow_up(plan, live, None, outcome)
    witness = WitnessReceipt(validate_issue(plan, live), T0 + timedelta(seconds=4), plan.witness_source_id)
    assert validate_follow_up(plan, live, witness, None).follow_up == "PENDING"
    assert validate_follow_up(plan, live, witness, outcome).scoring_candidate
    with pytest.raises(ValueError, match="Witness does not bind"):
        validate_follow_up(plan, replace(live, probability=.3), witness, outcome)
    with pytest.raises(ValueError, match="Outcome identity"):
        validate_follow_up(plan, live, witness, replace(outcome, subject_id="X/Y"))
    with pytest.raises(ValueError, match="occur after issuance"):
        validate_follow_up(plan, live, witness, replace(outcome, event_at=witness.frozen_at))
    with pytest.raises(ValueError, match="does not match the frozen plan"):
        validate_issue(plan, replace(live, model_sha256="b" * 64))


def test_censored_follow_up_remains_outside_binary_scoring():
    plan, receipt, outcome = _receipts()
    censored = replace(outcome, status="RIGHT_CENSORED", value=None, censoring_reason="stream observation ended")
    result = validate_follow_up(plan, receipt, None, censored)
    assert result.follow_up == "RIGHT_CENSORED"
    assert not result.scoring_candidate
    with pytest.raises(ValueError, match="cannot be encoded"):
        validate_follow_up(plan, receipt, None, replace(censored, value=0))


@pytest.mark.parametrize(
    ("race_id", "year", "ledger_state", "expected"),
    [
        ("2025-12", 2025, "missing", "ADV-02E"),
        ("2025-23", 2025, "unused", "ADV-02F"),
        ("2026-01", 2026, "unused", "ADV-02F"),
        ("private-alias", 2025, "unused", "ADV-02F"),
        ("2025-R12", 2025, "exhausted", "ADV-02D"),
    ],
)
def test_observed_exposure_prohibitions_stop_before_any_metrics(
    tmp_path, monkeypatch, race_id, year, ledger_state, expected,
):
    from apex.validation import model_evaluators as evaluators
    from apex.validation.historical_splits import HoldoutIsolationLedger

    def unexpected_dispatch(*args, **kwargs):
        pytest.fail("Observed evaluation reached a metrics engine after a blocked preflight")

    monkeypatch.setitem(evaluators.EVALUATOR_DISPATCH, "next_lap_time", unexpected_dispatch)
    ledger = None if ledger_state == "missing" else HoldoutIsolationLedger(tmp_path / "fixture-exposure.sqlite")
    if ledger_state == "exhausted":
        for index in range(3):
            ledger.record_touch("next_lap_time", str(index), "fixture", str(index), {"2025-12"})
        before = ledger.db_path.read_bytes()
    report = evaluators.validate_model_predictions(
        "next_lap_time", pd.DataFrame({"race_id": [race_id], "season": [year]}),
        "fixture", "1", "OBSERVED", holdout_ledger=ledger,
    )
    assert report.recommended_state == "FAILED_VALIDATION"
    assert report.provenance == "UNAVAILABLE"
    assert report.sample_size == 0
    assert report.metrics == report.calibration == report.invariants == report.baseline_comparisons == {}
    assert {defect["defect_id"] for defect in report.defects} == {expected}
    if ledger_state == "exhausted":
        assert ledger.db_path.read_bytes() == before


def test_v5_runner_refuses_missing_custody_before_opening_development_data(tmp_path, monkeypatch):
    from scripts import run_v4_1_v5_real_validation as runner

    def unexpected_store():
        pytest.fail("Validation opened a store before verifying custody evidence")

    monkeypatch.setattr(runner.settings, "apex_registry_dir", tmp_path)
    monkeypatch.setattr(runner, "DuckStore", unexpected_store)
    monkeypatch.setattr(runner, "SQLiteStore", unexpected_store)
    with pytest.raises(FileNotFoundError, match="Existing holdout exposure ledger"):
        runner.main()
    assert not (tmp_path / "dev_validation_holdout_ledger.sqlite").exists()


def test_existing_ledger_reopen_cannot_replace_removed_custody_file(tmp_path):
    import sqlite3

    from apex.validation.historical_splits import HoldoutIsolationLedger

    path = tmp_path / "fixture-exposure.sqlite"
    HoldoutIsolationLedger(path)
    ledger = HoldoutIsolationLedger(path, create=False)
    path.rename(tmp_path / "custody-evidence-preserved.sqlite")
    with pytest.raises(sqlite3.OperationalError):
        ledger.record_touch("fixture", "key", "id", "version", {"2025-02"}, reserve_only=True)
    assert not path.exists()
