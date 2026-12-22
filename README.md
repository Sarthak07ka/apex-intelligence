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

### 2. Import historical records and enrich the archive

Download the [F1DB v2026.23.0 CSV archive](https://github.com/f1db/f1db/releases/download/v2026.23.0/f1db-csv.zip)
and import the calendar and classifications for 2022–2026. F1DB is licensed
under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

```bash
python backend/scripts/import_f1db.py /path/to/f1db-csv.zip --seasons 2022 2023 2024 2025 2026
```

Then enrich the archive with official timing and selected telemetry. Run each
command to completion before starting the next writer or launching the app.

```bash
python backend/scripts/acquire_historical.py --seasons 2022 --skip-metadata --skip-jolpica-laps --skip-openf1 --fastf1-lap-seasons 2022 --fastf1-races 2022:10 2022:14
python backend/scripts/acquire_historical.py --seasons 2023 2024 2025 --skip-metadata --skip-jolpica-laps --openf1-laps-limit 72 --telemetry-races 2024:12 2025:1
python backend/scripts/process_historical.py
python backend/scripts/run_research.py
python backend/scripts/train_models.py
```

The race library distinguishes records, lap timing, and telemetry. Provider
availability varies by session, and the acquisition commands can resume
completed work from the local manifest. See [archive coverage and research](docs/ARCHIVE_RESEARCH.md) for the checked dataset and study results.

### 3. Start Backend & Frontend

```bash
npm --prefix frontend ci
./scripts/start_dev.sh
```

Open `http://127.0.0.1:5173`. If a development port is already in use, set
`APEX_DEV_BACKEND_PORT` or `APEX_DEV_FRONTEND_PORT` before running the script.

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

The dashboard photograph is [2024 British Grand Prix, Hamilton (2)](https://commons.wikimedia.org/wiki/File:2024_British_Grand_Prix,_Hamilton_(2).jpg) by Jen Ross, licensed under [CC BY 2.0](https://creativecommons.org/licenses/by/2.0/). The image is resized and cropped for display.
