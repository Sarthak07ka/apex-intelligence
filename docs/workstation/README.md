# APEX historical workstation

The connected workstation uses a separate local snapshot. It includes only permitted development races from 2022 through 2025 round 22. The API also validates race identity and checks season, round and session inside telemetry queries. The workstation server exposes the bounded read APIs plus the existing readiness registry.

## Start locally

From the repository root, install the backend requirements in your Python environment and the frontend dependencies.

```bash
python -m pip install -r backend/requirements.txt
npm ci --prefix frontend
```

Create a snapshot from an existing APEX data directory that contains the analytical DuckDB store, operations SQLite store and `parquet/telemetry/` directory. Choose a new destination. The source is read only. This local snapshot is 616 MB, approximately.

```bash
PYTHONPATH=backend python backend/scripts/snapshot_workstation.py /path/to/apex/data /path/to/new/dev-snapshot
```

Start the narrow API and frontend in separate terminals. Set an isolated runtime data path. The frontend proxies local API requests to port 8000.

```bash
APEX_WORKSTATION_DIR=/path/to/new/dev-snapshot APEX_DATA_DIR=/tmp/apex-workstation-runtime \
  PYTHONPATH=backend python -m uvicorn apex.api.workstation_main:app --host 127.0.0.1 --port 8000
```

```bash
npm run dev --prefix frontend -- --port 5178
```

Open [APEX locally](http://127.0.0.1:5178/). The selector offers the archived Bahrain extract for offline analysis. The [API specification](openapi.json) also appears at the local backend’s `/docs` route.

## Workspace and data contracts

| Workspace | Backing evidence | Limits |
| --- | --- | --- |
| Race Briefing | Exact race classification and race-control records | Classification is retrospective. |
| Circuit Intelligence | Season-matched source layout and race-specific archived event counts | Corner assignments remain inferred. The overlay shows assigned records and the unmapped count. |
| Race Replay | One stored location per driver in each second of a bounded window | Actual timestamps and archive source are retained. Empty bins and conflicting positions are omitted. Race-control markers are archive messages. |
| Performance Laboratory | Up to three bounded stored laps with tyre metadata | Geometry requires a matching registration. Elapsed delta is sample-relative and uses bounded distance alignment. |
| Racecraft Intelligence | Race control, overtake records, encounters and incident evidence | Classifications and corner attributions carry their original evidence limits. |
| Strategy Laboratory | Recorded tyre runs, lap times, and pit-lap flags | Scenario calculations are illustrative and depend on user inputs. Archive stint gaps remain visible. |
| Predictive Intelligence | Reconciled model readiness registry | Independent operational approval remains absent. |
| Research Intelligence | Race-grouped detector outcomes with season and attacking-driver filters | Conversion is conditional on a classified pass or defence outcome. The view is descriptive. |
| Data coverage | Materialized archive manifest | File coverage describes local partitions. Individual channel coverage varies. |

## Verification

The local snapshot exposes 90 race catalogues and 37 season-matched registrations. An HTTP smoke check loaded each race catalogue and one actual lap trace per race. Requests outside the allowed development seasons and rounds returned 404. A replay window above the allowed limit returned 422.

The browser review covered the lap selectors, circuit overlay and corner handoff, race switching, overtake-to-replay handoff, tyre timelines, the scenario calculator, research filters, predictive-readiness labels, export, and mobile navigation. The exported Bahrain turn 8 sample contained 35 source-labelled rows across two laps. The production JavaScript entry is approximately 88.9 kB gzip.

```bash
node --test frontend/src/*.test.js
npm run build --prefix frontend
APEX_DATA_DIR=/tmp/apex-workstation-tests PYTHONPATH=backend python -m pytest \
  backend/tests/test_workstation_archive.py backend/tests/test_phase1_execution_guard.py \
  backend/tests/test_reconciliation_holdout_guard.py backend/tests/test_api_integration.py -q
```

The workstation remains local. Live race ingestion, independent validation, and the broader backend correctness work have separate release gates and are tracked in the backend resume notes.

## Definitive workstation

The command centre, track and telemetry, driver and constructor, racecraft, tyres, strategy, predictive intelligence and research domains share the archive and use secondary navigation. Press Control/Command+K to find a workspace. Copy the address after selecting a race, comparison, turn or event to reopen that context. Replay time is in seconds from the provider’s session origin. Pause or deliberately scrub to update the address. A Grand Prix change clears selections from the previous race.

The narrow API adds GET /api/v1/workstation/prediction-evidence and GET /api/v1/workstation/scientific-evidence. These read the checked-in archived aggregate reports and return HTTP 503 if the expected development scope or the report is missing. They expose sample counts, calibration or intervals, benchmarks and supporting assumptions. The prediction readiness registry remains authoritative. No endpoint triggers training, validation or prediction. The tyre, field and strategy observations use the existing race overview. Existing archive routes and response formats are unchanged.

The historical atlas shows the catalogue served by the current local snapshot. The verified instance had 90 race sessions and 37 season-matched registrations, with race telemetry only. Weather instruments, qualifying telemetry and live connections require separately eligible sources. The old frontend checkpoints remain available in Git.

Run the browser suite from the repository root after the startup steps above. Install Playwright in an isolated directory to avoid adding application dependencies. Set APEX_CHROME_PATH to an existing Chrome binary, or install Chromium with Playwright.

```bash
npm install --prefix /tmp/apex-browser-qa playwright
NODE_PATH=/tmp/apex-browser-qa/node_modules \
  APEX_CHROME_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  APEX_BROWSER_OUTPUT=/tmp/apex-workstation-browser \
  node frontend/review/workstation-browser.cjs
```

See the [execution checkpoint](FRONTEND_EXECUTION.md) and [capability inventory](capabilities.json) for current verification and remaining dependencies.

## Phase II workbench

The same startup commands above apply to the scientific-maturity branch. Explorer is the default presentation. Choose Analyst or Researcher in the workspace bar. Mode, race and active investigation context travel in the URL. The Intelligence Guide is available on every route. Its local retrieval answers questions about documented measurements and can decline questions outside the archive.

The narrow service now exposes manifest-matched audit aggregates, observed weather and qualifying results, archive origin-coverage research on 2022–2024, additional detector denominator fields, and read-only prospective readiness evidence. Consult the current [OpenAPI specification](openapi.json). These routes do not execute predictions, mutate ledgers, or acquire protected data.

Record the current preview and run the reduced-motion WebKit smoke checks using the same separate Playwright installation as the main suite.

```bash
/tmp/apex-browser-qa/node_modules/.bin/playwright install webkit ffmpeg
NODE_PATH=/tmp/apex-browser-qa/node_modules \
  APEX_BROWSER_OUTPUT=/tmp/apex-phase2-review \
  node frontend/review/phase2-webkit.cjs
NODE_PATH=/tmp/apex-browser-qa/node_modules \
  APEX_CHROME_PATH="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  APEX_BROWSER_OUTPUT=/tmp/apex-phase2-review \
  node frontend/review/phase2-walkthrough.cjs
```

See the [Phase II checkpoint](PHASE2_CHECKPOINT.md) for the current evidence, limits and next release dependencies. Earlier observations and measurements above are retained as historical review evidence.
