# Codex Integration Guide — `frontend/flagship-experiences`

## 1. Branch & Ownership Boundaries
- **Branch:** `frontend/flagship-experiences` (branched from `799ece23c37cd3a2ab349baa07b8a17af8e73f4f`).
- **Untouched Directories:** `backend/**`, `data/**`, `registry/**`. Production backend routes on `0ae9d51` remain authoritative.
- **Standalone Verification:**
  - Build: `cd frontend && npm ci && npm run build`
  - Unit & Contract Tests: `cd frontend && node --test src/api.test.js src/replayController.test.js src/scenario.test.js src/flagship.test.js` (`16 passed, 0 failed`).

## 2. Exported Flagship Entrypoints & Contracts
1. **[`CircuitAtlasWorkspace.jsx`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/workspaces/CircuitAtlasWorkspace.jsx)**
   - Props: `{ demo?: boolean, onToggleDemo?: (nextDemo: boolean) => void }`
   - Consumes: `/api/v1/circuits`, `/api/v1/circuits/{circuit_id}`, `/api/v1/circuits/{circuit_id}/corners/{corner_number}`.
2. **[`RaceReplayWorkspace.jsx`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/workspaces/RaceReplayWorkspace.jsx)**
   - Props: `{ demo?: boolean, onToggleDemo?: (nextDemo: boolean) => void }`
   - Consumes: `/api/v1/races`, `/api/v1/races/{season}/{round_number}`, `/api/v1/races/{season}/{round_number}/laps`, `/api/v1/races/{season}/{round_number}/replay?start_s=...&end_s=...&step_s=1.0`, `/api/v1/races/{season}/{round_number}/telemetry/compare?drivers=...&lap_number=...`, `/api/v1/overtakes/{overtake_id}/autopsy`.
3. **Shared 3D Engine & Research Contracts**
   - [`ApexThreeViewport.jsx`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/engine/ApexThreeViewport.jsx)
   - [`circuitGeometry.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/engine/circuitGeometry.js)
   - [`proceduralAssets.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/engine/proceduralAssets.js)
   - [`researchOverlays.js`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/frontend/src/contracts/researchOverlays.js) — encodes Gemini `APEX-SPEC-OVT-MAP-01`, `APEX-SPEC-CORNER-03`, `APEX-SPEC-TYRE-05`, `APEX-SPEC-TRAFFIC-06`, and abstention thresholds.

## 3. Future Extension Slots for Instant & Gemini
- **Elevation (`z`) & Track Boundaries:** `buildTrackSpace` in `circuitGeometry.js` preserves aspect ratio on `(x, y)` today; once Instant populates surveyed `z`, `pit_lane_json`, and `drs_zones_json` inside `circuits_registry`, pass `z` cleanly through `mapXY(x, y, z * scale)` without breaking car heading rotation.
- **Gemini Static/API Research Payloads:** Wire Gemini's corner-level tyre sensitivity and traffic loss outputs into `evaluateLayerState()` in `researchOverlays.js` when Codex publishes the backend endpoint.
