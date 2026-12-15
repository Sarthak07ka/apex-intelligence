"""Regression checks for persistent operational holdout exposure."""
from apex.validation.historical_splits import HoldoutIsolationLedger
from apex.validation.synthetic_fixtures import CLEAN_FIXTURE_BUILDERS
from apex.validation.model_evaluators import validate_model_predictions


def test_ledger_counts_race_exposure_across_families(tmp_path):
    ledger = HoldoutIsolationLedger(tmp_path / 'holdout.sqlite')
    races = {'2025-R01', '2025-R02'}
    first = ledger.record_touch('overtaking_multi_horizon', 'signature-a', 'm1', '1', race_ids=races, max_allowed_touches=1)
    second = ledger.record_touch('next_lap_time', 'signature-b', 'm2', '1', race_ids={'2025-R01'}, max_allowed_touches=1)
    assert first['limit_exceeded'] is False
    assert second['limit_exceeded'] is True
    assert second['overused_races'] == ['2025-R01']


def test_observed_claim_without_ledger_fails_closed():
    df = CLEAN_FIXTURE_BUILDERS['overtaking_multi_horizon']()
    report = validate_model_predictions('overtaking_multi_horizon', df, 'test', '1', provenance='OBSERVED')
    assert report.recommended_state == 'FAILED_VALIDATION'
    assert any(d['defect_id'] == 'ADV-02E' for d in report.defects)
