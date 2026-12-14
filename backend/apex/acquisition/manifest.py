from __future__ import annotations

import hashlib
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


def classify_exception(exc: Exception) -> str:
    msg = str(exc).lower()
    if "401" in msg or "403" in msg or "unauthorized" in msg or "forbidden" in msg:
        return FailureClass.AUTH_REQUIRED
    if "429" in msg or "rate limit" in msg or "too many requests" in msg:
        return FailureClass.RATE_LIMIT
    if "404" in msg or "not found" in msg or "no data" in msg or "session not available" in msg:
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
