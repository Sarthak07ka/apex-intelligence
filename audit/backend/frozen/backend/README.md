# APEX research API

Run from repository root: `.venv/bin/python backend/app.py --port 8000`.
Ingest a race: `.venv/bin/python backend/app.py --ingest 2024 --round 1 --detail`.
Ingest a season's classified results: `.venv/bin/python backend/app.py --ingest 2024`.
Run tests: `.venv/bin/python -m unittest discover -s backend -v`.

SQLite stores source envelopes, ingestion jobs, classified results, merged lap timing records and pit stops. Identical requests are cached persistently. Re-running ingestion resumes through cached pages. Pagination merges per-driver timing fragments into one lap container, reconciled by driver ID. Position changes remain unvalidated candidates and have no invented geographic location. A missing incident dataset is unavailable, not a count of zero.

GET `/api/health`, `/api/coverage`, `/api/jobs`, `/api/races?season=2024`, `/api/race?season=2024&round=1`, `/api/research?season=2024&round=8`. POST `/api/ingest` accepts `{ "season": 2024, "round": 1, "detail": true }`. Local origin restriction and a cross-process ingestion lock guard triggering. This is a local-only server, bound to loopback, not an Internet deployment. Read APIs allow CORS for the local frontend. No terminal execution route exists.

Source: Jolpica Ergast-compatible API, attribution included in source URL provenance. Dependency `certifi` supplies up-to-date CA certificates; system trust is used if unavailable. TLS verification stays enabled. Cache and job database are under `backend/data` (override `APEX_DATA_DIR`). Backend depends only on Python standard library apart from optional certifi. Research uses separate FastF1/scipy dependencies in shared venv.

Limitations: no full telemetry or tyre/incident inference in this adapter; no validated on-track overtake counts; lap endpoints can be rate limited; raw source results are not independently verified steward evidence. Do not deploy this local development server publicly without authentication, quotas and a production server.

GET `/api/comparison?season=2024` provides descriptive driver and constructor aggregates: Grand Prix points, wins, podiums, starts, finishes, mean classification position and population classification-position standard deviation. Constructor denominators are car starts. Driver transfers are retained by constructor identity and each result remains available in `series`. Sprint points and championship penalty adjustments are excluded; this is not official championship standings or a causal skill ranking. The response includes the exact methodology and confounders. Tests cover transfers, DNS exclusion, classification dispersion, team point reconciliation and empty coverage.
