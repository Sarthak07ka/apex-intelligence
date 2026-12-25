from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import httpx

from apex.acquisition.manifest import RetryPolicy
from apex.config import settings


class OpenF1Client:
    """Provider-agnostic REST client for OpenF1 historical and live timing/telemetry."""

    def __init__(
        self,
        base_url: Optional[str] = None,
        api_key: Optional[str] = None,
        timeout_s: float = 20.0,
        retry_policy: Optional[RetryPolicy] = None,
    ) -> None:
        self.base_url = (base_url or settings.openf1_base_url).rstrip("/")
        self.api_key = api_key if api_key is not None else settings.openf1_api_key
        headers = {"User-Agent": "APEX-Intelligence/0.1 (Motorsport Research)"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        self.client = httpx.Client(timeout=timeout_s, headers=headers)
        self.retry = retry_policy or RetryPolicy(max_attempts=6, base_delay_s=2.0, max_delay_s=25.0)
        self._last_req_ts = 0.0

    def _get_json(self, endpoint: str, params: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
        is_heavy = endpoint.lstrip("/") in ("car_data", "location")
        # OpenF1 publishes 30 requests/minute for free access and 60 for authenticated access.
        min_gap = 2.1 if is_heavy or not self.api_key else 1.05

        def _call() -> List[Dict[str, Any]]:
            elapsed = time.monotonic() - self._last_req_ts
            if elapsed < min_gap:
                time.sleep(min_gap - elapsed)
            self._last_req_ts = time.monotonic()
            resp = self.client.get(f"{self.base_url}/{endpoint.lstrip('/')}", params=params)
            if resp.status_code in (204, 404):
                return []
            if resp.status_code == 429:
                ra = resp.headers.get("Retry-After")
                if ra and str(ra).strip().isdigit():
                    time.sleep(min(self.retry.max_delay_s, float(str(ra).strip())))
            resp.raise_for_status()
            if not getattr(resp, "content", b"x"):
                return []
            data = resp.json()
            return data if isinstance(data, list) else []

        return self.retry.execute(_call)

    def fetch_meetings(self, year: int) -> List[Dict[str, Any]]:
        return self._get_json("meetings", params={"year": year})

    def fetch_sessions(
        self, year: Optional[int] = None, meeting_key: Optional[int] = None
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {}
        if year is not None:
            params["year"] = year
        if meeting_key is not None:
            params["meeting_key"] = meeting_key
        return self._get_json("sessions", params=params)

    def fetch_session(self, session_key: int | str) -> Optional[Dict[str, Any]]:
        rows = self._get_json("sessions", params={"session_key": session_key})
        return rows[0] if rows else None

    def fetch_latest_session(self) -> Optional[Dict[str, Any]]:
        rows = self._get_json("sessions", params={"session_key": "latest"})
        return rows[0] if rows else None

    def fetch_drivers(self, session_key: int | str) -> List[Dict[str, Any]]:
        return self._get_json("drivers", params={"session_key": session_key})

    def fetch_laps(self, session_key: int | str, driver_number: Optional[int] = None) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"session_key": session_key}
        if driver_number is not None:
            params["driver_number"] = driver_number
        return self._get_json("laps", params=params)

    def fetch_stints(self, session_key: int | str) -> List[Dict[str, Any]]:
        return self._get_json("stints", params={"session_key": session_key})

    def fetch_pit(self, session_key: int | str) -> List[Dict[str, Any]]:
        return self._get_json("pit", params={"session_key": session_key})

    def fetch_overtakes(self, session_key: int | str) -> List[Dict[str, Any]]:
        return self._get_json("overtakes", params={"session_key": session_key})

    def fetch_race_control(self, session_key: int | str, date_gt: Optional[str] = None) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"session_key": session_key}
        if date_gt:
            params["date>"] = date_gt
        return self._get_json("race_control", params=params)

    def fetch_weather(self, session_key: int | str, date_gt: Optional[str] = None) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"session_key": session_key}
        if date_gt:
            params["date>"] = date_gt
        return self._get_json("weather", params=params)

    def fetch_position(self, session_key: int | str, date_gt: Optional[str] = None) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"session_key": session_key}
        if date_gt:
            params["date>"] = date_gt
        return self._get_json("position", params=params)

    def fetch_intervals(self, session_key: int | str, date_gt: Optional[str] = None) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"session_key": session_key}
        if date_gt:
            params["date>"] = date_gt
        return self._get_json("intervals", params=params)

    def fetch_car_data(
        self, session_key: int | str, driver_number: Optional[int] = None, date_gt: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"session_key": session_key}
        if driver_number is not None:
            params["driver_number"] = driver_number
        if date_gt:
            params["date>"] = date_gt
        return self._get_json("car_data", params=params)

    def fetch_location(
        self, session_key: int | str, driver_number: Optional[int] = None, date_gt: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        params: Dict[str, Any] = {"session_key": session_key}
        if driver_number is not None:
            params["driver_number"] = driver_number
        if date_gt:
            params["date>"] = date_gt
        return self._get_json("location", params=params)

    def close(self) -> None:
        self.client.close()
