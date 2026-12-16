# APEX premium frontend handoff

Status: implemented frontend checkpoint; historical end-to-end acceptance pending. Base: `frontend/flagship-experiences` at `ad22cbeff2c63872f50e9373c4d94e6fdc513f9a`. Working branch: `frontend/premium-product-experience`.

The user's latest direction makes an engineering analysis workstation the main experience. Cinematic explorations from this chat are superseded. The frontend uses working charts, Three.js geometry and controls. Static concept art is never used as the interactive environment.

## Implemented

- New seven-experience shell and session workbook, direct navigation, URL workspace identity, explicit historical/demo mode, lazy workspace loading, error boundary and secondary archive menu.
- Preserved existing replay cache, observation gap protection, coordinate transforms, camera systems and API adapters.
- Circuit Atlas and Replay: refined controls, typography and selected states; overhead default for Replay; subdued camera markers, material readability and frame-rate-independent animation. Reduced-motion and disposal fixes.
- Performance: real race roster and telemetry comparison adapters, independent driver selectors, lap selection, linked distance cursor, speed/throttle/boolean brake/delta traces, gap breaks and unavailable values. Synthetic traces require explicit mode.
- Racecraft: current event register and autopsy APIs, event selection and structured stages; candidate versus backend classification disclosed.
- Strategy: historical POST `/api/v1/strategy/simulate` uses exact backend field names and constraints; explicit inputs and simulation distribution; requests canceled when inputs/session change. Local demonstration calculation remains isolated.
- Research: current findings, evidence graph and model registry APIs. Search and provenance remain visible; no generated research claims. Demo scatter/filter workbench remains isolated.
- Data coverage, model readiness and observatory status use current read-only v1 routes. Removed obsolete ingestion action and 24-item duplicated navigation.
- Removed external font stylesheet; platform font stack and no redistributed font binaries.

## Run

```
cd frontend
npm ci
npm run dev -- --host 127.0.0.1 --port 5174
```

Vite proxies `/api` to `127.0.0.1:8000`. Launch the existing authorized backend with its approved data and registry separately. No backend, historical data, model registry, training or holdout artifacts were changed. No datasets were copied or queried to manufacture acceptance evidence.

## Verification

`npm run build` passes. Existing 16 API/replay/scenario/flagship tests pass. Browser checks covered navigation, explicit demo mode, play/pause, camera switching, telemetry cursor, research driver filter, scenario calculation and event inspection. Genuine captures are in `evidence/`; `viewport_matrix.json` covers all seven experiences at 1280×800, 1440×900 and 1920×1080 with zero horizontal overflow in these checks. `graphics_matrix.json` captures rendered 3D scenes after canvas readiness, roughly 60 FPS on four-car demo scenes. This is a short observation, not a sustained MacBook Air benchmark or a 20-car historical test.

## Five review passes and corrections

1. Creative: user rejected AI cinematic look; engineering-first editable references and working UI replaced it.
2. UX: duplicate navigation and obsolete ingestion controls removed; seven meaningful routes and secondary archive menu introduced.
3. Rendering: double-darkened textures, frame-rate dependence, pulse axis, disposed geometry and hidden picking fixed. Oversized markers hidden in chase/follow/trackside, selection halo subdued.
4. Integration: legacy endpoints found nonexistent; current roster, comparison, event, findings, registry and simulation routes connected. Demo remains opt-in; stale requests abort.
5. Browser/hostile review: global `aside` rule pinned telemetry inspector over navigation. Inspector changed to a local div and scoped styles added; browser recheck confirms correction. Vite cached stale transforms, requiring restart. No visual score awarded.

## Known limitations / remaining acceptance

The backend was offline on port 8000. Historical replay, real simulation responses and actual research artifacts were not end-to-end verified. API wiring is based on checked-in authoritative route schemas. Demo success is not historical acceptance. Historical Strategy currently supports one planned stop; full multi-scenario comparison remains future work. Research graph uses inspectable raw artifact rather than a completed node explorer. Coverage and monitoring expose exact JSON pending richer operational tables. Corner context remains illustrative; no surveyed elevation or real pit-lane geometry invented. Low-detail vehicle assets are not cinematic close-up quality. Atlas orbit framing needs further aspect-ratio/circuit-specific refinement. No production score or final 8.5/10 acceptance is claimed.

No live ingestion, retraining, predictive backtesting or quarantined evaluation access was performed. No main merge is authorized by this checkpoint.
