from __future__ import annotations

import time
from typing import Any, Dict, List, Optional

import httpx

from apex.acquisition.manifest import RetryPolicy
from apex.config import settings


def parse_lap_time_to_ms(time_str: Optional[str]) -> Optional[float]:
    if not time_str or not isinstance(time_str, str):
        return None
    s = time_str.strip()
    try:
        if ":" in s:
            parts = s.split(":")
            mins = float(parts[0])
            secs = float(parts[1])
            return round((mins * 60.0 + secs) * 1000.0, 3)
        return round(float(s) * 1000.0, 3)
    except ValueError:
        return None


class JolpicaClient:
    """Authorised client for Jolpica F1 (Ergast successor) REST API."""

    def __init__(self, base_url: Optional[str] = None, timeout_s: float = 20.0) -> None:
        self.base_url = (base_url or settings.jolpica_base_url).rstrip("/")
        self.client = httpx.Client(
            timeout=timeout_s,
            headers={"User-Agent": "APEX-Intelligence/0.1 (Motorsport Research)"},
        )
        self.retry = RetryPolicy(max_attempts=4, base_delay_s=1.0, max_delay_s=15.0)
        self._last_req_ts = 0.0

    def _get_json(self, path: str, params: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        def _call() -> Dict[str, Any]:
            elapsed = time.monotonic() - self._last_req_ts
            if elapsed < 0.35:
                time.sleep(0.35 - elapsed)
            self._last_req_ts = time.monotonic()
            resp = self.client.get(f"{self.base_url}/{path.lstrip('/')}", params=params)
            if resp.status_code == 204 or not getattr(resp, "content", b"x"):
                return {}
            resp.raise_for_status()
            return resp.json()

        return self.retry.execute(_call)

    def fetch_season_calendar(self, season: int) -> List[Dict[str, Any]]:
        data = self._get_json(f"{season}.json", params={"limit": 100})
        races = data.get("MRData", {}).get("RaceTable", {}).get("Races", [])
        return races

    def fetch_race_results(self, season: int, round_number: int) -> List[Dict[str, Any]]:
        data = self._get_json(f"{season}/{round_number}/results.json", params={"limit": 100})
        races = data.get("MRData", {}).get("RaceTable", {}).get("Races", [])
        if not races:
            return []
        return races[0].get("Results", [])

    def fetch_qualifying_results(self, season: int, round_number: int) -> List[Dict[str, Any]]:
        data = self._get_json(f"{season}/{round_number}/qualifying.json", params={"limit": 100})
        races = data.get("MRData", {}).get("RaceTable", {}).get("Races", [])
        if not races:
            return []
        return races[0].get("QualifyingResults", [])

    def fetch_pitstops(self, season: int, round_number: int) -> List[Dict[str, Any]]:
        data = self._get_json(f"{season}/{round_number}/pitstops.json", params={"limit": 200})
        races = data.get("MRData", {}).get("RaceTable", {}).get("Races", [])
        if not races:
            return []
        return races[0].get("PitStops", [])

    def fetch_laps(self, season: int, round_number: int) -> List[Dict[str, Any]]:
        all_laps: List[Dict[str, Any]] = []
        offset = 0
        limit = 100
        while True:
            data = self._get_json(
                f"{season}/{round_number}/laps.json",
                params={"limit": limit, "offset": offset},
            )
            mr = data.get("MRData", {}) if isinstance(data, dict) else {}
            try:
                total = int(mr.get("total", 0) or 0)
            except (TypeError, ValueError):
                total = 0
            races = (mr.get("RaceTable") or {}).get("Races") or []
            if not races:
                break
            laps = races[0].get("Laps") or []
            if not laps:
                break
            all_laps.extend(laps)
            # Advance by the number of rows the provider actually returned; a server
            # may cap page size below our requested limit and using +limit would skip rows.
            offset += len(laps)
            if total > 0 and offset >= total:
                break
            if total <= 0 and len(laps) < limit:
                break
        return all_laps

    def close(self) -> None:
        self.client.close()
