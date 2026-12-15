# Phase 1 frontend acceptance

Six primary experiences now organize navigation. Legacy screens remain in source. Atlas and Replay use Three.js and a compact shared workspace with orbit/overhead/chase/follow, timestamp scrub/play/pause/reset, driver camera focus, source geometry selection and telemetry freshness. Source plane is flat; car meshes illustrative. Camera chase uses fixed world-axis offset, not calibrated heading. Registered-corner selection is informational; no physical apex inference.

Replay primitives support bounded windows, adjacent buffering, deduplication, stale cancellation and expiry without interpolation. The provider buffers within its available loaded time bounds; progressive whole-session streaming, location alignment and final pagination are not accepted. Historical cars are never placed using the synthetic trajectory-index method.

Actual browser: WebGL canvas rendered; four cameras clicked; replay play/pause; 1280x800 screenshot; no page errors or horizontal overflow. This is not exhaustive mobile, accessibility, race-switch or performance acceptance. See phase1-review.

Pending: authoritative historical service validation, synchronized multi-driver historical location, complete corner-inspector geometry highlighting, backend stream pagination/session bounds, heading-aware chase, independent performance analytics. No 9/10 rating claimed. Remaining workspaces preserve demonstration safeguards and existing partial workflows.

Integration: npm ci; npm run dev -- --host 127.0.0.1; npm run build. Three.js dependency added and locked. Copy frontend only. Backend/science untouched. Do not infer predictive validation from the frontend. Existing HANDOFF.md remains applicable; navigation descriptions there may reflect previous layout.
