from __future__ import annotations

import abc
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from apex.acquisition.openf1_client import OpenF1Client


def utc_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class LiveStreamProvider(abc.ABC):
    """Provider-agnostic interface for real-time or emulated Formula 1 data streams."""

    provider_name: str = "abstract"
    is_emulated: bool = False

    @abc.abstractmethod
    def get_session_metadata(self) -> Dict[str, Any]:
        ...

    @abc.abstractmethod
    def poll_events(self) -> List[Dict[str, Any]]:
        """Returns normalized event dicts: {channel, event_ts, ingest_ts, seq, payload}."""
        ...

    @abc.abstractmethod
    def health(self) -> Dict[str, Any]:
        ...


class OpenF1LiveProvider(LiveStreamProvider):
    """Incremental REST/polling adapter for OpenF1 live sessions (2023-2027+)."""

    provider_name = "openf1_live"
    is_emulated = False

    def __init__(self, session_key: int | str = "latest") -> None:
        self.client = OpenF1Client()
        self.session_key = session_key
        self._cursors: Dict[str, Optional[str]] = {
            "position": None,
            "intervals": None,
            "race_control": None,
            "weather": None,
        }
        self._session_meta: Optional[Dict[str, Any]] = None
        self._last_ok_ts: Optional[float] = None
        self._last_error: Optional[str] = None
        self._seq = 0

    def get_session_metadata(self) -> Dict[str, Any]:
        if self._session_meta is None:
            try:
                if self.session_key == "latest":
                    self._session_meta = self.client.fetch_latest_session() or {}
                else:
                    sessions = self.client.fetch_sessions()
                    self._session_meta = next(
                        (s for s in sessions if str(s.get("session_key")) == str(self.session_key)), {}
                    )
                self._last_ok_ts = time.time()
                self._last_error = None
            except Exception as exc:
                self._last_error = str(exc)
                self._session_meta = {}
        return self._session_meta

    def poll_events(self) -> List[Dict[str, Any]]:
        meta = self.get_session_metadata()
        sk = meta.get("session_key") or self.session_key
        events: List[Dict[str, Any]] = []
        try:
            for ch, fn in [
                ("position", self.client.fetch_position),
                ("intervals", self.client.fetch_intervals),
                ("race_control", self.client.fetch_race_control),
                ("weather", self.client.fetch_weather),
            ]:
                rows = fn(sk, date_gt=self._cursors[ch])
                ingest_ts = utc_iso()
                for r in rows:
                    self._seq += 1
                    ev_ts = str(r.get("date") or ingest_ts)
                    if self._cursors[ch] is None or ev_ts > self._cursors[ch]:
                        self._cursors[ch] = ev_ts
                    events.append(
                        {
                            "channel": ch,
                            "event_ts": ev_ts,
                            "ingest_ts": ingest_ts,
                            "seq": self._seq,
                            "payload": r,
                        }
                    )
            self._last_ok_ts = time.time()
            self._last_error = None
        except Exception as exc:
            self._last_error = str(exc)
        return events

    def health(self) -> Dict[str, Any]:
        age = round(time.time() - self._last_ok_ts, 2) if self._last_ok_ts else None
        return {
            "provider": self.provider_name,
            "is_emulated": False,
            "connected": self._last_error is None and self._last_ok_ts is not None,
            "last_ok_age_s": age,
            "last_error": self._last_error,
        }
