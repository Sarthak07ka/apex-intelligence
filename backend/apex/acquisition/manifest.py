from __future__ import annotations

import hashlib
import re
import time
from dataclasses import dataclass
from typing import Callable, Optional, TypeVar

from apex.db.sqlite_store import SQLiteStore

T = TypeVar("T")


class FailureClass:
    TRANSIENT = "TRANSIENT"
    RATE_LIMIT = "RATE_LIMIT"
    PERMANENT_UNAVAILABLE = "PERMANENT_UNAVAILABLE"
    AUTH_REQUIRED = "AUTH_REQUIRED"
    DATA_INVALID = "DATA_INVALID"


def _extract_http_status(exc: Exception) -> Optional[int]:
    resp = getattr(exc, "response", None)
    if resp is not None:
        code = getattr(resp, "status_code", None)
        if isinstance(code, int):
            return code
    code = getattr(exc, "status_code", None)
    if isinstance(code, int):
        return code
    return None


def classify_exception(exc: Exception) -> str:
    status_code = _extract_http_status(exc)
    if status_code is not None:
        if status_code in (401, 403):
            return FailureClass.AUTH_REQUIRED
        if status_code == 429:
            return FailureClass.RATE_LIMIT
        if status_code in (404, 410):
            return FailureClass.PERMANENT_UNAVAILABLE
        if status_code in (400, 422):
            return FailureClass.DATA_INVALID
        if status_code >= 500 or status_code == 408:
            return FailureClass.TRANSIENT

    msg = str(exc).lower()
    if (
        re.search(r"\b401\b|\b403\b", msg)
        or "unauthorized" in msg
        or "forbidden" in msg
    ):
        return FailureClass.AUTH_REQUIRED
    if re.search(r"\b429\b", msg) or "rate limit" in msg or "too many requests" in msg:
        return FailureClass.RATE_LIMIT
    # Recent or unpublished sessions returning empty payloads MUST be retried later.
    if (
        "empty" in msg
        or "published yet" in msg
        or "not available yet" in msg
        or "no lap data available yet" in msg
    ):
        return FailureClass.TRANSIENT
    if (
        re.search(r"\b404\b|\b410\b", msg)
        or "not found" in msg
        or "session not available" in msg
    ):
        return FailureClass.PERMANENT_UNAVAILABLE
    if "validation" in msg or "schema" in msg or "json" in msg:
        return FailureClass.DATA_INVALID
    return FailureClass.TRANSIENT


def sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


@dataclass
class RetryPolicy:
    max_attempts: int = 4
    base_delay_s: float = 1.0
    max_delay_s: float = 20.0

    def execute(self, fn: Callable[[], T]) -> T:
        last_exc: Optional[Exception] = None
        for attempt in range(1, self.max_attempts + 1):
            try:
                return fn()
            except Exception as exc:
                last_exc = exc
                fclass = classify_exception(exc)
                if fclass in (FailureClass.PERMANENT_UNAVAILABLE, FailureClass.AUTH_REQUIRED):
                    raise
                if attempt >= self.max_attempts:
                    raise
                delay = min(self.max_delay_s, self.base_delay_s * (2 ** (attempt - 1)))
                if fclass == FailureClass.RATE_LIMIT:
                    delay = min(self.max_delay_s, delay * 2.0)
                time.sleep(delay)
        assert last_exc is not None
        raise last_exc


class AcquisitionTracker:
    """Persistent task manifest + worker heartbeat manager."""

    def __init__(self, sqlite: SQLiteStore, worker_id: str = "acq-worker-1") -> None:
        self.sqlite = sqlite
        self.worker_id = worker_id

    def is_completed(self, task_key: str) -> bool:
        entry = self.sqlite.get_manifest_entry(task_key)
        return bool(entry and entry["status"] == "COMPLETED")

    def is_permanently_unavailable(self, task_key: str) -> bool:
        entry = self.sqlite.get_manifest_entry(task_key)
        return bool(
            entry
            and entry["status"] == "FAILED"
            and entry.get("failure_class") == FailureClass.PERMANENT_UNAVAILABLE
        )

    def heartbeat(self, status: str, current_task: Optional[str] = None, metrics: Optional[dict] = None) -> None:
        self.sqlite.record_heartbeat(
            worker_id=self.worker_id,
            worker_type="acquisition",
            status=status,
            current_task=current_task,
            metrics=metrics or {},
        )

    def mark_running(self, task_key: str, source: str, season: int, round_number: int, session_code: str, channel: str) -> int:
        existing = self.sqlite.get_manifest_entry(task_key)
        attempts = (existing["attempts"] + 1) if existing else 1
        self.sqlite.upsert_manifest(
            task_key=task_key,
            source=source,
            season=season,
            round_number=round_number,
            session_code=session_code,
            channel=channel,
            status="RUNNING",
            attempts=attempts,
        )
        return attempts

    def reclaim_stale_running(self, max_age_s: int = 1800) -> int:
        """Expire stale RUNNING leases so crashed worker tasks become retryable."""
        return self.sqlite.reclaim_stale_manifest_running(max_age_s=max_age_s)

    def mark_completed(
        self,
        task_key: str,
        source: str,
        season: int,
        round_number: int,
        session_code: str,
        channel: str,
        attempts: int,
        record_count: int,
        bytes_size: int = 0,
        checksum: Optional[str] = None,
    ) -> None:
        if record_count <= 0:
            raise ValueError(
                f"Cannot mark manifest task {task_key!r} COMPLETED with record_count={record_count}"
            )
        self.sqlite.upsert_manifest(
            task_key=task_key,
            source=source,
            season=season,
            round_number=round_number,
            session_code=session_code,
            channel=channel,
            status="COMPLETED",
            attempts=attempts,
            checksum=checksum,
            record_count=record_count,
            bytes_size=bytes_size,
        )

    def mark_failed(
        self,
        task_key: str,
        source: str,
        season: int,
        round_number: int,
        session_code: str,
        channel: str,
        attempts: int,
        exc: Exception,
    ) -> str:
        fclass = classify_exception(exc)
        self.sqlite.upsert_manifest(
            task_key=task_key,
            source=source,
            season=season,
            round_number=round_number,
            session_code=session_code,
            channel=channel,
            status="FAILED",
            attempts=attempts,
            failure_class=fclass,
            last_error=str(exc)[:500],
        )
        return fclass
