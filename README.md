# APEX Intelligence

**APEX Intelligence** is an integrated Formula 1 historical research, predictive analytics, counterfactual strategy simulation, and real-time streaming telemetry workstation covering 2022–2026+ Grands Prix.

## Quick Start

Run `docker compose up --build` with Docker Compose 2.24+ and open
`http://localhost:5173`. The web app proxies API and live telemetry requests
to the backend. API docs are available at `http://localhost:8000/docs`.
A fresh checkout starts with no historical race database. To populate it,
run the acquisition and processing commands below before starting the stack.
Copy `.env.example` to `.env` to configure optional provider credentials.

For local development, use Python 3.12 and Node.js 22.12+ (Node.js 22 LTS recommended).

### 1. Backend Setup
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt
cp .env.example .env
```

### 2. Acquire & Process Historical Data (Reproducible)
```bash
# Acquire 2022-2026 calendars, results, qualifying, laps, circuits, and telemetry
python backend/scripts/acquire_historical.py

# Run analytical extraction (encounters, overtakes, autopsies, incidents, corner metrics, driver DNA)
python backend/scripts/process_historical.py

# Train & validate zero-leakage predictive models
python backend/scripts/train_models.py

# Run reproducible statistical research publications
python backend/scripts/run_research.py
```

### 3. Start Backend & Frontend
```bash
# Terminal 1: FastAPI + WebSocket/SSE server
uvicorn apex.api.main:app --app-dir backend --host 127.0.0.1 --port 8000

# Terminal 2: React + TypeScript + Vite workstation
cd frontend && npm ci && npm run dev
```

### 4. Run Automated Tests & Benchmarks
```bash
pytest backend/tests -v
python backend/scripts/benchmark_perf.py
```

With both servers running, verify every web workspace at desktop and mobile widths:

```bash
pip install playwright
python -m playwright install chromium
python scripts/verify_browser.py
python scripts/verify_browser_failures.py
```

After importing a race with lap data, add `--emulator-race 2022:1` to test
starting and pausing its stream in the browser.
