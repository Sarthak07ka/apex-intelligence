from __future__ import annotations

import math
import threading
from typing import Any, Optional


def sanitize_nonfinite_json(obj: Any) -> Any:
    """Recursively converts NaN/Inf floats into None so coordinates & stats serialize cleanly as strict JSON."""
    if isinstance(obj, float):
        return obj if math.isfinite(obj) else None
    if isinstance(obj, dict):
        return {k: sanitize_nonfinite_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [sanitize_nonfinite_json(v) for v in obj]
    return obj

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.live.stream_processor import LiveStreamProcessor

_lock = threading.Lock()
_sqlite: Optional[SQLiteStore] = None
_duck: Optional[DuckStore] = None
_live_processor: Optional[LiveStreamProcessor] = None


def get_sqlite() -> SQLiteStore:
    global _sqlite
    if _sqlite is None:
        with _lock:
            if _sqlite is None:
                _sqlite = SQLiteStore()
    return _sqlite


def get_duck() -> DuckStore:
    global _duck
    if _duck is None:
        with _lock:
            if _duck is None:
                _duck = DuckStore()
    return _duck


def get_live_processor() -> Optional[LiveStreamProcessor]:
    return _live_processor


def set_live_processor(proc: Optional[LiveStreamProcessor]) -> None:
    global _live_processor
    with _lock:
        _live_processor = proc
