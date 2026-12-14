from __future__ import annotations

import asyncio
import json
from typing import Optional

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, Field
from sse_starlette.sse import EventSourceResponse

from apex.api.deps import get_duck, get_live_processor, get_sqlite, set_live_processor
from apex.live.emulator import HistoricalStreamEmulator
from apex.live.providers import OpenF1LiveProvider
from apex.live.stream_processor import LiveStreamProcessor
from apex.live.weekend_detector import WeekendDetector

router = APIRouter(prefix="/api/v1/live", tags=["live-telemetry"])


class EmulatorStartRequest(BaseModel):
    season: int = Field(ge=2022, le=2027)
    round_number: int = Field(ge=1, le=30)
    speed_multiplier: float = Field(default=25.0, ge=0.5, le=120.0)


class EmulatorControlRequest(BaseModel):
    action: str = Field(pattern="^(pause|resume|seek_lap|set_speed|fault_inject|step)$")
    lap_number: Optional[int] = Field(default=None, ge=1, le=90)
    speed_multiplier: Optional[float] = Field(default=None, ge=0.5, le=120.0)
    step_seconds: Optional[float] = Field(default=20.0, ge=1.0, le=300.0)
    outage_active: Optional[bool] = None
    duplicate_rate: Optional[float] = Field(default=None, ge=0.0, le=0.5)
    out_of_order_rate: Optional[float] = Field(default=None, ge=0.0, le=0.5)
    drop_rate: Optional[float] = Field(default=None, ge=0.0, le=0.5)


@router.get("/detect")
def detect_weekend(check_online: bool = False) -> dict:
    det = WeekendDetector(get_duck())
    return det.detect_status(check_online=check_online)


@router.post("/emulator/start")
def start_emulator(req: EmulatorStartRequest) -> dict:
    em = HistoricalStreamEmulator(
        season=req.season,
        round_number=req.round_number,
        speed_multiplier=req.speed_multiplier,
        duck=get_duck(),
        sqlite=get_sqlite(),
    )
    proc = LiveStreamProcessor(em, get_sqlite())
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
    em = proc.provider
    if req.action == "pause":
        em.paused = True
    elif req.action == "resume":
        em.paused = False
    elif req.action == "set_speed" and req.speed_multiplier is not None:
        em.speed_multiplier = req.speed_multiplier
    elif req.action == "seek_lap" and req.lap_number is not None:
        em.seek_to_lap(req.lap_number)
        events = em.step_seconds(15.0)
        return proc.process_events(events)
    elif req.action == "step":
        events = em.step_seconds(req.step_seconds or 20.0)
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
    return proc.get_state_snapshot()


@router.post("/openf1/connect")
def connect_openf1(session_key: str = "latest") -> dict:
    prov = OpenF1LiveProvider(session_key=session_key)
    proc = LiveStreamProcessor(prov, get_sqlite())
    state = proc.tick()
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
                snap = proc.tick()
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
                snap = proc.tick()
                yield {"event": "state", "data": json.dumps({"active": True, **snap})}
            else:
                yield {"event": "state", "data": json.dumps({"active": False, "mode": "IDLE"})}
            await asyncio.sleep(1.0)

    return EventSourceResponse(event_gen())
