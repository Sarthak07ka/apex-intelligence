from __future__ import annotations

import sys
from pathlib import Path

from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from apex.api.main import app


def test_api_routes_and_security_headers() -> None:
    client = TestClient(app)

    r = client.get("/api/v1/health")
    assert r.status_code == 200
    assert r.headers.get("X-Content-Type-Options") == "nosniff"
    assert r.headers.get("X-Frame-Options") == "DENY"
    assert r.json()["status"] == "ok"

    assert client.get("/api/v1/overview").status_code == 200
    assert client.get("/api/v1/races").status_code == 200
    assert client.get("/api/v1/circuits").status_code == 200
    assert client.get("/api/v1/predictive/models").status_code == 200
    assert client.get("/api/v1/research/findings").status_code == 200
    assert client.get("/api/v1/observatory/status").status_code == 200
    assert client.get("/api/v1/live/detect").status_code == 200

    # Malformed request validation (422)
    bad_sim = client.post("/api/v1/strategy/simulate", json={"season": 1900, "round_number": 99, "driver_code": "A"})
    assert bad_sim.status_code == 422

    # Research copilot contract
    cp = client.post("/api/v1/research/copilot", json={"question": "Compare VER and NOR", "context": {}})
    assert cp.status_code == 200
    assert "answer" in cp.json()
