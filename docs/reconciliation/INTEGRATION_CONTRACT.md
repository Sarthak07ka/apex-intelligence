# Reconciled backend integration contract

Authoritative structural contract: `openapi.json` generated from `apex.api.main:app` on the reconciliation branch (50 paths). Existing `/api/v1` routes are retained; the integrated checkpoint adds `GET /api/v1/research/v4-1-v5-validation`. Frontend clients should use the OpenAPI definitions and treat report payloads as research evidence, not release approval.

`GET /api/v1/predictive/models` keeps the original `stage` and adds `release_readiness` from `registry/model_readiness.json`. `effective_stage` is capped by release readiness, or set to `UNVERIFIED_PROVENANCE` when the fitted artifact is missing or its hash/provenance fails. Missing or malformed readiness registry fails closed to `INSUFFICIENT_EVIDENCE`. Baselines retain `BASELINE` effective stage. No model is independently approved as operational.

`GET /api/v1/circuits` and `GET /api/v1/circuits/{circuit_id}` retain their existing fields and add `geometry_validation_status` and `corner_assignments_verified`. A `telemetry_sampled_racing_line` is `UNVERIFIED_TELEMETRY_HEURISTIC`; all other source records are `SOURCE_REVIEW_REQUIRED` until separately verified. `corner_count` is a count of stored inferred entries, not an authoritative FIA turn count. The current Sepang sampled line has 9 inferred turns versus 15 official turns, so clients must not display it as a verified corner map.

Release status: HOLD. The tracked model stages and historic readiness-gate report are not independent approval. The reconciled `registry/audit_readiness_gates.json` and `registry/model_readiness.json` supersede prior positive release claims.
