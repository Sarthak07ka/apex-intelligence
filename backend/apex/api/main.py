from __future__ import annotations

import json
import logging
import math
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from apex.api.deps import set_live_processor
from apex.api.routers import circuits_events, core, intelligence_sim, live, predictive_research, telemetry_counterfactual
from apex.config import settings

logger = logging.getLogger(__name__)


class _NonFiniteJSONError(ValueError):
    pass


def _reject_non_finite_constant(token: str) -> None:
    raise _NonFiniteJSONError(f"Non-finite JSON constant not allowed: {token}")


def _sanitize_json_value(value: Any) -> Any:
    if isinstance(value, float):
        return str(value) if not math.isfinite(value) else value
    if isinstance(value, dict):
        return {str(k): _sanitize_json_value(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_json_value(v) for v in value]
    if isinstance(value, BaseException):
        return str(value)
    if value is None or isinstance(value, (str, int, bool)):
        return value
    return str(value)


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        yield
    finally:
        set_live_processor(None)


app = FastAPI(
    title="APEX Intelligence API",
    description="Formula 1 Research, Historical Intelligence, Predictive Analytics, Simulation & Live Telemetry API",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def reject_non_finite_json_middleware(request: Request, call_next):
    if request.method in ("POST", "PUT", "PATCH"):
        content_type = (request.headers.get("content-type") or "").lower()
        if "application/json" in content_type:
            body = await request.body()
            if body:
                try:
                    json.loads(body, parse_constant=_reject_non_finite_constant)
                except _NonFiniteJSONError as exc:
                    return JSONResponse(status_code=422, content={"detail": str(exc)})
                except (json.JSONDecodeError, UnicodeDecodeError):
                    pass
    return await call_next(request)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"detail": _sanitize_json_value(exc.errors())},
    )


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.exception("Unhandled exception handling %s %s", request.method, request.url.path)
    return JSONResponse(
        status_code=500,
        content={"error": "internal_server_error", "detail": "An unexpected internal error occurred."},
    )


app.include_router(core.router)
app.include_router(circuits_events.router)
app.include_router(intelligence_sim.router)
app.include_router(predictive_research.router)
app.include_router(live.router)
app.include_router(telemetry_counterfactual.router)
