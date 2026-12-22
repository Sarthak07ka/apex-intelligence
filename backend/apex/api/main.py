from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from apex.api.routers import circuits_events, core, intelligence_sim, live, predictive_research, telemetry_counterfactual
from apex.config import settings

app = FastAPI(
    title="APEX Intelligence API",
    description="Formula 1 Research, Historical Intelligence, Predictive Analytics, Simulation & Live Telemetry API",
    version="0.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins_list,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def security_headers_middleware(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    return JSONResponse(
        status_code=500,
        content={"error": "internal_server_error", "detail": str(exc)[:300]},
    )


app.include_router(core.router)
app.include_router(circuits_events.router)
app.include_router(intelligence_sim.router)
app.include_router(predictive_research.router)
app.include_router(live.router)
app.include_router(telemetry_counterfactual.router)
