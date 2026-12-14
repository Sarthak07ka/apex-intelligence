from __future__ import annotations

import abc
import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

import httpx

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
    """
    Incremental REST polling adapter supporting all 8 OpenF1 telemetry/timing channels:
    position, intervals, race_control, weather, stints, pit, car_data, location.
    Handles authentication expiry (401/403), exponential reconnect backoff, and cursor state.
    Honest status: requires authorised OpenF1 live token + active official GP session.
    """

    provider_name = "openf1_live"
    is_emulated = False

    def __init__(self, session_key: int | str = "latest", include_telemetry: bool = True) -> None:
        self.client = OpenF1Client()
        self.session_key = session_key
        self.include_telemetry = include_telemetry
        self._cursors: Dict[str, Optional[str]] = {
            "position": None,
            "intervals": None,
            "race_control": None,
            "weather": None,
            "car_data": None,
            "location": None,
        }
        self._seen_stint_keys: set[tuple] = set()
        self._seen_pit_keys: set[tuple] = set()
        self._session_meta: Optional[Dict[str, Any]] = None
        self._last_ok_ts: Optional[float] = None
        self._last_error: Optional[str] = None
        self._auth_expired: bool = False
        self._consecutive_failures: int = 0
        self._next_retry_wall: float = 0.0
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
                self._auth_expired = False
            except httpx.HTTPStatusError as exc:
                self._last_error = f"HTTP {exc.response.status_code}"
                if exc.response.status_code in (401, 403):
                    self._auth_expired = True
                self._session_meta = {}
            except Exception as exc:
                self._last_error = str(exc)
                self._session_meta = {}
        return self._session_meta

    def poll_events(self) -> List[Dict[str, Any]]:
        now = time.monotonic()
        if self._auth_expired or now < self._next_retry_wall:
            return []

        meta = self.get_session_metadata()
        sk = meta.get("session_key") or self.session_key
        events: List[Dict[str, Any]] = []
        try:
            # 1. Incremental timestamped streams
            timed_channels = [
                ("position", self.client.fetch_position),
                ("intervals", self.client.fetch_intervals),
                ("race_control", self.client.fetch_race_control),
                ("weather", self.client.fetch_weather),
            ]
            if self.include_telemetry:
                timed_channels.extend([
                    ("car_data", self.client.fetch_car_data),
                    ("location", self.client.fetch_location),
                ])
            for ch, fn in timed_channels:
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

            # 2. Cumulative differential channels (stints & pit)
            ingest_ts = utc_iso()
            for st in self.client.fetch_stints(sk):
                sk_tup = (st.get("driver_number"), st.get("stint_number"), st.get("lap_end"))
                if sk_tup not in self._seen_stint_keys:
                    self._seen_stint_keys.add(sk_tup)
                    self._seq += 1
                    events.append({"channel": "stints", "event_ts": f"{ingest_ts}:{sk_tup}", "ingest_ts": ingest_ts, "seq": self._seq, "payload": st})

            for pt in self.client.fetch_pit(sk):
                pk_tup = (pt.get("driver_number"), pt.get("lap_number"))
                if pk_tup not in self._seen_pit_keys:
                    self._seen_pit_keys.add(pk_tup)
                    self._seq += 1
                    events.append({"channel": "pit", "event_ts": str(pt.get("date") or ingest_ts), "ingest_ts": ingest_ts, "seq": self._seq, "payload": pt})

            self._last_ok_ts = time.time()
            self._last_error = None
            self._consecutive_failures = 0
            self._next_retry_wall = 0.0
        except httpx.HTTPStatusError as exc:
            self._last_error = f"HTTP {exc.response.status_code}"
            if exc.response.status_code in (401, 403):
                self._auth_expired = True
            else:
                self._consecutive_failures += 1
                self._next_retry_wall = now + min(60.0, 2.0 ** min(5, self._consecutive_failures))
        except Exception as exc:
            self._last_error = str(exc)
            self._consecutive_failures += 1
            self._next_retry_wall = now + min(60.0, 2.0 ** min(5, self._consecutive_failures))
        return events

    def health(self) -> Dict[str, Any]:
        age = round(time.time() - self._last_ok_ts, 2) if self._last_ok_ts else None
        return {
            "provider": self.provider_name,
            "is_emulated": False,
            "is_live_provider_verified": False,
            "auth_expired": self._auth_expired,
            "consecutive_failures": self._consecutive_failures,
            "connected": (not self._auth_expired) and (self._last_error is None) and (self._last_ok_ts is not None),
            "last_ok_age_s": age,
            "last_error": self._last_error,
            "supported_channels": ["position", "intervals", "race_control", "weather", "stints", "pit", "car_data", "location"],
        }
