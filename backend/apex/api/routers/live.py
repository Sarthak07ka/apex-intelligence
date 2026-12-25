from __future__ import annotations

import asyncio
import json
from copy import copy
from typing import Optional

from fastapi import APIRouter, HTTPException, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sse_starlette.sse import EventSourceResponse
from starlette.concurrency import run_in_threadpool

from apex.api.deps import get_duck, get_live_processor, get_sqlite, set_live_processor
from apex.live.emulator import HistoricalStreamEmulator, RaceDataUnavailable
from apex.live.providers import OpenF1LiveProvider
from apex.live.stream_processor import LiveStreamProcessor
from apex.live.weekend_detector import WeekendDetector

router = APIRouter(prefix="/api/v1/live", tags=["live-telemetry"])


class EmulatorStartRequest(BaseModel):
    season: int = Field(ge=2022, le=2027)
    round_number: int = Field(ge=1, le=30)
    speed_multiplier: float = Field(default=25.0, ge=0.5, le=120.0, allow_inf_nan=False)


class EmulatorControlRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: str = Field(pattern="^(pause|resume|seek_lap|set_speed|fault_inject|step)$")
    lap_number: Optional[int] = Field(default=None, ge=1, le=90)
    speed_multiplier: Optional[float] = Field(default=None, ge=0.5, le=120.0, allow_inf_nan=False)
    step_seconds: float = Field(default=20.0, ge=1.0, le=300.0, allow_inf_nan=False)
    outage_active: Optional[bool] = None
    duplicate_rate: Optional[float] = Field(default=None, ge=0.0, le=0.5, allow_inf_nan=False)
    out_of_order_rate: Optional[float] = Field(default=None, ge=0.0, le=0.5, allow_inf_nan=False)
    drop_rate: Optional[float] = Field(default=None, ge=0.0, le=0.5, allow_inf_nan=False)

    @model_validator(mode="after")
    def validate_action(self) -> EmulatorControlRequest:
        allowed = {
            "pause": set(),
            "resume": set(),
            "step": {"step_seconds"},
            "seek_lap": {"lap_number"},
            "set_speed": {"speed_multiplier"},
            "fault_inject": {"outage_active", "duplicate_rate", "out_of_order_rate", "drop_rate"},
        }[self.action]
        unexpected = self.model_fields_set - {"action"} - allowed
        if unexpected:
            raise ValueError(f"Unexpected fields for {self.action}: {', '.join(sorted(unexpected))}")
        if allowed and all(getattr(self, name) is None for name in allowed):
            raise ValueError(f"{self.action} requires a value for one of {', '.join(sorted(allowed))}")
        return self


@router.get("/detect")
def detect_weekend(check_online: bool = False) -> dict:
    det = WeekendDetector(get_duck())
    return det.detect_status(check_online=check_online)


@router.post("/emulator/start")
def start_emulator(req: EmulatorStartRequest) -> dict:
    try:
        em = HistoricalStreamEmulator(
            season=req.season,
            round_number=req.round_number,
            speed_multiplier=req.speed_multiplier,
            duck=get_duck(),
            sqlite=get_sqlite(),
        )
    except RaceDataUnavailable as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    proc = LiveStreamProcessor(em, get_sqlite(), min_poll_interval_s=0.25)
    # Advance initial 60s of race so timing tower & initial state populate immediately
    events = em.step_seconds(60.0)
    state = proc.process_events(events)
    set_live_processor(proc)
    return state


@router.post("/emulator/control")
def control_emulator(req: EmulatorControlRequest) -> dict:
    proc = get_live_processor()
    if proc is None or not isinstance(proc.provider, HistoricalStreamEmulator):
        return {"active": False, "reason": "Historical stream emulator is not running."}
    replacement: Optional[LiveStreamProcessor] = None
    with proc._poll_lock:
        em = proc.provider
        if req.action == "pause":
            em.paused = True
        elif req.action == "resume":
            em.paused = False
        elif req.action == "set_speed" and req.speed_multiplier is not None:
            em.speed_multiplier = req.speed_multiplier
        elif req.action == "seek_lap" and req.lap_number is not None:
            if em.outage_active:
                raise HTTPException(status_code=409, detail="End the simulated outage before seeking.")
            # Share the read-only timeline, but rebuild the tower and event history
            # independently so a rewind cannot retain future laps or deduplication keys.
            replay = copy(em)
            if not replay.seek_to_lap(req.lap_number):
                raise HTTPException(status_code=422, detail="Lap unavailable for this race.")
            replacement = LiveStreamProcessor(replay, proc.sqlite, min_poll_interval_s=0.25)
            state = replacement.process_events(replay.step_seconds(15.0))
        elif req.action == "step":
            events = em.step_seconds(req.step_seconds)
            return proc.process_events(events)
        elif req.action == "fault_inject":
            if req.outage_active is not None:
                em.outage_active = req.outage_active
            if req.duplicate_rate is not None:
                em.inject_duplicate_rate = req.duplicate_rate
            if req.out_of_order_rate is not None:
                em.inject_out_of_order_rate = req.out_of_order_rate
            if req.drop_rate is not None:
                em.inject_drop_rate = req.drop_rate
        if replacement is None:
            snap = proc.get_state_snapshot()
            with proc._snapshot_lock:
                proc._cached_snapshot = snap
            return snap
    set_live_processor(replacement)
    return state


def _close_live_provider(prov: object) -> None:
    close = getattr(prov, "close", None)
    if callable(close):
        try:
            close()
        except Exception:
            pass


_OPENF1_ERROR_MESSAGES = {
    "auth": "OpenF1 rejected the configured credentials (HTTP 401/403). Verify OPENF1_API_KEY.",
    "rate_limit": "OpenF1 rate limit reached (HTTP 429). Retry after the provider cooldown.",
    "not_found": "OpenF1 returned not found for the requested live session.",
    "network": "Could not reach the OpenF1 provider.",
    "provider_error": "OpenF1 provider returned an unexpected error.",
}


@router.post("/openf1/connect")
def connect_openf1(session_key: str = "latest") -> dict:
    session_key = (session_key or "").strip()
    if not session_key or (session_key != "latest" and not session_key.isdigit()):
        raise HTTPException(status_code=422, detail="session_key must be 'latest' or a numeric OpenF1 session key.")
    prov = OpenF1LiveProvider(session_key=session_key)
    try:
        proc = LiveStreamProcessor(prov, get_sqlite(), min_poll_interval_s=2.0)
        state = proc.tick()
    except Exception as exc:
        _close_live_provider(prov)
        raise HTTPException(
            status_code=502,
            detail={"code": "openf1_connect_failed", "message": f"Unable to connect to OpenF1 live provider: {exc}"},
        ) from exc

    health = state.get("provider_health") or {}
    phase = health.get("session_phase")
    error_kind = health.get("error_kind")
    if error_kind is not None or health.get("last_error") or health.get("auth_expired"):
        _close_live_provider(prov)
        kind = str(error_kind or "provider_error")
        message = _OPENF1_ERROR_MESSAGES.get(kind, _OPENF1_ERROR_MESSAGES["provider_error"])
        detail = health.get("last_error")
        if detail:
            message = f"{message} ({detail})"
        raise HTTPException(
            status_code=503 if kind == "rate_limit" else 502,
            detail={
                "code": f"openf1_{kind}",
                "message": message,
                "error_kind": kind,
                "http_status": health.get("http_status"),
                "provider_health": health,
            },
        )

    if phase in ("NO_SESSION", "ENDED", "UPCOMING") or health.get("session_is_live") is False:
        _close_live_provider(prov)
        message = health.get("session_detail") or "The requested OpenF1 session is not currently live."
        raise HTTPException(
            status_code=409,
            detail={
                "code": "openf1_session_inactive",
                "message": f"{message} Use the historical stream emulator or connect during an active session.",
                "session_phase": phase,
                "session": state.get("session") or {},
                "provider_health": health,
            },
        )

    if health.get("connected") is False:
        _close_live_provider(prov)
        raise HTTPException(
            status_code=502,
            detail={
                "code": "openf1_provider_error",
                "message": _OPENF1_ERROR_MESSAGES["provider_error"],
                "provider_health": health,
            },
        )

    set_live_processor(proc)
    return state


@router.get("/state")
def get_live_state(tick: bool = True) -> dict:
    proc = get_live_processor()
    if proc is None:
        return {"active": False, "mode": "IDLE", "reason": "No live or emulated stream active."}
    if tick:
        return proc.tick()
    return proc.get_state_snapshot()


@router.get("/alerts")
def list_live_alerts(session_key: Optional[str] = None) -> dict:
    return {"alerts": get_sqlite().list_alerts(session_key=session_key)}


@router.websocket("/ws")
async def live_websocket(websocket: WebSocket) -> None:
    await websocket.accept()
    try:
        while True:
            proc = get_live_processor()
            if proc is not None:
                snap = await run_in_threadpool(proc.tick)
                await websocket.send_json({"active": True, **snap})
            else:
                await websocket.send_json({"active": False, "mode": "IDLE"})
            await asyncio.sleep(1.0)
    except WebSocketDisconnect:
        return


@router.get("/stream")
async def live_sse() -> EventSourceResponse:
    async def event_gen():
        while True:
            proc = get_live_processor()
            if proc is not None:
                snap = await run_in_threadpool(proc.tick)
                yield {"event": "state", "data": json.dumps({"active": True, **snap})}
            else:
                yield {"event": "state", "data": json.dumps({"active": False, "mode": "IDLE"})}
            await asyncio.sleep(1.0)

    return EventSourceResponse(event_gen())
