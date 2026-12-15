# APEX Intelligence
A local Formula One research workstation with genuine historical source ingestion, durable execution monitoring and an incremental telemetry investigation slice. Full programme requirements remain incomplete; see KNOWN_ISSUES.md.

## Run
From this directory:
```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/python backend/app.py --port 8000
```
In another terminal:
```sh
cd frontend
npm install
npm run dev -- --host 127.0.0.1
```
Open the Vite URL shown in the terminal. Backend API uses port 8000.

## Reproduce sources
```sh
.venv/bin/python backend/app.py --ingest 2024 --round 1 --detail
.venv/bin/python research/ingest_openf1.py
.venv/bin/python -m unittest discover -s backend -v
.venv/bin/python -m unittest discover -s research/tests -v
```
`GET /api/coverage`, `/api/jobs`, `/api/races?season=2024`, `/api/race?season=2024&round=1`, `/api/research?season=2024&round=8` expose current artifacts. See backend/README.md for the API contract. Local source caches/database are reproducible and excluded from version control. This app is not publicly deployed. Attribution and restrictions are documented in DATA_SOURCES.md.

See [Phase 2 archive](PHASE_2.md) for batch acquisition, checkpoints and research gates.
