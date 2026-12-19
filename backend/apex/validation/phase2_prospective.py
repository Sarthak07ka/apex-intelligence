"""Deterministic preflight for proposed prospective forecast receipts.

The study's explicitly declared feature names, clocks and model provenance must
be supplied by the registration process. These checks do not authenticate a
witness, start scoring, or grant approval to issue a forecast.
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal


Mode = Literal["LIVE", "REPLAY", "SYNTHETIC"]
Scope = Literal["PROSPECTIVE_CHRONOLOGY_PRECHECK", "REPLAY_ONLY", "SYNTHETIC_ONLY"]
Outcome = Literal["OBSERVED", "RIGHT_CENSORED"]
Scalar = bool | int | float | str
_SHA256 = re.compile(r"[0-9a-f]{64}")


@dataclass(frozen=True)
class ProspectivePlan:
    study_id: str
    target_id: str
    horizon_id: str
    model_version: str
    model_sha256: str
    source_manifest_id: str
    required_features: frozenset[str]
    witness_source_id: str


@dataclass(frozen=True)
class FeatureSnapshot:
    name: str
    value: Scalar
    event_at: datetime
    available_at: datetime
    source_id: str


@dataclass(frozen=True)
class ForecastReceipt:
    forecast_id: str
    study_id: str
    target_id: str
    horizon_id: str
    stream_id: str
    subject_id: str
    mode: Mode
    model_version: str
    model_sha256: str
    source_manifest_id: str
    cutoff_at: datetime
    issued_at: datetime
    features: tuple[FeatureSnapshot, ...]
    probability: float | None
    interval: tuple[float, float] | None = None
    abstention_reason: str | None = None


@dataclass(frozen=True)
class WitnessReceipt:
    forecast_sha256: str
    frozen_at: datetime
    source_id: str


@dataclass(frozen=True)
class OutcomeReceipt:
    forecast_id: str
    target_id: str
    horizon_id: str
    stream_id: str
    subject_id: str
    status: Outcome
    event_at: datetime
    available_at: datetime
    source_id: str
    value: int | None = None
    censoring_reason: str | None = None


@dataclass(frozen=True)
class ProspectivePreflight:
    receipt_sha256: str
    scope: Scope
    follow_up: Literal["PENDING", "OBSERVED", "RIGHT_CENSORED"]
    scoring_candidate: bool


def _clock(value: datetime, label: str) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{label} must be a timezone-aware timestamp")
    return value.astimezone(timezone.utc)


def _required_ids(**values: str) -> None:
    for label, value in values.items():
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{label} must be present")


def _probability(value: float | None) -> bool:
    return type(value) in (int, float) and 0 <= value <= 1


def _digest(receipt: ForecastReceipt, cutoff: datetime, issued: datetime) -> str:
    payload = {
        "schema": "apex-prospective-preflight-v1",
        "forecast_id": receipt.forecast_id,
        "study_id": receipt.study_id,
        "target_id": receipt.target_id,
        "horizon_id": receipt.horizon_id,
        "stream_id": receipt.stream_id,
        "subject_id": receipt.subject_id,
        "mode": receipt.mode,
        "model_version": receipt.model_version,
        "model_sha256": receipt.model_sha256,
        "source_manifest_id": receipt.source_manifest_id,
        "cutoff_at": cutoff.isoformat(),
        "issued_at": issued.isoformat(),
        "features": [
            {
                "name": feature.name,
                "value": feature.value,
                "event_at": feature.event_at.astimezone(timezone.utc).isoformat(),
                "available_at": feature.available_at.astimezone(timezone.utc).isoformat(),
                "source_id": feature.source_id,
            }
            for feature in sorted(receipt.features, key=lambda item: item.name)
        ],
        "probability": receipt.probability,
        "interval": receipt.interval,
        "abstention_reason": receipt.abstention_reason,
    }
    data = json.dumps(payload, allow_nan=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


def validate_issue(plan: ProspectivePlan, receipt: ForecastReceipt) -> str:
    """Validate the information cutoff and return a digest for external witnessing."""
    _required_ids(
        forecast_id=receipt.forecast_id,
        stream_id=receipt.stream_id,
        subject_id=receipt.subject_id,
        study_id=plan.study_id,
        target_id=plan.target_id,
        horizon_id=plan.horizon_id,
        model_version=plan.model_version,
        source_manifest_id=plan.source_manifest_id,
        witness_source_id=plan.witness_source_id,
    )
    if (receipt.study_id, receipt.target_id, receipt.horizon_id) != (plan.study_id, plan.target_id, plan.horizon_id):
        raise ValueError("Forecast is outside the preregistered study/target/horizon")
    if (receipt.model_version, receipt.model_sha256, receipt.source_manifest_id) != (
        plan.model_version, plan.model_sha256, plan.source_manifest_id,
    ) or not _SHA256.fullmatch(receipt.model_sha256):
        raise ValueError("Forecast model or source manifest does not match the frozen plan")
    if receipt.mode not in ("LIVE", "REPLAY", "SYNTHETIC"):
        raise ValueError("Unknown forecast mode")

    cutoff = _clock(receipt.cutoff_at, "cutoff")
    issued = _clock(receipt.issued_at, "issuance")
    if cutoff > issued:
        raise ValueError("Forecast cutoff follows issuance")

    included = {feature.name for feature in receipt.features}
    if len(receipt.features) != len(included) or not included or included != plan.required_features:
        raise ValueError("Features must be unique and match the frozen plan")
    for feature in receipt.features:
        _required_ids(feature_name=feature.name, feature_source_id=feature.source_id)
        event = _clock(feature.event_at, "feature event")
        available = _clock(feature.available_at, "feature availability")
        if not event <= available <= cutoff:
            raise ValueError(f"Feature {feature.name} was unavailable at the cutoff")
        value = feature.value
        if type(value) not in (bool, int, float, str) or type(value) is float and not math.isfinite(value):
            raise ValueError(f"Feature {feature.name} has an invalid recorded value")

    if receipt.abstention_reason is not None:
        _required_ids(abstention_reason=receipt.abstention_reason)
        if receipt.probability is not None or receipt.interval is not None:
            raise ValueError("An abstention cannot carry a probability or interval")
    elif not _probability(receipt.probability):
        raise ValueError("A forecast probability must lie between zero and one")
    if receipt.interval is not None:
        low, high = receipt.interval
        if not _probability(low) or not _probability(high) or not low <= receipt.probability <= high:
            raise ValueError("Forecast interval is invalid for its probability")
    return _digest(receipt, cutoff, issued)


def validate_follow_up(
    plan: ProspectivePlan,
    forecast: ForecastReceipt,
    witness: WitnessReceipt | None,
    outcome: OutcomeReceipt | None,
) -> ProspectivePreflight:
    """Check linked evidence. Scoring is reserved for a separate approved evaluator."""
    digest = validate_issue(plan, forecast)
    scope: Scope = {
        "LIVE": "PROSPECTIVE_CHRONOLOGY_PRECHECK",
        "REPLAY": "REPLAY_ONLY",
        "SYNTHETIC": "SYNTHETIC_ONLY",
    }[forecast.mode]
    issued = _clock(forecast.issued_at, "issuance")
    frozen = None
    if witness is not None:
        if witness.source_id != plan.witness_source_id or witness.forecast_sha256 != digest:
            raise ValueError("Witness does not bind the registered forecast receipt")
        frozen = _clock(witness.frozen_at, "witness freeze")
        if frozen < issued:
            raise ValueError("Witness freeze predates the issued receipt")
    if forecast.mode == "LIVE" and witness is None:
        raise ValueError("A live chronology precheck requires an external witness receipt")
    if outcome is None:
        return ProspectivePreflight(digest, scope, "PENDING", False)
    if (outcome.forecast_id, outcome.target_id, outcome.horizon_id, outcome.stream_id, outcome.subject_id) != (
        forecast.forecast_id, forecast.target_id, forecast.horizon_id, forecast.stream_id, forecast.subject_id,
    ):
        raise ValueError("Outcome identity does not match its forecast")
    _required_ids(outcome_source_id=outcome.source_id)
    event = _clock(outcome.event_at, "outcome event")
    available = _clock(outcome.available_at, "outcome availability")
    if not (frozen or issued) < event <= available:
        raise ValueError("Outcome must occur after issuance and any witnessed freeze")
    if outcome.status == "OBSERVED":
        if type(outcome.value) is not int or outcome.value not in (0, 1) or outcome.censoring_reason is not None:
            raise ValueError("An observed outcome requires an explicit binary event or non-event")
    elif outcome.status == "RIGHT_CENSORED":
        if outcome.value is not None:
            raise ValueError("A censored outcome cannot be encoded as an event or non-event")
        _required_ids(censoring_reason=outcome.censoring_reason)
    else:
        raise ValueError("Unknown outcome status")
    return ProspectivePreflight(
        digest,
        scope,
        outcome.status,
        forecast.mode == "LIVE" and outcome.status == "OBSERVED" and forecast.abstention_reason is None,
    )
