# APEX frontend handoff

Run `npm ci`, then `npm run dev -- --host 127.0.0.1`. Build with `npm run build`. API proxy expects existing backend on port 8000. This archive intentionally contains no backend, scientific implementation, databases or models.

## Codex integration
Copy frontend into an isolated frontend/development checkout after comparing existing files. Preserve backend and research branches. Review dependency manifests; run build and tests. Commit frontend-only changes; never force-push. Open a review PR, do not merge automatically.

## Data provider interface
`useWorkspaceData({demo,season,round,driver,start,end})` returns normalized geometry, corners, bounded telemetry, events, coverage, quality, pace, strategy and encounter artifacts. Historical requests use documented Phase 4 routes only, cancel obsolete requests and retain missing-data errors. No automatic fixture fallback. Demonstration mode is explicit. `api.js` is the HTTP boundary; add consolidated contract adapters here after verification.

## Demonstration acceptance
Replay transport, camera pan/zoom, geometry sample/layer inspector, selected event evidence chain and embedded shared-cursor telemetry comparison are functional. Comparison reference is explicitly a time-shifted copy, not independent driver performance. Tyre/research filtering and scatter/table work. Local strategy scenario uses explicit assumptions; no fitted prediction claimed.

## Known limitations / feature registry
- Genuine historical replay and independent driver comparison: NOT ACCEPTED; consolidated data required. Existing historical renderer needs end-to-end real-artifact validation.
- Circuit: sampled 2D trajectory inspection complete for demonstrations; official corner analysis and 3D terrain not implemented. No fabricated elevations.
- Overtake: demonstration investigation complete; defensive metrics and validated historical classification integration pending.
- Driver/constructor/tyres: demonstration research filters functional; historical providers pending.
- Strategy: deterministic demonstration scenario functional; production simulator integration requires live verification.
- Predictive: readiness gates only. Forecasting/backtesting/calibration unavailable without research artifacts. No validated operational prediction.
- Research: deterministic filtering/exclusions, not natural-language causal inference.
- Accessibility: keyboard-labelled native controls and reduced motion; no full WCAG conformance audit.
- Performance: build size recorded; no full production telemetry benchmark.

Screenshots and measured results are in review/. Some earlier screenshots predate final navigation cleanup. Existing browser test needs Playwright and a Chromium executable; these are tooling requirements, not shipped runtime dependencies. APEX_BROWSER can identify the browser.

This is a consolidated usable frontend development handoff, NOT proof of completion of every historical/scientific capability. No quality score is self-certified.
