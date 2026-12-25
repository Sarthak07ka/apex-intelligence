from __future__ import annotations

import random
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional

import pandas as pd

from apex.db.duck_store import DuckStore
from apex.db.sqlite_store import SQLiteStore
from apex.live.providers import LiveStreamProvider


class RaceDataUnavailable(ValueError):
    """No race laps are available for historical playback."""


MAX_SIM_ADVANCE_PER_POLL_S = 60.0
MAX_EVENTS_PER_POLL = 2500
CRITICAL_EMULATOR_CHANNELS = frozenset({"lap", "pit", "race_control", "session_transition", "session_status"})


class HistoricalStreamEmulator(LiveStreamProvider):
    """
    Replays genuine historical F1 sessions chronologically through the LiveStreamProvider contract.
    Supports accelerated playback, pause/seek, and network/message fault injection for pre-2027 testing.
    """

    provider_name = "historical_stream_emulator"
    is_emulated = True

    def __init__(
        self,
        season: int,
        round_number: int,
        speed_multiplier: float = 20.0,
        duck: Optional[DuckStore] = None,
        sqlite: Optional[SQLiteStore] = None,
    ) -> None:
        self.season = season
        self.round_number = round_number
        self.speed_multiplier = max(0.5, min(120.0, speed_multiplier))
        self.duck = duck or DuckStore()
        self.sqlite = sqlite or SQLiteStore()

        self.paused = False
        self.outage_active = False
        self.inject_duplicate_rate = 0.0
        self.inject_out_of_order_rate = 0.0
        self.inject_drop_rate = 0.0

        self._rng = random.Random(42)
        self._seq = 0
        self._timeline: List[Dict[str, Any]] = []
        self._cursor_idx = 0
        self._sim_t_s = 0.0
        self._last_wall_ts = time.monotonic()
        self._race_meta: Dict[str, Any] = {}
        self._base_utc = datetime(season, 6, 1, 13, 0, 0, tzinfo=timezone.utc)
        self._load_race_events()

    def _load_race_events(self) -> None:
        races = self.duck.query(
            "SELECT * FROM races WHERE season=? AND round_number=?", [self.season, self.round_number]
        )
        self._race_meta = races[0] if races else {
            "season": self.season,
            "round_number": self.round_number,
            "race_name": f"{self.season} Round {self.round_number}",
            "circuit_id": "unknown",
        }
        laps = self.duck.query_df(
            """
            SELECT driver_code, driver_number, constructor_id, lap_number, position,
                   lap_time_ms, compound, tyre_life, stint, is_pit_in_lap, is_pit_out_lap,
                   track_status, lap_start_time_s, gap_to_leader_s, interval_s
            FROM laps
            WHERE season=? AND round_number=? AND session_code='R'
              AND lap_number > 0 AND trim(driver_code) <> ''
              AND (lap_start_time_s IS NULL OR isfinite(lap_start_time_s))
            ORDER BY lap_start_time_s NULLS LAST, lap_number, position
            """,
            [self.season, self.round_number],
        )
        if laps.empty:
            raise RaceDataUnavailable(f"No playable laps for {self.season} round {self.round_number}.")
        rc = self.duck.query_df(
            "SELECT event_time_s, lap_number, category, flag, message FROM race_control WHERE season=? AND round_number=? AND session_code='R'",
            [self.season, self.round_number],
        )
        weather = self.duck.query_df(
            "SELECT event_time_s, air_temp_c, track_temp_c, rainfall FROM weather WHERE season=? AND round_number=? AND session_code='R'",
            [self.season, self.round_number],
        )

        events: List[Dict[str, Any]] = []
        if not laps.empty:
            for _, r in laps.iterrows():
                t_s = float(r["lap_start_time_s"]) if pd.notna(r["lap_start_time_s"]) else float(r["lap_number"]) * 90.0
                events.append(
                    {
                        "sim_t_s": t_s,
                        "channel": "lap",
                        "payload": {
                            "driver_code": str(r["driver_code"]),
                            "driver_number": int(r["driver_number"]) if pd.notna(r["driver_number"]) else None,
                            "constructor_id": str(r["constructor_id"]),
                            "lap_number": int(r["lap_number"]),
                            "position": int(r["position"]) if pd.notna(r["position"]) else None,
                            "lap_time_ms": float(r["lap_time_ms"]) if pd.notna(r["lap_time_ms"]) else None,
                            "compound": str(r["compound"] or "UNKNOWN"),
                            "tyre_life": int(r["tyre_life"]) if pd.notna(r["tyre_life"]) else None,
                            "stint": int(r["stint"]) if pd.notna(r["stint"]) else None,
                            "in_pit": any(pd.notna(r[k]) and bool(r[k]) for k in ("is_pit_in_lap", "is_pit_out_lap")),
                            "track_status": str(r["track_status"] or "1"),
                            "gap_to_leader_s": float(r["gap_to_leader_s"]) if pd.notna(r["gap_to_leader_s"]) else None,
                            "interval_s": float(r["interval_s"]) if pd.notna(r["interval_s"]) else None,
                        },
                    }
                )
        if not rc.empty:
            for _, r in rc.iterrows():
                t_s = float(r["event_time_s"]) if pd.notna(r["event_time_s"]) else 0.0
                events.append(
                    {
                        "sim_t_s": t_s,
                        "channel": "race_control",
                        "payload": {
                            "lap_number": int(r["lap_number"]) if pd.notna(r["lap_number"]) else None,
                            "category": str(r["category"] or ""),
                            "flag": str(r["flag"] or ""),
                            "message": str(r["message"] or ""),
                        },
                    }
                )
        if not weather.empty:
            for _, r in weather.iterrows():
                t_s = float(r["event_time_s"]) if pd.notna(r["event_time_s"]) else 0.0
                events.append(
                    {
                        "sim_t_s": t_s,
                        "channel": "weather",
                        "payload": {
                            "air_temp_c": float(r["air_temp_c"]) if pd.notna(r["air_temp_c"]) else None,
                            "track_temp_c": float(r["track_temp_c"]) if pd.notna(r["track_temp_c"]) else None,
                            "rainfall": bool(r["rainfall"]) if pd.notna(r["rainfall"]) else None,
                        },
                    }
                )

        # Sample telemetry at 2s intervals if parquet exists so car markers animate smoothly in emulator
        if self.duck.telemetry_path(self.season, self.round_number, "R").exists():
            tel = self.duck.query_telemetry_parquet(self.season, self.round_number, "R")
            if not tel.empty:
                # Keep ~1 row per 2.5s per driver for fast streaming replay
                tel["bucket"] = (tel["session_time_s"] // 2.5).astype(int)
                sampled = tel.drop_duplicates(subset=["driver_code", "bucket"]).sort_values("session_time_s")
                for _, r in sampled.iterrows():
                    events.append(
                        {
                            "sim_t_s": float(r["session_time_s"]),
                            "channel": "telemetry",
                            "payload": {
                                "driver_code": str(r["driver_code"]),
                                "x": float(r["x"]) if pd.notna(r["x"]) else None,
                                "y": float(r["y"]) if pd.notna(r["y"]) else None,
                                "speed_kmh": float(r["speed_kmh"]) if pd.notna(r["speed_kmh"]) else None,
                                "gear": int(r["gear"]) if pd.notna(r["gear"]) else None,
                                "throttle_pct": float(r["throttle_pct"]) if pd.notna(r["throttle_pct"]) else None,
                                "brake": bool(r["brake"]) if pd.notna(r["brake"]) else None,
                                "provenance": "observed" if str(r["provenance_source"]) != "interpolation" else "interpolated",
                            },
                        }
                    )

        events.sort(key=lambda e: e["sim_t_s"])
        self._timeline = events
        if events:
            # Start near Lap 1 formation/start
            first_lap_ts = [e["sim_t_s"] for e in events if e["channel"] == "lap" and e["payload"]["lap_number"] == 1]
            self._sim_t_s = min(first_lap_ts) - 5.0 if first_lap_ts else events[0]["sim_t_s"]
            while self._cursor_idx < len(events) and events[self._cursor_idx]["sim_t_s"] < self._sim_t_s:
                self._cursor_idx += 1

    def seek_to_lap(self, lap_number: int) -> bool:
        lap_events = [e["sim_t_s"] for e in self._timeline if e["channel"] == "lap" and e["payload"]["lap_number"] == lap_number]
        if not lap_events:
            return False
        target_t = min(lap_events)
        self._sim_t_s = target_t
        self._cursor_idx = 0
        # Fast-forward cursor up to target_t (processor can reset or replay up to lap)
        while self._cursor_idx < len(self._timeline) and self._timeline[self._cursor_idx]["sim_t_s"] < target_t - 180.0:
            self._cursor_idx += 1

        self._last_wall_ts = time.monotonic()
        return True

    def step_seconds(self, delta_sim_s: float) -> List[Dict[str, Any]]:
        """Explicit deterministic time step (great for unit tests and manual stepping)."""
        if self.outage_active:
            return []
        self._sim_t_s += delta_sim_s
        return self._emit_until_sim_t()

    def poll_events(self) -> List[Dict[str, Any]]:
        now = time.monotonic()
        dt = max(0.0, now - self._last_wall_ts)
        self._last_wall_ts = now
        if self.paused or self.outage_active:
            return []
        self._sim_t_s += min(MAX_SIM_ADVANCE_PER_POLL_S, dt * self.speed_multiplier)
        return self._emit_until_sim_t(max_events=MAX_EVENTS_PER_POLL)

    def _emit_until_sim_t(self, max_events: Optional[int] = None) -> List[Dict[str, Any]]:
        batch: List[Dict[str, Any]] = []
        ingest_ts = datetime.now(timezone.utc).isoformat()
        while self._cursor_idx < len(self._timeline) and self._timeline[self._cursor_idx]["sim_t_s"] <= self._sim_t_s:
            if max_events is not None and len(batch) >= max_events:
                # Leave _cursor_idx pointing at this event so no events (especially critical ones)
                # are ever skipped or lost under a burst.
                break
            raw = self._timeline[self._cursor_idx]
            self._cursor_idx += 1

            is_critical = raw["channel"] in CRITICAL_EMULATOR_CHANNELS
            if not is_critical and self.inject_drop_rate > 0 and self._rng.random() < self.inject_drop_rate:
                continue

            ev_ts = (self._base_utc + timedelta(seconds=raw["sim_t_s"])).isoformat()
            self._seq += 1
            msg = {
                "channel": raw["channel"],
                "event_ts": ev_ts,
                "sim_t_s": raw["sim_t_s"],
                "ingest_ts": ingest_ts,
                "seq": self._seq,
                "payload": raw["payload"],
            }
            if self.inject_out_of_order_rate > 0 and len(batch) > 0 and self._rng.random() < self.inject_out_of_order_rate:
                batch.insert(max(0, len(batch) - 2), msg)
            else:
                batch.append(msg)

            if self.inject_duplicate_rate > 0 and self._rng.random() < self.inject_duplicate_rate:
                batch.append(dict(msg))

        return batch

    def get_session_metadata(self) -> Dict[str, Any]:
        circuit = self.sqlite.get_circuit(str(self._race_meta.get("circuit_id", "")))
        return {
            **self._race_meta,
            "is_emulated": True,
            "speed_multiplier": self.speed_multiplier,
            "paused": self.paused,
            "sim_t_s": round(self._sim_t_s, 1),
            "progress_pct": round((self._cursor_idx / max(1, len(self._timeline))) * 100.0, 1),
            "circuit": circuit,
        }

    def health(self) -> Dict[str, Any]:
        return {
            "provider": self.provider_name,
            "is_emulated": True,
            "connected": not self.outage_active,
            "outage_simulated": self.outage_active,
            "speed_multiplier": self.speed_multiplier,
            "paused": self.paused,
            "sim_t_s": round(self._sim_t_s, 1),
            "fault_injection": {
                "duplicate_rate": self.inject_duplicate_rate,
                "out_of_order_rate": self.inject_out_of_order_rate,
                "drop_rate": self.inject_drop_rate,
            },
        }
