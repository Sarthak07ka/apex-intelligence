from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, Optional

from apex.acquisition.manifest import RetryPolicy
from apex.acquisition.openf1_client import OpenF1Client
from apex.db.duck_store import DuckStore
from apex.live.providers import SESSION_LIVE, evaluate_session_phase


def get_season_regulations(season: int) -> Dict[str, Any]:
    """Season-aware sporting & technical regulations profile (supports 2022-2027+ without hardcoded DRS assumptions)."""
    if season >= 2026:
        return {
            "season": season,
            "era": "2026+ Active Aero & 50/50 Hybrid",
            "overtaking_assistance": "MANUAL_OVERRIDE_MODE_AND_ACTIVE_AERO",
            "drs_enabled": False,
            "notes": "2026+ regulations replace conventional DRS with Z-mode/X-mode active aero and electrical Manual Override Mode.",
        }
    return {
        "season": season,
        "era": "2022-2025 Ground Effect",
        "overtaking_assistance": "DRS",
        "drs_enabled": True,
        "notes": "Conventional 1-second detection-zone DRS enabled from lap 2/3 under green flag.",
    }


class WeekendDetector:
    """Automatically detects current/upcoming GP, active live session status, and regulatory context."""

    def __init__(self, duck: Optional[DuckStore] = None) -> None:
        self.duck = duck or DuckStore()

    def detect_status(self, check_online: bool = False) -> Dict[str, Any]:
        now_utc = datetime.now(timezone.utc)
        now_iso = now_utc.isoformat()
        current_year = now_utc.year

        live_session = None
        online_error = None
        if check_online:
            client = OpenF1Client(
                timeout_s=4.0,
                retry_policy=RetryPolicy(max_attempts=2, base_delay_s=0.5, max_delay_s=2.0),
            )
            try:
                latest = client.fetch_latest_session()
                if latest:
                    d_start = latest.get("date_start")
                    d_end = latest.get("date_end")
                    session_phase = evaluate_session_phase(latest, now_utc)
                    is_live_now = session_phase == SESSION_LIVE
                    live_session = {
                        "session_key": latest.get("session_key"),
                        "meeting_key": latest.get("meeting_key"),
                        "session_name": latest.get("session_name"),
                        "circuit_short_name": latest.get("circuit_short_name"),
                        "country_name": latest.get("country_name"),
                        "year": latest.get("year"),
                        "date_start": d_start,
                        "date_end": d_end,
                        "is_currently_live": is_live_now,
                        "session_phase": session_phase,
                    }
            except Exception as exc:
                online_error = str(exc)
            finally:
                client.close()

        # Check local DuckDB latest/upcoming races
        upcoming = self.duck.query(
            "SELECT * FROM races WHERE status != 'COMPLETED' ORDER BY season ASC, round_number ASC LIMIT 1"
        )
        latest_done = self.duck.query(
            "SELECT * FROM races WHERE status = 'COMPLETED' ORDER BY season DESC, round_number DESC LIMIT 1"
        )
        # Prefer telemetry-backed race as default emulator target
        emul_candidates = self.duck.query(
            """
            SELECT DISTINCT l.season, l.round_number, r.race_name, r.circuit_id
            FROM laps l
            JOIN races r ON l.season = r.season AND l.round_number = r.round_number
            WHERE l.session_code = 'R'
            ORDER BY l.season DESC, l.round_number DESC
            LIMIT 5
            """
        )

        season_ctx = live_session["year"] if live_session and live_session.get("year") else current_year
        return {
            "checked_at_utc": now_iso,
            "mode_recommendation": "LIVE" if (live_session and live_session.get("is_currently_live")) else "HISTORICAL_OR_EMULATOR",
            "live_session": live_session,
            "online_error": online_error,
            "next_scheduled_race": upcoming[0] if upcoming else None,
            "latest_completed_race": latest_done[0] if latest_done else None,
            "emulator_ready_races": emul_candidates,
            "regulations": get_season_regulations(int(season_ctx)),
        }
