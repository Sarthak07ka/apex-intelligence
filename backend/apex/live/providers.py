from __future__ import annotations

import abc
import time
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx

from apex.acquisition.manifest import RetryPolicy
from apex.acquisition.openf1_client import OpenF1Client

# Session lifecycle states reported by the live provider.
SESSION_LIVE = "LIVE"
SESSION_UPCOMING = "UPCOMING"
SESSION_ENDED = "ENDED"
SESSION_NO_SESSION = "NO_SESSION"
SESSION_UNKNOWN = "UNKNOWN"

# Error categories exposed via health() so callers can distinguish credential
# problems from upstream/network failures.
ERROR_AUTH = "auth"
ERROR_RATE_LIMIT = "rate_limit"
ERROR_NOT_FOUND = "not_found"
ERROR_NETWORK = "network"
ERROR_PROVIDER = "provider_error"

# The provider is considered stale if a poll cycle has not succeeded recently.
PROVIDER_STALE_AFTER_S = 30.0


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso() -> str:
    return _utc_now().isoformat()


def parse_utc(value: Any) -> Optional[datetime]:
    """Best-effort parsing of OpenF1 ISO timestamps into aware UTC datetimes."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        dt = value
    elif isinstance(value, str):
        raw = value.strip()
        if not raw:
            return None
        if raw.endswith(("Z", "z")):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return None
    else:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def evaluate_session_phase(meta: Optional[Dict[str, Any]], now: Optional[datetime] = None) -> str:
    """Classifies a session as LIVE / UPCOMING / ENDED / NO_SESSION / UNKNOWN."""
    if not meta or meta.get("session_key") is None:
        return SESSION_NO_SESSION
    start = parse_utc(meta.get("date_start"))
    end = parse_utc(meta.get("date_end"))
    if start is None or end is None:
        return SESSION_UNKNOWN
    current = now or _utc_now()
    if current < start:
        return SESSION_UPCOMING
    if current > end:
        return SESSION_ENDED
    return SESSION_LIVE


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
    resumable cursor checkpoints, explicit inactive-weekend detection, per-channel fault isolation,
    and automatic session transition resets.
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
        self.client = client or OpenF1Client(
            timeout_s=4.0,
            retry_policy=RetryPolicy(max_attempts=2, base_delay_s=0.5, max_delay_s=2.0),
        )
        self.session_key = session_key
        self.include_telemetry = include_telemetry
        self.token_refresh_fn = token_refresh_fn
        self._cursors: Dict[str, Optional[str]] = self._fresh_cursors()
        self._seen_stint_keys: set[tuple] = set()
        self._seen_pit_keys: set[tuple] = set()
        self._session_meta: Optional[Dict[str, Any]] = None
        self._needs_metadata_refresh: bool = False
        self._metadata_failed: bool = False
        self._metadata_fetched_at_wall: Optional[float] = None
        self._metadata_fetched_at_utc: Optional[datetime] = None
        self._metadata_refresh_ttl_s: float = 30.0
        self._meta_just_fetched: bool = False
        self._active_session_key: Optional[str] = None
        self._last_ok_ts: Optional[float] = None
        self._last_error: Optional[str] = None
        self._error_kind: Optional[str] = None
        self._http_status: Optional[int] = None
        self._auth_expired: bool = False
        self._auth_refresh_attempts: int = 0
        self._session_transitions: int = 0
        self._consecutive_failures: int = 0
        self._next_retry_wall: float = 0.0
        self._seq = 0
        self._session_phase: str = SESSION_UNKNOWN
        self._session_live: Optional[bool] = None
        self._session_detail: Optional[str] = None
        self._channel_errors: Dict[str, str] = {}
        self._channel_error_kinds: Dict[str, str] = {}
        self._channel_last_success: Dict[str, float] = {}
        self._driver_codes: Dict[str, str] = {}
        self._drivers_loaded_for: Optional[str] = None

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

    def close(self) -> None:
        close = getattr(self.client, "close", None)
        if callable(close):
            close()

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
                self._error_kind = None
                self._http_status = None
                self._auth_refresh_attempts += 1
                self._consecutive_failures = 0
                self._next_retry_wall = 0.0
                self._last_error = None
                # Channel failures observed under the expired token are no longer current.
                self._channel_errors.clear()
                self._channel_error_kinds.clear()
                return True
        except Exception as exc:
            self._last_error = f"Auth recovery failed: {exc}"
            self._error_kind = ERROR_AUTH
        return False

    def _set_session_state(self, phase: str, detail: Optional[str] = None) -> None:
        self._session_phase = phase
        if phase == SESSION_LIVE:
            self._session_live = True
            self._session_detail = None
        elif phase == SESSION_UNKNOWN:
            self._session_live = None
            self._session_detail = detail or (
                "Session liveness could not be verified because date_start/date_end are missing."
            )
        elif phase == SESSION_UPCOMING:
            self._session_live = False
            meta = self._session_meta or {}
            self._session_detail = detail or (
                f"Session {meta.get('session_key', self.session_key)} has not started yet "
                f"(scheduled start {meta.get('date_start')})."
            )
        elif phase == SESSION_ENDED:
            self._session_live = False
            meta = self._session_meta or {}
            self._session_detail = detail or (
                f"Session {meta.get('session_key', self.session_key)} is not currently live; "
                f"it ended at {meta.get('date_end')}."
            )
        else:
            self._session_live = False
            self._session_detail = detail or (
                f"No OpenF1 session is available for session_key={self.session_key}."
            )

    def _refresh_session_phase(self) -> str:
        phase = evaluate_session_phase(self._session_meta, _utc_now())
        self._set_session_state(phase)
        return phase

    @staticmethod
    def _record_http_error(provider: "OpenF1LiveProvider", status: int, message: Optional[str] = None) -> str:
        provider._http_status = status
        provider._last_error = message or f"HTTP {status}"
        if status in (401, 403):
            provider._error_kind = ERROR_AUTH
        elif status == 429:
            provider._error_kind = ERROR_RATE_LIMIT
        elif status == 404:
            provider._error_kind = ERROR_NOT_FOUND
        else:
            provider._error_kind = ERROR_PROVIDER
        return provider._error_kind

    def _metadata_is_stale(self) -> bool:
        if self._metadata_fetched_at_wall is None:
            return True
        if (time.monotonic() - self._metadata_fetched_at_wall) >= self._metadata_refresh_ttl_s:
            return True
        if self._metadata_fetched_at_utc is not None:
            if abs((_utc_now() - self._metadata_fetched_at_utc).total_seconds()) >= self._metadata_refresh_ttl_s:
                return True
        return False

    def get_session_metadata(self, force_refresh: bool = False, _auth_retry: bool = True) -> Dict[str, Any]:
        self._meta_just_fetched = False
        if (
            self._needs_metadata_refresh
            and not force_refresh
            and self._next_retry_wall
            and time.monotonic() < self._next_retry_wall
        ):
            # Still inside the reconnect backoff window; do not hammer the provider from status reads.
            self._refresh_session_phase()
            return self._session_meta or {}
        should_fetch = (
            self._session_meta is None
            or not self._session_meta
            or force_refresh
            or self._needs_metadata_refresh
            or self._metadata_is_stale()
        )
        if should_fetch:
            self._meta_just_fetched = True
            self._metadata_failed = False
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
                self._http_status = None
                if meta:
                    self._needs_metadata_refresh = False
                    self._metadata_fetched_at_wall = time.monotonic()
                    self._metadata_fetched_at_utc = _utc_now()
                    self._last_ok_ts = time.time()
                    self._last_error = None
                    self._error_kind = None
                    self._auth_expired = False
                else:
                    # Never cache an empty metadata lookup as successful; retry with backoff.
                    self._needs_metadata_refresh = True
                    self._metadata_fetched_at_wall = None
                    self._metadata_fetched_at_utc = None
                    self._consecutive_failures += 1
                    self._next_retry_wall = time.monotonic() + min(60.0, 2.0 ** min(5, self._consecutive_failures))
                    self._last_error = None
                    self._error_kind = None
                    self._auth_expired = False
            except httpx.HTTPStatusError as exc:
                status = exc.response.status_code if exc.response is not None else 0
                self._metadata_failed = True
                self._needs_metadata_refresh = True
                self._record_http_error(self, status)
                if status in (401, 403):
                    self._auth_expired = True
                    if _auth_retry and self.attempt_auth_recovery():
                        return self.get_session_metadata(force_refresh=True, _auth_retry=False)
                self._session_meta = self._session_meta or {}
            except httpx.RequestError as exc:
                self._metadata_failed = True
                self._needs_metadata_refresh = True
                self._last_error = str(exc) or exc.__class__.__name__
                self._error_kind = ERROR_NETWORK
                self._http_status = None
                self._session_meta = self._session_meta or {}
            except Exception as exc:
                self._metadata_failed = True
                self._needs_metadata_refresh = True
                self._last_error = str(exc)
                self._error_kind = ERROR_PROVIDER
                self._http_status = None
                self._session_meta = self._session_meta or {}
        self._refresh_session_phase()
        return self._session_meta

    def resolve_driver_code(self, driver_number: Any) -> Optional[str]:
        """Maps an OpenF1 driver_number to its acronym when driver metadata is available."""
        if driver_number is None:
            return None
        return self._driver_codes.get(str(driver_number))

    def _load_driver_codes(self, sk: str) -> None:
        if self._drivers_loaded_for == sk:
            return
        fn = getattr(self.client, "fetch_drivers", None)
        if not callable(fn):
            self._drivers_loaded_for = sk
            return
        try:
            rows = fn(sk) or []
        except Exception:
            # Driver metadata is optional enrichment; channel polling will surface provider errors.
            return
        codes: Dict[str, str] = {}
        for row in rows:
            if not isinstance(row, dict):
                continue
            dn = row.get("driver_number")
            code = row.get("name_acronym") or row.get("driver_code") or row.get("broadcast_name")
            if dn is not None and code:
                codes[str(dn)] = str(code).strip().upper()
        self._driver_codes = codes
        self._drivers_loaded_for = sk

    def _callable(self, name: str) -> Optional[Callable[..., Any]]:
        fn = getattr(self.client, name, None)
        return fn if callable(fn) else None

    def _enabled_timed_channels(self) -> List[Tuple[str, Callable[..., Any]]]:
        specs = [
            ("position", "fetch_position"),
            ("intervals", "fetch_intervals"),
            ("race_control", "fetch_race_control"),
            ("weather", "fetch_weather"),
        ]
        if self.include_telemetry:
            specs.extend([("car_data", "fetch_car_data"), ("location", "fetch_location")])
        channels: List[Tuple[str, Callable[..., Any]]] = []
        for ch, fn_name in specs:
            fn = self._callable(fn_name)
            if fn is not None:
                channels.append((ch, fn))
        return channels

    def enabled_channels(self) -> List[str]:
        names = [ch for ch, _ in self._enabled_timed_channels()]
        for ch, fn_name in (("stints", "fetch_stints"), ("pit", "fetch_pit")):
            if self._callable(fn_name) is not None:
                names.append(ch)
        return names

    def _rows_to_events(self, ch: str, rows: List[Dict[str, Any]], ingest_ts: str, events: List[Dict[str, Any]]) -> None:
        for r in rows:
            if not isinstance(r, dict):
                continue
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

    def _record_channel_failure(self, ch: str, exc: Exception) -> Tuple[str, int]:
        if isinstance(exc, httpx.HTTPStatusError):
            status = exc.response.status_code if exc.response is not None else 0
            kind = self._record_http_error(self, status)
            self._channel_errors[ch] = f"HTTP {status}"
            self._channel_error_kinds[ch] = kind
            return kind, status
        kind = ERROR_NETWORK if isinstance(exc, httpx.RequestError) else ERROR_PROVIDER
        self._channel_errors[ch] = str(exc) or exc.__class__.__name__
        self._channel_error_kinds[ch] = kind
        return kind, 0

    def poll_events(self) -> List[Dict[str, Any]]:
        now = time.monotonic()
        if self._auth_expired:
            if not self.attempt_auth_recovery():
                return []
        if now < self._next_retry_wall:
            return []

        events: List[Dict[str, Any]] = []
        # Reuse cached session metadata within TTL instead of hitting /sessions?session_key=latest every tick.
        prev_sk = self._active_session_key
        meta = self.get_session_metadata(force_refresh=False)

        # A metadata/auth/provider failure must never be masked by polling channels anyway.
        if self._metadata_failed:
            self._consecutive_failures += 1
            self._next_retry_wall = now + min(60.0, 2.0 ** min(5, self._consecutive_failures))
            return events
        if not meta:
            return events

        # Before suppressing channels on ENDED, re-verify metadata once (e.g., if date_end was extended).
        if self._session_phase == SESSION_ENDED and not self._meta_just_fetched:
            meta = self.get_session_metadata(force_refresh=True)
            if self._metadata_failed:
                self._consecutive_failures += 1
                self._next_retry_wall = now + min(60.0, 2.0 ** min(5, self._consecutive_failures))
                return events
            if not meta:
                return events

        sk = str(meta.get("session_key") or self.session_key)
        if prev_sk is not None and sk != prev_sk:
            self._cursors = self._fresh_cursors()
            self._seen_stint_keys.clear()
            self._seen_pit_keys.clear()
            self._driver_codes = {}
            self._drivers_loaded_for = None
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

        # Inactive weekends / ended or upcoming sessions: report honestly and do not poll channels.
        if self._session_phase in (SESSION_NO_SESSION, SESSION_ENDED, SESSION_UPCOMING):
            return events

        self._load_driver_codes(sk)

        attempted = 0
        succeeded = 0
        cycle_errors: Dict[str, str] = {}
        cycle_error_kinds: Dict[str, str] = {}
        primary_kind: Optional[str] = None
        primary_status: Optional[int] = None
        rate_limited = False

        for ch, fn in self._enabled_timed_channels():
            attempted += 1
            try:
                rows = fn(sk, date_gt=self._cursors[ch])
            except Exception as exc:
                kind, status = self._record_channel_failure(ch, exc)
                cycle_errors[ch] = self._channel_errors[ch]
                cycle_error_kinds[ch] = kind
                if kind == ERROR_AUTH:
                    self._auth_expired = True
                    if self.attempt_auth_recovery():
                        # Resume from the next poll with a refreshed token.
                        return events
                    return events
                if kind == ERROR_RATE_LIMIT:
                    rate_limited = True
                    primary_kind = primary_kind or kind
                    primary_status = primary_status or status
                    break
                primary_kind = primary_kind or kind
                primary_status = primary_status or (status or None)
                continue
            ingest_ts = utc_iso()
            self._rows_to_events(ch, rows or [], ingest_ts, events)
            succeeded += 1
            self._channel_errors.pop(ch, None)
            self._channel_error_kinds.pop(ch, None)
            self._channel_last_success[ch] = time.time()

        if not rate_limited:
            ingest_ts = utc_iso()
            for ch, fn_name in (("stints", "fetch_stints"), ("pit", "fetch_pit")):
                fn = self._callable(fn_name)
                if fn is None:
                    continue
                attempted += 1
                try:
                    rows = fn(sk) or []
                except Exception as exc:
                    kind, status = self._record_channel_failure(ch, exc)
                    cycle_errors[ch] = self._channel_errors[ch]
                    cycle_error_kinds[ch] = kind
                    if kind == ERROR_AUTH:
                        self._auth_expired = True
                        self.attempt_auth_recovery()
                        return events
                    primary_kind = primary_kind or kind
                    primary_status = primary_status or (status or None)
                    continue
                if ch == "stints":
                    for st in rows:
                        if not isinstance(st, dict):
                            continue
                        sk_tup = (st.get("driver_number"), st.get("stint_number"), st.get("lap_end"))
                        if sk_tup not in self._seen_stint_keys:
                            self._seen_stint_keys.add(sk_tup)
                            self._seq += 1
                            events.append({"channel": "stints", "event_ts": f"{ingest_ts}:{sk_tup}", "ingest_ts": ingest_ts, "seq": self._seq, "payload": st})
                else:
                    for pt in rows:
                        if not isinstance(pt, dict):
                            continue
                        pk_tup = (pt.get("driver_number"), pt.get("lap_number"))
                        if pk_tup not in self._seen_pit_keys:
                            self._seen_pit_keys.add(pk_tup)
                            self._seq += 1
                            events.append({"channel": "pit", "event_ts": str(pt.get("date") or ingest_ts), "ingest_ts": ingest_ts, "seq": self._seq, "payload": pt})
                succeeded += 1
                self._channel_errors.pop(ch, None)
                self._channel_error_kinds.pop(ch, None)
                self._channel_last_success[ch] = time.time()

        # Keep only current channel errors for report (failed channels above, successes removed).
        if cycle_errors:
            for ch, message in cycle_errors.items():
                self._channel_errors[ch] = message
                self._channel_error_kinds[ch] = cycle_error_kinds[ch]
        self._http_status = None

        if attempted > 0 and succeeded == 0:
            self._last_error = f"{primary_kind or ERROR_PROVIDER}"
            if cycle_errors:
                first_ch, first_msg = next(iter(cycle_errors.items()))
                self._last_error = f"{first_ch}: {first_msg}"
            self._error_kind = primary_kind or ERROR_PROVIDER
            self._http_status = primary_status
            self._consecutive_failures += 1
            self._next_retry_wall = now + min(60.0, 2.0 ** min(5, self._consecutive_failures))
            return events

        self._last_ok_ts = time.time()
        self._last_error = None
        self._error_kind = None
        self._consecutive_failures = 0
        if rate_limited:
            self._next_retry_wall = now + 2.0
        else:
            self._next_retry_wall = 0.0
        return events

    def health(self) -> Dict[str, Any]:
        now_dt = _utc_now()
        # Re-evaluate cached metadata so an explicit session that starts/ends over time is reported honestly.
        self._refresh_session_phase()
        age = round(time.time() - self._last_ok_ts, 2) if self._last_ok_ts else None
        connected = (
            (not self._auth_expired)
            and (self._last_error is None)
            and (self._last_ok_ts is not None)
            and (self._session_phase in (SESSION_LIVE, SESSION_UNKNOWN))
        )
        is_stale = bool(age is not None and age > PROVIDER_STALE_AFTER_S and self._session_phase == SESSION_LIVE)
        return {
            "provider": self.provider_name,
            "is_emulated": False,
            "is_live_provider_verified": False,
            "connected": connected,
            "active_session_key": self._active_session_key,
            "session_phase": self._session_phase,
            "session_is_live": self._session_live,
            "session_detail": self._session_detail,
            "session_transitions": self._session_transitions,
            "auth_expired": self._auth_expired,
            "auth_refresh_attempts": self._auth_refresh_attempts,
            "credentials_configured": bool(getattr(self.client, "api_key", None)),
            "error_kind": self._error_kind,
            "http_status": self._http_status,
            "consecutive_failures": self._consecutive_failures,
            "last_ok_age_s": age,
            "is_stale": is_stale,
            "stale_after_s": PROVIDER_STALE_AFTER_S,
            "last_error": self._last_error,
            "degraded": bool(self._channel_errors),
            "channel_errors": dict(self._channel_errors),
            "channel_error_kinds": dict(self._channel_error_kinds),
            "channel_last_success_age_s": {
                ch: round(time.time() - ts, 2) for ch, ts in self._channel_last_success.items()
            },
            "supported_channels": ["position", "intervals", "race_control", "weather", "stints", "pit", "car_data", "location"],
            "enabled_channels": self.enabled_channels(),
            "generated_at": now_dt.isoformat(),
        }
