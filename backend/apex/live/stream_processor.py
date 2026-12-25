from __future__ import annotations

import pickle
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from typing import Any, Deque, Dict, List, Optional, Tuple

import numpy as np

from apex.db.sqlite_store import SQLiteStore
from apex.live.providers import LiveStreamProvider
from apex.live.weekend_detector import get_season_regulations
from apex.models.backtester import _predict_overtake_artifact
from apex.v2_interfaces import CausalOnlineHMMMapMatcher


CRITICAL_CHANNELS = frozenset({"lap", "race_control", "pit", "session_transition", "session_status"})


class LiveStreamProcessor:
    """
    Stateful real-time stream reducer with deduplication, out-of-order handling,
    live encounter/overtake forecasting, prospective logging, and evidence-based alerts.
    """

    def __init__(
        self,
        provider: LiveStreamProvider,
        sqlite: Optional[SQLiteStore] = None,
        min_poll_interval_s: float = 0.0,
    ) -> None:
        self.provider = provider
        self._poll_lock = Lock()
        self._snapshot_lock = Lock()
        self._cached_snapshot: Optional[Dict[str, Any]] = None
        self._last_poll_wall: float = 0.0
        self._has_polled: bool = False
        self._min_poll_interval_s: float = max(0.0, float(min_poll_interval_s))
        self.sqlite = sqlite or SQLiteStore()

        self.drivers: Dict[str, Dict[str, Any]] = {}
        self.weather: Dict[str, Any] = {}
        self.race_control: Deque[Dict[str, Any]] = deque(maxlen=40)
        self.alerts: Deque[Dict[str, Any]] = deque(maxlen=50)
        self.forecasts: List[Dict[str, Any]] = []
        self.active_encounters: List[Dict[str, Any]] = []

        self._seen_keys: Deque[Tuple[str, str, str]] = deque(maxlen=4000)
        self._seen_set: set[Tuple[str, str, str]] = set()
        # Per (channel, driver) watermark: (parsed UTC epoch seconds or None, raw ISO timestamp)
        self._last_channel_ts: Dict[str, Tuple[Optional[float], str]] = {}
        # Wall-clock time of the last non-empty event batch; None until real data arrives.
        # This prevents a freshly-connected stream with zero data from being reported as fresh/HEALTHY.
        self._last_event_wall: Optional[float] = None
        self._last_update_wall: float = time.monotonic()
        self._stale_after_s: float = 15.0
        self._stats = {
            "events_processed": 0,
            "duplicates_dropped": 0,
            "out_of_order_dropped": 0,
            "backpressure_dropped": 0,
            "sequence_gaps_detected": 0,
            "session_transitions": 0,
            "last_process_latency_ms": 0.0,
        }
        self._last_seq_num: Optional[int] = None
        self._max_events_per_tick = 2500
        self._jitter_tolerance_s = 1.5
        self._pending_horizon_checks: Dict[str, Dict[str, Any]] = {}
        self._causal_matchers: Dict[str, Any] = {}
        self._overtake_model_meta, self._overtake_artifact = self._load_operational_overtake_model()

    @staticmethod
    def _parse_event_ts(ts: Any) -> Optional[float]:
        """Best-effort normalization of heterogeneous event timestamps to UTC epoch seconds."""
        if isinstance(ts, bool):
            return None
        if isinstance(ts, (int, float)):
            val = float(ts)
            return val if np.isfinite(val) else None
        if isinstance(ts, datetime):
            dt = ts if ts.tzinfo is not None else ts.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        if not isinstance(ts, str):
            return None
        raw = ts.strip()
        if not raw:
            return None
        if raw.endswith(("Z", "z")):
            raw = raw[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(raw)
        except ValueError:
            return None
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.timestamp()

    def _is_out_of_order(self, bucket: str, raw_event_ts: Any, event_ts: str) -> bool:
        prev = self._last_channel_ts.get(bucket)
        new_epoch = self._parse_event_ts(raw_event_ts)
        if prev is not None:
            prev_epoch, prev_raw = prev
            if new_epoch is not None and prev_epoch is not None:
                if new_epoch < prev_epoch:
                    return True
            elif event_ts < prev_raw:
                # Safe lexical fallback when either timestamp is not parseable.
                return True
        self._last_channel_ts[bucket] = (new_epoch, event_ts)
        return False

    def _load_operational_overtake_model(self) -> Tuple[Optional[Dict[str, Any]], Any]:
        models = self.sqlite.list_models(target="overtake_3laps")
        op = [m for m in models if m["stage"] == "OPERATIONAL"]
        meta = op[0] if op else None
        if meta and meta.get("artifact_path") and Path(meta["artifact_path"]).exists():
            with open(meta["artifact_path"], "rb") as f:
                return meta, pickle.load(f)
        return None, None

    def tick(self) -> Dict[str, Any]:
        # Coalesce concurrent polls: if another thread is actively polling upstream,
        # return the latest cached snapshot instead of queuing up duplicate polls.
        if not self._poll_lock.acquire(blocking=False):
            with self._snapshot_lock:
                if self._cached_snapshot is not None:
                    return dict(self._cached_snapshot)
            return self.get_state_snapshot()
        try:
            now = time.monotonic()
            if (
                self._min_poll_interval_s > 0.0
                and self._has_polled
                and (now - self._last_poll_wall) < self._min_poll_interval_s
            ):
                with self._snapshot_lock:
                    if self._cached_snapshot is not None:
                        return dict(self._cached_snapshot)
                return self.get_state_snapshot()
            events = self.provider.poll_events()
            self._last_poll_wall = time.monotonic()
            self._has_polled = True
            return self.process_events(events)
        finally:
            self._poll_lock.release()

    def process_events(self, events: List[Dict[str, Any]]) -> Dict[str, Any]:
        t0 = time.perf_counter()
        meta = self.provider.get_session_metadata()
        season = int(meta.get("season") or meta.get("year") or 2026)
        round_num = int(meta.get("round_number") or 1)
        session_key = f"{'EMUL' if self.provider.is_emulated else 'LIVE'}-{season}-{round_num:02d}"

        fresh_data_seen = False
        if events:
            if len(events) > self._max_events_per_tick:
                # Preserve ALL critical Lap / Race Control / Pit / Session Transition / Status events under backpressure!
                critical = [
                    ev for ev in events
                    if str(ev.get("channel")) in CRITICAL_CHANNELS
                ]
                non_crit = [
                    ev for ev in events
                    if str(ev.get("channel")) not in CRITICAL_CHANNELS
                ]
                keep_n = max(0, self._max_events_per_tick - len(critical))
                dropped = max(0, len(non_crit) - keep_n)
                self._stats["backpressure_dropped"] += dropped
                events = critical + (non_crit[-keep_n:] if keep_n > 0 else [])

        for ev in events:
            ch = str(ev["channel"])
            ev_ts = str(ev["event_ts"])
            p = ev["payload"]
            seq_val = ev.get("seq")
            if isinstance(seq_val, int):
                if self._last_seq_num is not None and seq_val > self._last_seq_num + 1:
                    self._stats["sequence_gaps_detected"] += (seq_val - self._last_seq_num - 1)
                self._last_seq_num = max(self._last_seq_num or 0, seq_val)

            if ch == "session_transition":
                self.drivers.clear()
                self.active_encounters.clear()
                self.forecasts.clear()
                self._pending_horizon_checks.clear()
                self._causal_matchers.clear()
                self._last_channel_ts.clear()
                self._stats["session_transitions"] += 1
                self._stats["events_processed"] += 1
                fresh_data_seen = True
                continue

            drv_key = str(p.get("driver_code") or p.get("driver_number") or "GLOBAL")
            dedup_k = (ch, drv_key, ev_ts)

            # Deduplicate identical messages
            if dedup_k in self._seen_set:
                self._stats["duplicates_dropped"] += 1
                continue
            if len(self._seen_keys) == self._seen_keys.maxlen:
                oldest = self._seen_keys.popleft()
                self._seen_set.discard(oldest)
            self._seen_keys.append(dedup_k)
            self._seen_set.add(dedup_k)

            # Out-of-order protection with normalized UTC timestamp ordering
            chan_drv_k = f"{ch}:{drv_key}"
            if self._is_out_of_order(chan_drv_k, ev.get("event_ts"), ev_ts):
                self._stats["out_of_order_dropped"] += 1
                continue
            self._stats["events_processed"] += 1
            # Only genuinely new, in-order events make the data stream fresh.
            # Repeated/duplicate rows must not mask staleness.
            fresh_data_seen = True

            if ch == "lap":
                self._apply_lap(p, session_key)
            elif ch in ("telemetry", "car_data", "location"):
                self._apply_telemetry(p)
            elif ch == "weather":
                self._apply_weather(p, session_key)
            elif ch == "race_control":
                self._apply_race_control(p, session_key)
            elif ch == "position":
                self._apply_openf1_position(p)
            elif ch == "intervals":
                self._apply_openf1_interval(p)
            elif ch == "stints":
                self._apply_openf1_stint(p)
            elif ch == "pit":
                self._apply_openf1_pit(p)

        if fresh_data_seen:
            self._last_update_wall = time.monotonic()
            self._last_event_wall = self._last_update_wall

        if events:
            self._update_encounters_and_forecasts(season, round_num, session_key)

        lat_ms = round((time.perf_counter() - t0) * 1000.0, 2)
        self._stats["last_process_latency_ms"] = lat_ms
        snap = self.get_state_snapshot()
        with self._snapshot_lock:
            self._cached_snapshot = snap
        return snap

    def _apply_lap(self, p: Dict[str, Any], session_key: str) -> None:
        drv = str(p["driver_code"])
        st = self.drivers.setdefault(drv, {"driver_code": drv})
        prev_lap_ms = st.get("last_lap_ms")
        prev_pos = st.get("position")
        st.update(
            {
                "driver_code": drv,
                "driver_number": p.get("driver_number"),
                "constructor_id": p.get("constructor_id", st.get("constructor_id", "unknown")),
                "lap_number": p.get("lap_number"),
                "position": p.get("position"),
                "last_lap_ms": p.get("lap_time_ms"),
                "prev_lap_ms": prev_lap_ms,
                "compound": p.get("compound", st.get("compound", "UNKNOWN")),
                "tyre_life": p.get("tyre_life"),
                "stint": p.get("stint"),
                "in_pit": p.get("in_pit", False),
                "track_status": p.get("track_status", "1"),
                "gap_to_leader_s": p.get("gap_to_leader_s"),
                "prev_interval_s": st.get("interval_s"),
                "interval_s": p.get("interval_s"),
            }
        )
        # Alert on old tyres (>26 laps Soft or >34 laps Medium)
        age = st.get("tyre_life") or 0
        comp = str(st.get("compound") or "")
        if (comp == "SOFT" and age >= 22) or (comp == "MEDIUM" and age >= 32):
            self._emit_alert(
                f"TYRE-{session_key}-{drv}-L{st.get('lap_number')}",
                session_key,
                "TYRE_CLIFF_RISK",
                "MEDIUM",
                drv,
                f"{drv} high tyre age ({age}L {comp})",
                f"Stint age exceeded compound threshold on lap {st.get('lap_number')}; elevated pace drop-off risk.",
                {"compound": comp, "tyre_age": age, "lap": st.get("lap_number")},
            )

    @staticmethod
    def _coerce_seconds(value: Any) -> Optional[float]:
        """Parses OpenF1 interval/gap values which may be numeric, '+1.234', or '+1 LAP'."""
        if value is None or isinstance(value, bool):
            return None
        if isinstance(value, (int, float)):
            val = float(value)
            return val if np.isfinite(val) else None
        if isinstance(value, str):
            raw = value.strip().replace("s", "").replace("S", "")
            if not raw:
                return None
            try:
                val = float(raw)
            except ValueError:
                return None
            return val if np.isfinite(val) else None
        return None

    def _resolve_driver_code(self, p: Dict[str, Any]) -> str:
        if p.get("driver_code"):
            return str(p["driver_code"])
        dn = p.get("driver_number")
        if dn is not None:
            resolver = getattr(self.provider, "resolve_driver_code", None)
            if callable(resolver):
                try:
                    resolved = resolver(dn)
                except Exception:
                    resolved = None
                if resolved:
                    return str(resolved)
            for code, info in self.drivers.items():
                if info.get("driver_number") == dn and not str(code).startswith("#"):
                    return code
            return f"#{dn}"
        return "UNKNOWN"

    def _state_for_driver_number(self, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Runs a driver_number through provider driver metadata, migrating any placeholder entry."""
        dn = p.get("driver_number")
        if dn is None or str(dn) == "":
            return None
        drv = self._resolve_driver_code(p)
        placeholder = f"#{dn}"
        if drv != placeholder and placeholder in self.drivers and drv not in self.drivers:
            old = self.drivers.pop(placeholder)
            merged = dict(old)
            merged.update({"driver_code": drv, "driver_number": dn})
            self.drivers[drv] = merged
        return self.drivers.setdefault(drv, {"driver_code": drv, "driver_number": dn})

    def _apply_telemetry(self, p: Dict[str, Any]) -> None:
        drv = self._resolve_driver_code(p)
        st = self._state_for_driver_number(p) if p.get("driver_number") is not None else None
        if st is None:
            st = self.drivers.setdefault(drv, {"driver_code": drv, "driver_number": p.get("driver_number")})
        drv = st.get("driver_code", drv)
        x, y = p.get("x"), p.get("y")
        # Sparse events (e.g. location-only or car_data-only payloads) must not erase fields
        # previously observed from another telemetry channel for the same driver.
        updates: Dict[str, Any] = {}
        if x is not None:
            updates["x"] = x
        if y is not None:
            updates["y"] = y
        speed = p.get("speed_kmh") if p.get("speed_kmh") is not None else p.get("speed")
        if speed is not None:
            parsed_speed = self._coerce_seconds(speed)
            if parsed_speed is not None:
                updates["speed_kmh"] = parsed_speed
        gear = p.get("gear") if p.get("gear") is not None else p.get("n_gear")
        if gear is not None:
            updates["gear"] = gear
        throttle = p.get("throttle_pct") if p.get("throttle_pct") is not None else p.get("throttle")
        if throttle is not None:
            parsed_throttle = self._coerce_seconds(throttle)
            if parsed_throttle is not None:
                updates["throttle_pct"] = parsed_throttle
        if p.get("brake") is not None:
            updates["brake"] = p.get("brake")
        if p.get("provenance") is not None:
            updates["provenance"] = p.get("provenance")
        elif "provenance" not in st:
            updates["provenance"] = "observed"
        st.update(updates)
        # Strictly causal forward-only online HMM map matching (Defect #18)
        if x is not None and y is not None:
            meta = self.provider.get_session_metadata()
            cid = str(meta.get("circuit_id") or "")
            if cid:
                matcher_key = f"{cid}:{drv}"
                if matcher_key not in self._causal_matchers:
                    circ = self.sqlite.get_circuit(cid)
                    self._causal_matchers[matcher_key] = CausalOnlineHMMMapMatcher(circ) if circ and circ.get("geometry") else None
                m = self._causal_matchers.get(matcher_key)
                if m is not None:
                    matched = m.step(float(x), float(y))
                    st["causal_corner"] = matched.get("nearest_corner")
                    st["causal_phase"] = matched.get("phase")

    def _apply_weather(self, p: Dict[str, Any], session_key: str) -> None:
        prev_rain = self.weather.get("rainfall")
        self.weather = p
        if prev_rain is False and p.get("rainfall") is True:
            self._emit_alert(
                f"WX-{session_key}-RAIN",
                session_key,
                "WEATHER_CHANGE",
                "HIGH",
                None,
                "Rainfall detected on circuit",
                "Track weather sensor switched to rainfall=True; evaluate Intermediate crossover window.",
                p,
            )

    def _apply_race_control(self, p: Dict[str, Any], session_key: str) -> None:
        self.race_control.appendleft(p)
        msg = str(p.get("message") or "").upper()
        if any(k in msg for k in ("SAFETY CAR", "VIRTUAL SAFETY CAR", "RED FLAG")):
            self._emit_alert(
                f"RC-{session_key}-{p.get('lap_number')}-{msg[:12]}",
                session_key,
                "RACE_CONTROL",
                "HIGH",
                None,
                "Race Control Neutralisation",
                str(p.get("message") or ""),
                p,
            )

    def _driver_state_by_number(self, p: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        return self._state_for_driver_number(p)

    def _apply_openf1_position(self, p: Dict[str, Any]) -> None:
        st = self._driver_state_by_number(p)
        if st is None:
            return
        pos = p.get("position")
        if pos is not None:
            try:
                st["position"] = int(pos)
            except (TypeError, ValueError):
                st["position"] = pos

    def _apply_openf1_interval(self, p: Dict[str, Any]) -> None:
        st = self._driver_state_by_number(p)
        if st is None:
            return
        interval = self._coerce_seconds(p.get("interval"))
        if interval is not None:
            st["prev_interval_s"] = st.get("interval_s")
            st["interval_s"] = interval
        gap = self._coerce_seconds(p.get("gap_to_leader"))
        if gap is not None:
            st["gap_to_leader_s"] = gap

    def _apply_openf1_stint(self, p: Dict[str, Any]) -> None:
        st = self._driver_state_by_number(p)
        if st is None:
            return
        if p.get("compound"):
            st["compound"] = str(p["compound"]).upper()
        if p.get("stint_number") is not None:
            st["stint"] = p.get("stint_number")

    def _apply_openf1_pit(self, p: Dict[str, Any]) -> None:
        st = self._driver_state_by_number(p)
        if st is None:
            return
        st["in_pit"] = True

    def _update_encounters_and_forecasts(self, season: int, round_num: int, session_key: str) -> None:
        ordered = sorted(
            [d for d in self.drivers.values() if d.get("position") is not None],
            key=lambda d: d["position"],
        )
        encounters: List[Dict[str, Any]] = []
        forecasts: List[Dict[str, Any]] = []

        # Score any expired prospective forecasts (+3 laps elapsed)
        cur_max_lap = max((d.get("lap_number") or 0 for d in ordered), default=0)
        to_score = [k for k, v in self._pending_horizon_checks.items() if cur_max_lap >= v["target_lap"]]
        for fid in to_score:
            chk = self._pending_horizon_checks.pop(fid)
            att_d = self.drivers.get(chk["attacker"])
            def_d = self.drivers.get(chk["defender"])
            if att_d and def_d and att_d.get("position") and def_d.get("position"):
                actual = 1.0 if int(att_d["position"]) < int(def_d["position"]) else 0.0
                brier = round((chk["prob"] - actual) ** 2, 4)
                self.sqlite.score_prospective_forecast(fid, actual, brier_score=brier)

        for i in range(1, len(ordered)):
            att = ordered[i]
            dfn = ordered[i - 1]
            gap = att.get("interval_s")
            if gap is None or gap <= 0.0 or gap > 3.0:
                continue

            prev_gap_raw = att.get("prev_interval_s")
            has_prev_int = prev_gap_raw is not None
            prev_gap = float(prev_gap_raw) if has_prev_int else np.nan
            closing = round(prev_gap - float(gap), 3) if has_prev_int else np.nan
            att_lt = att.get("last_lap_ms")
            def_lt = dfn.get("last_lap_ms")
            has_lap_times = att_lt is not None and def_lt is not None
            pace_delta = round((float(def_lt) - float(att_lt)) / 1000.0, 3) if has_lap_times else np.nan
            att_age_raw = att.get("tyre_life")
            def_age_raw = dfn.get("tyre_life")
            has_tyre = att_age_raw is not None and def_age_raw is not None
            att_age = float(att_age_raw) if att_age_raw is not None else np.nan
            def_age = float(def_age_raw) if def_age_raw is not None else np.nan
            tyre_delta = (def_age - att_age) if has_tyre else np.nan
            lap_n = int(att.get("lap_number") or 1)
            is_neut = any(c in str(att.get("track_status") or "1") for c in ("4", "5", "6", "7"))

            encounters.append(
                {
                    "attacker": att["driver_code"],
                    "defender": dfn["driver_code"],
                    "position_battle": f"P{dfn['position']}-P{att['position']}",
                    "interval_s": round(float(gap), 3),
                    "closing_rate_s": closing if np.isfinite(closing) else None,
                    "tyre_age_delta": int(tyre_delta) if np.isfinite(tyre_delta) else None,
                }
            )

            # Generate operational overtake forecast using exact 16-col missingness schema
            if self._overtake_artifact is not None and not is_neut and lap_n >= 3:
                x_vec = np.array(
                    [[
                        float(gap),
                        prev_gap,
                        closing if np.isfinite(closing) else np.nan,
                        pace_delta if np.isfinite(pace_delta) else np.nan,
                        pace_delta if np.isfinite(pace_delta) else np.nan,
                        att_age,
                        def_age,
                        tyre_delta,
                        np.nan,
                        min(1.0, lap_n / 58.0),
                        1.0 if float(gap) <= 1.05 else 0.0,
                        float(att["position"]),
                        np.nan,
                        1.0 if has_prev_int else 0.0,
                        1.0 if has_lap_times else 0.0,
                        1.0 if has_tyre else 0.0,
                    ]],
                    dtype=float,
                )
                prob = float(np.clip(_predict_overtake_artifact(self._overtake_artifact, x_vec)[0], 0.01, 0.99))
                forecasts.append(
                    {
                        "attacker": att["driver_code"],
                        "defender": dfn["driver_code"],
                        "lap_number": lap_n,
                        "interval_s": round(float(gap), 3),
                        "closing_rate_s": closing if np.isfinite(closing) else None,
                        "predicted_prob": round(prob, 4),
                        "model_id": self._overtake_model_meta["model_id"],
                        "validation_status": self._overtake_model_meta["stage"],
                        "abstained": False,
                    }
                )
                # Log immutable prospective forecast BEFORE +3 laps occur
                fid = f"{session_key}-L{lap_n:02d}-{att['driver_code']}-{dfn['driver_code']}"
                if fid not in self._pending_horizon_checks:
                    self._pending_horizon_checks[fid] = {
                        "attacker": att["driver_code"],
                        "defender": dfn["driver_code"],
                        "target_lap": lap_n + 3,
                        "prob": round(prob, 4),
                    }
                    self.sqlite.record_prospective_forecast(
                        {
                            "forecast_id": fid,
                            "mode": "EMULATOR" if self.provider.is_emulated else "LIVE",
                            "model_id": self._overtake_model_meta["model_id"],
                            "season": season,
                            "round_number": round_num,
                            "session_code": "R",
                            "prediction_ts": datetime.now(timezone.utc).isoformat(),
                            "lap_number": lap_n,
                            "horizon": "3_LAPS",
                            "subject_key": f"{att['driver_code']}>{dfn['driver_code']}",
                            "predicted_prob": round(prob, 4),
                            "ci_low": round(max(0.0, prob - 0.14), 3),
                            "ci_high": round(min(1.0, prob + 0.14), 3),
                            "features": {"interval_s": float(gap), "has_prev_interval": has_prev_int, "has_tyre": has_tyre},
                        }
                    )

                if prob >= 0.52:
                    tyre_txt = f"{int(tyre_delta):+d}L" if np.isfinite(tyre_delta) else "N/A"
                    cls_txt = f"{closing:+.2f}s/lap" if np.isfinite(closing) else "N/A"
                    self._emit_alert(
                        f"OVT-{session_key}-L{lap_n}-{att['driver_code']}-{dfn['driver_code']}",
                        session_key,
                        "OVERTAKE_THREAT",
                        "HIGH" if prob >= 0.68 else "MEDIUM",
                        att["driver_code"],
                        f"{att['driver_code']} attacking {dfn['driver_code']} ({prob*100:.0f}%)",
                        f"Gap {gap:.2f}s (closing {cls_txt}, tyre delta {tyre_txt}). Model {self._overtake_model_meta['model_id']}.",
                        {"prob": round(prob, 3), "gap": gap},
                    )

        self.active_encounters = encounters
        self.forecasts = sorted(forecasts, key=lambda x: x["predicted_prob"], reverse=True)

    def _emit_alert(
        self,
        alert_id: str,
        session_key: str,
        alert_type: str,
        severity: str,
        driver_code: Optional[str],
        title: str,
        message: str,
        evidence: Dict[str, Any],
    ) -> None:
        alert = {
            "alert_id": alert_id,
            "session_key": session_key,
            "alert_type": alert_type,
            "severity": severity,
            "driver_code": driver_code,
            "title": title,
            "message": message,
            "evidence": evidence,
            "created_at": datetime.now(timezone.utc).isoformat(),
        }
        if self.sqlite.insert_alert(alert):
            self.alerts.appendleft(alert)

    def get_state_snapshot(self) -> Dict[str, Any]:
        p_health = self.provider.health()
        freshness_s = (
            round(time.monotonic() - self._last_event_wall, 1) if self._last_event_wall is not None else None
        )
        phase = p_health.get("session_phase")
        session_is_live = p_health.get("session_is_live")
        paused = bool(p_health.get("paused", False))
        provider_errored = bool(p_health.get("error_kind") or p_health.get("last_error") or p_health.get("auth_expired"))
        if provider_errored or (not p_health.get("connected", True) and phase not in ("ENDED", "UPCOMING", "NO_SESSION")):
            conn_state = "DISCONNECTED"
            reason = p_health.get("last_error") or p_health.get("session_detail") or "Provider is disconnected."
        elif phase in ("ENDED", "UPCOMING", "NO_SESSION") or session_is_live is False:
            conn_state = "INACTIVE"
            reason = p_health.get("session_detail") or "Provider session is not currently live."
        elif not p_health.get("connected", True):
            conn_state = "DISCONNECTED"
            reason = p_health.get("session_detail") or "Provider is disconnected."
        elif freshness_s is None:
            conn_state = "AWAITING_DATA"
            reason = "Provider connected, but no telemetry events have been received yet."
        elif freshness_s > self._stale_after_s and not paused:
            conn_state = "STALE"
            reason = f"No new telemetry events for {freshness_s}s (threshold {self._stale_after_s}s)."
        elif self._stats["duplicates_dropped"] > 0 or self._stats["out_of_order_dropped"] > 0:
            conn_state = "DEGRADED_RECOVERED"
            reason = "Stream recovered after duplicate or out-of-order messages."
        elif p_health.get("degraded"):
            conn_state = "DEGRADED"
            channel_errors = p_health.get("channel_errors") or {}
            reason = "Some provider channels failed: " + ", ".join(
                f"{ch} ({msg})" for ch, msg in sorted(channel_errors.items())
            )
        else:
            conn_state = "HEALTHY"
            reason = "Provider connected and telemetry events are fresh."

        tower = sorted(
            self.drivers.values(),
            key=lambda d: (d.get("position") is None, d.get("position") or 999),
        )
        session = self.provider.get_session_metadata()
        session_year = str(session.get("season") or session.get("year") or "")
        return {
            "mode": "HISTORICAL_EMULATOR" if self.provider.is_emulated else "LIVE_STREAM",
            "session": session,
            "regulations": get_season_regulations(int(session_year)) if session_year.isdigit() else None,
            "connection_health": conn_state,
            "connection_reason": reason,
            "freshness_s": freshness_s,
            "staleness": {
                "freshness_s": freshness_s,
                "is_stale": conn_state == "STALE",
                "threshold_s": self._stale_after_s,
                "has_received_events": self._last_event_wall is not None,
            },
            "provider_health": p_health,
            "stats": dict(self._stats),
            "intelligence_radar": {
                "active_close_battles": len(self.active_encounters),
                "high_probability_threats": sum(1 for f in self.forecasts if f["predicted_prob"] >= 0.52),
                "top_threat": self.forecasts[0] if self.forecasts else None,
                "active_alerts": len(self.alerts),
            },
            "timing_tower": [dict(driver) for driver in tower],
            "weather": dict(self.weather),
            "race_control": list(self.race_control)[:10],
            "active_encounters": self.active_encounters,
            "overtake_forecasts": self.forecasts,
            "alerts": list(self.alerts)[:15],
        }
