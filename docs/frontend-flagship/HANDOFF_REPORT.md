# APEX Intelligence — Consolidated Preservation & Engineering Handoff Report

## 1. Completed Work Summary

### A. Flagship Interactive Frontend (`frontend/flagship-experiences`)
Built the two **Immersive Race Control** (`#090E14` / `#151E28` / `#F22D40` / `#F1F4F7` / `#8292A5`) interactive 3D flagship experiences grounded on Codex's `0ae9d51` FastAPI backend without modifying backend logic, databases, or predictive models:
1. **Shared 3D WebGL Engine (`frontend/src/engine/`)**:
   - [`ApexThreeViewport.jsx`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/engine/ApexThreeViewport.jsx): Shared Three.js (`0.187.0`) WebGL stage supporting smooth damped camera transitions, drag-threshold raycasting for corners and cars, quality presets (`high`, `balanced`, `low-power`), live FPS / frame-time / draw-call telemetry, and full geometry/material/texture/renderer disposal on circuit or race change.
   - [`circuitGeometry.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/engine/circuitGeometry.js): Aspect-preserving affine coordinate mapper unifying backend circuit surveys, comparison layouts, corners, and live car positions onto the same ground space, plus curvature estimation and speed colormaps.
   - [`proceduralAssets.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/engine/proceduralAssets.js): Seeded procedural FIA tarmac & grid textures, instanced apex kerbs, barriers, grandstands, start gantry, and merged multi-part Formula cars (~3 draw calls per car via `BufferGeometryUtils.mergeGeometries`).
2. **Circuit Atlas (`frontend/src/workspaces/CircuitAtlasWorkspace.jsx`)**:
   - Supports all 27 backend-indexed circuits, layout comparison overlay, 4 camera modes (`Orbit`, `Overhead`, `Track Explore`, `Corner Focus`), keyboard corner navigation (`[` / `]`), 11 modular scientific overlay layers aligned to `research_specs/apex_research_output_specs_v1.json`, Corner Intelligence drawer (Wilson 95% CI, upstream ratio disclosure when passes > local encounters, Entry/Apex/Exit `p50`, peak braking G, seasonal corner history), and 3D cross-corner opportunity arcs (`origin_corner → completion_corner`).
3. **Race Replay Studio (`frontend/src/workspaces/RaceReplayWorkspace.jsx` & `SynchronizedTelemetryStrip.jsx`)**:
   - Multi-driver (20 cars) historical playback backed by `/api/v1/races/{s}/{r}/replay` via chunked LRU `SecondsReplayCache` with abort-on-race-switch and adjacent window prefetch (`replayController.js`).
   - Heading-aware vehicle motion strictly across valid observations (`<= 3s` gap; never fabricates across missing telemetry gaps), 6 collision-guarded cameras (`Overhead`, `Orbit`, `Chase`, `Follow`, `Trackside`, `Corner`), collapsible Timing Tower synchronized with primary + comparison drivers, independent distance-aligned dual-driver telemetry traces (`Speed`, `Throttle`, `Brake`, `Gear`, `RPM`, `Delta`), neutralisation bands (`SC`/`VSC`/`RED`), cumulative lap/sector jumps (`L-1`, `L+1`, `S1`, `S2`, `S3`), clickable overtake markers, and structured `/api/v1/overtakes/{id}/autopsy` evidence drawer.
4. **Fail-Closed API Layer & Tests**:
   - [`api.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/api.js), [`replayController.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/replayController.js), [`researchOverlays.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/contracts/researchOverlays.js), and [`fixtures.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/fixtures.js) strictly forbid silent fixture substitution on backend failure while preserving explicit opt-in Demo Mode.
   - Automated unit & contract tests: `16 passed, 0 failed` across [`api.test.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/api.test.js), [`replayController.test.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/replayController.test.js), [`scenario.test.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/scenario.test.js), and [`flagship.test.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/flagship.test.js).
   - Verified browser screenshots in [`docs/frontend-flagship/evidence/`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/docs/frontend-flagship/evidence/).

### B. Scientific Research (`research/motorsport-science`)
- Preserved independently at checkpoint `2a71a1c5d1fe1fe9ea81b6e1c82fff2bd4f65e33` (remediation of audit findings across physically isolated 90-race dev DBs `2022-01..2025-22`, untouched 25-race Codex holdout `2025-23..2026-23`, pre-encounter causal P2 overtaking controls, race-versioned corner counts, P4 clean interval/leader `0.0` fix & all-green undercut validation, P5 `NOT_GRANTED` governance disclosure, no repeat P6 exposure, and `research_specs/apex_research_output_specs_v1.json`).

---

## 2. Branches & Commit Identifiers

- **Frontend Branch:** `frontend/flagship-experiences`
  - Branched from checkpoint: `799ece23c37cd3a2ab349baa07b8a17af8e73f4f` (`frontend/replay-studio`)
  - Flagship engineering implementation commit: `ad298a4c27eeb916efa70bc0748becf6b95add0d`
  - Documentation & browser screenshot preservation commit: appended directly cleanly on top of `ad298a4c27eeb916efa70bc0748becf6b95add0d`.
- **Scientific Research Branch:** `research/motorsport-science`
  - Final Phase 1 checkpoint: `2a71a1c5d1fe1fe9ea81b6e1c82fff2bd4f65e33`
- **Untouched Production / Backend Reference:** `0ae9d515e588c139dd2dcf0bc1c8cfd4db75fe5a` (`backend/correctness-phase1`), `main` (`59f474d8723f3ad37e17b2f4d3c1328c10971d55`).

---

## 3. Installation & Execution Instructions

### Prerequisites
- Node.js `>= 20` (tested on `v26.14.0`) & `npm`
- Python `>= 3.12` virtual environment (`.venv`) with backend dependencies & local `data/` databases (never tracked in Git).

### Run Backend + Frontend
```bash
# Terminal 1 — Start APEX FastAPI backend on port 8000 (read-only/dev DBs)
PYTHONPATH=backend .venv/bin/uvicorn apex.api.main:app --host 127.0.0.1 --port 8000

# Terminal 2 — Install frontend deps cleanly, run tests, build & serve UI on port 5173
cd frontend
npm ci
node --test src/api.test.js src/replayController.test.js src/scenario.test.js src/flagship.test.js
npm run build
npm run dev -- --host 127.0.0.1 --port 5173
```
*(Frontend Vite dev & preview servers proxy `/api/*` automatically to `http://127.0.0.1:8000` via `frontend/vite.config.js`.)*

---

## 4. Backend Integration Requirements

- All adapters target Codex's `/api/v1/*` router schema (`0ae9d51`):
  - `GET /api/v1/circuits`, `GET /api/v1/circuits/{circuit_id}`, `GET /api/v1/circuits/{circuit_id}/corners/{corner_number}`
  - `GET /api/v1/races`, `GET /api/v1/races/{season}/{round_number}`, `GET /api/v1/races/{season}/{round_number}/laps`
  - `GET /api/v1/races/{season}/{round_number}/replay?start_s=...&end_s=...&step_s=1.0`
  - `GET /api/v1/races/{season}/{round_number}/telemetry/compare?drivers=...&lap_number=...`
  - `GET /api/v1/overtakes/{overtake_id}/autopsy`
- Any deployment separating UI and API across hosts must update `vite.config.js` proxy or configure FastAPI CORS origins; `api.js` enforces local `/api/` paths by default.

---

## 5. Known Defects, Data Limitations & Scientific Validation Status

### Known Frontend / Data Limitations
- **Missing Surveyed Geometry Attributes:** `circuits_registry` currently stores flat 2D `(x, y)` coordinates (`z = 0` / absent) and empty `pit_lane_json` / `drs_zones_json` (`[]`). Several `mv1` surveys have `speed = 0.0` (while `2022.v1` and corner `entry_speed_p50`/`min_speed_p50`/`exit_speed_p50` carry speed observations). Environmental scenery (kerbs, barriers, grandstands) is illustrative only and explicitly labeled in the UI.
- **Unverified Layout Corner Positions:** Backend flags `/api/v1/circuits` entries with `corner_assignments_verified: false`; UI discloses geometry provenance alongside `geometry_validation_status`.
- **Browser Test Environment:** Live Chromium verification (`57–62 FPS`, `0 px` horizontal overflow at `1280×800`, `1440×900`, `1920×1080`) ran against the unified backend+dist bundle in headless Chromium. Post-Cycle-3 2-line refinements (`jumpLap +1.2s` offset inside `RaceReplayWorkspace.jsx` and `genuine_overtakes > encounters` ratio formatting in `CircuitAtlasWorkspace.jsx`) were verified via `vite build` + all `16` Node unit tests rather than a 4th browser capture. Automated `frontend/browser-test.cjs` requires installing `playwright` externally.
- **Sealed Holdout Compliance:** All research on `research/motorsport-science` remains physically isolated from `2025-23..2026-23` holdout races via `research_programmes/.isolated_dev/`.

### Scientific Validation Status (`research/motorsport-science` @ `2a71a1c`)
- **Validated Findings:** Pre-encounter overtaking drivers (`CR1` logit across `10,342` dev encounters, `90` races), `+0.357 s/lap` dirty-air following penalty with P1 leader `interval_s=0.0` separation (`61,658` laps), strictly all-green undercut window cliff (`203` battles), zero repeatable YoY defensive persistence after control (`r = -0.0939, p = 0.495`), and `83.87%` upstream overtake origin share under race-versioned corner counts.
- **Model Governance:** Per reconciled `registry/backend_release_candidate.json`, **zero** predictive models (`overtake_3laps` = `RESEARCH_ONLY`, `independent_approval = "NOT_GRANTED"`) hold operational production approval. Flagship overlays surface heuristic/research status honestly.
- **Postponed Scope:** Full expanded tyre curves, hierarchical driver-performance research expansion, and three full manuscripts await future allocation.

---

## 6. Guide for Reusing Core Engineering With a New UI / Visual Layer

Future frontend developers can replace **100% of the visual CSS, layout chrome, or React panels** while keeping every tested engineering invariant intact:

1. **HTTP Contracts & Abort Handling (`frontend/src/api.js`)** — Stateless functional fetchers (`fetchCircuits`, `fetchCircuitDetail`, `fetchReplayChunk`, `fetchTelemetryCompare`, `fetchOvertakeAutopsy`, `fetchRaceLaps`) return validated plain JSON objects or throw typed `ApiError`. Reuse directly with Redux, Zustand, TanStack Query, or plain React hooks without touching component code.
2. **Replay Chunk Buffer & Causal Interpolation (`frontend/src/replayController.js`)** — Pure ES module (`SecondsReplayCache`, `interpolateReplayFrame`, `extractRaceTimelineMarkers`, `replayChunkBounds`) with **zero React or DOM dependencies**. Simply feed `frames` from `SecondsReplayCache.fetchAround(tS, minS, maxS)` into `interpolateReplayFrame(frames, tS)` to drive any canvas (2D Canvas, Three.js, React Three Fiber, or Deck.gl) with automatic gap protection (`unavailable: true`).
3. **Scientific Contracts & Uncertainty Math (`frontend/src/contracts/researchOverlays.js`)** — Framework-agnostic pure functions (`wilson95`, `classifyCornerSupport`, `evaluateLayerState`, `SCIENTIFIC_LAYERS`, `teamColor`, `compoundBadge`) aligned to Gemini's `APEX-SPEC-*` schema definitions.
4. **3D Projection & Procedural Geometry (`frontend/src/engine/circuitGeometry.js`, `proceduralAssets.js`, `ApexThreeViewport.jsx`)** — `buildTrackSpace()` maps `(x, y)` track points and live car coordinates consistently. Swap materials/lights/camera presets inside `ApexThreeViewport.jsx` OR keep `ApexThreeViewport` as a headless WebGL canvas child (`<ApexThreeViewport points={...} cars={...} cameraMode={...} />`) wrapped inside an arbitrary Tailwind / CSS Grid / Radix / shadcn workspace shell simply by removing `main.jsx`, `flagship.css`, and `premium.css`.
