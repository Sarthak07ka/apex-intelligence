from __future__ import annotations

import abc
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional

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
    Features recoverable authentication (token_refresh_fn on 401/403), exponential reconnect backoff,
    resumable cursor checkpoints, and automatic session transition resets.
    """

    provider_name = "openf1_live"
    is_emulated = False

    def __init__(
        self,
        session_key: int | str = "latest",
        include_telemetry: bool = True,
        token_refresh_fn: Optional[Callable[[], Optional[str]]] = None,
        client: Optional[OpenF1Client] = None,
    ) -> None:
        self.client = client or OpenF1Client()
        self.session_key = session_key
        self.include_telemetry = include_telemetry
        self.token_refresh_fn = token_refresh_fn
        self._cursors: Dict[str, Optional[str]] = self._fresh_cursors()
        self._seen_stint_keys: set[tuple] = set()
        self._seen_pit_keys: set[tuple] = set()
        self._session_meta: Optional[Dict[str, Any]] = None
        self._active_session_key: Optional[str] = None
        self._last_ok_ts: Optional[float] = None
        self._last_error: Optional[str] = None
        self._auth_expired: bool = False
        self._auth_refresh_attempts: int = 0
        self._session_transitions: int = 0
        self._consecutive_failures: int = 0
        self._next_retry_wall: float = 0.0
        self._seq = 0

    @staticmethod
    def _fresh_cursors() -> Dict[str, Optional[str]]:
        return {
            "position": None,
            "intervals": None,
            "race_control": None,
            "weather": None,
            "car_data": None,
            "location": None,
        }

    def checkpoint_cursors(self) -> Dict[str, Any]:
        """Exports resumable provider cursor & session snapshot for crash/reconnect recovery."""
        return {
            "active_session_key": self._active_session_key,
            "cursors": dict(self._cursors),
            "seen_stint_keys": [list(k) for k in self._seen_stint_keys],
            "seen_pit_keys": [list(k) for k in self._seen_pit_keys],
            "seq": self._seq,
        }

    def restore_cursors(self, state: Dict[str, Any]) -> None:
        """Restores incremental cursors after reconnect without re-ingesting full history."""
        if not state:
            return
        self._active_session_key = state.get("active_session_key")
        for ch, cur in (state.get("cursors") or {}).items():
            if ch in self._cursors:
                self._cursors[ch] = cur
        self._seen_stint_keys = {tuple(k) for k in state.get("seen_stint_keys") or []}
        self._seen_pit_keys = {tuple(k) for k in state.get("seen_pit_keys") or []}
        self._seq = int(state.get("seq") or self._seq)

    def attempt_auth_recovery(self) -> bool:
        """Attempts automatic Bearer token refresh via token_refresh_fn when 401/403 occurs."""
        if self.token_refresh_fn is None:
            return False
        try:
            new_token = self.token_refresh_fn()
            if new_token:
                if hasattr(self.client, "client") and hasattr(self.client.client, "headers"):
                    self.client.client.headers["Authorization"] = f"Bearer {new_token}"
                if hasattr(self.client, "api_key"):
                    self.client.api_key = new_token
                self._auth_expired = False
                self._auth_refresh_attempts += 1
                self._consecutive_failures = 0
                self._next_retry_wall = 0.0
                self._last_error = None
                return True
        except Exception as exc:
            self._last_error = f"Auth recovery failed: {exc}"
        return False

    def get_session_metadata(self, force_refresh: bool = False) -> Dict[str, Any]:
        if self._session_meta is None or force_refresh:
            try:
                if self.session_key == "latest":
                    meta = self.client.fetch_latest_session() or {}
                else:
                    fetch_session = getattr(self.client, "fetch_session", None)
                    if callable(fetch_session):
                        meta = fetch_session(self.session_key) or {}
                    else:
                        # Compatibility fallback for minimal/legacy clients exposing only fetch_sessions
                        sessions = self.client.fetch_sessions()
                        meta = next(
                            (s for s in sessions if str(s.get("session_key")) == str(self.session_key)), {}
                        )
                self._session_meta = meta
                self._last_ok_ts = time.time()
                self._last_error = None
                self._auth_expired = False
            except httpx.HTTPStatusError as exc:
                self._last_error = f"HTTP {exc.response.status_code}"
                if exc.response.status_code in (401, 403):
                    self._auth_expired = True
                    if self.attempt_auth_recovery():
                        return self.get_session_metadata(force_refresh=True)
                self._session_meta = self._session_meta or {}
            except Exception as exc:
                self._last_error = str(exc)
                self._session_meta = self._session_meta or {}
        return self._session_meta

    def poll_events(self) -> List[Dict[str, Any]]:
        now = time.monotonic()
        if self._auth_expired:
            if not self.attempt_auth_recovery():
                return []
        if now < self._next_retry_wall:
            return []

        events: List[Dict[str, Any]] = []
        # Check for session transitions when polling 'latest'
        prev_sk = self._active_session_key
        meta = self.get_session_metadata(force_refresh=(self.session_key == "latest" and prev_sk is not None))
        sk = str(meta.get("session_key") or self.session_key)
        if prev_sk is not None and sk != prev_sk:
            self._cursors = self._fresh_cursors()
            self._seen_stint_keys.clear()
            self._seen_pit_keys.clear()
            self._session_transitions += 1
            self._seq += 1
            events.append(
                {
                    "channel": "session_transition",
                    "event_ts": utc_iso(),
                    "ingest_ts": utc_iso(),
                    "seq": self._seq,
                    "payload": {"previous_session_key": prev_sk, "new_session_key": sk, "session_name": meta.get("session_name")},
                }
            )
        self._active_session_key = sk

        try:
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
                if self.attempt_auth_recovery():
                    return events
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
            "active_session_key": self._active_session_key,
            "auth_expired": self._auth_expired,
            "auth_refresh_attempts": self._auth_refresh_attempts,
            "session_transitions": self._session_transitions,
            "consecutive_failures": self._consecutive_failures,
            "connected": (not self._auth_expired) and (self._last_error is None) and (self._last_ok_ts is not None),
            "last_ok_age_s": age,
            "last_error": self._last_error,
            "supported_channels": ["position", "intervals", "race_control", "weather", "stints", "pit", "car_data", "location"],
        }
