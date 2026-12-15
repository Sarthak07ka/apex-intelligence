# APEX Research Output Specifications (Phase 1 Handoff)

Machine-readable schemas live in [apex_research_output_specs_v1.json](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/research_specs/apex_research_output_specs_v1.json).

## Ownership Boundaries
- **Research (`research/motorsport-science`)**: Owns scientific methodology, sample-size floors, abstention triggers, uncertainty metadata, and research schema definitions.
- **Codex (`backend/`)**: Retains exclusive ownership of production API endpoints, database migrations, and runtime integration consuming these schemas.
- **ChatGPT Work (`frontend/`)**: Consumes finalized payloads via Codex's backend API and must render provisional/abstention badges, CI bands, and governance caveats whenever `independent_approval != "GRANTED"` or `sample_size_n` falls below the minimum gate.

## Covered Specifications
1. **`APEX-SPEC-OVT-MAP-01`**: Race-versioned overtake opportunity maps (origin vs completion nodes + lag edges, null coordinates preserved when track geometry is unavailable).
2. **`APEX-SPEC-RACECRAFT-02`**: Attack and disadvantaged-defence Empirical Bayes statistics, pit-interruption exposure counts, and non-persistence guardrails.
3. **`APEX-SPEC-CORNER-03`**: Exposure-normalized corner conversion rates per 1,000 car passages with Wilson 95% intervals.
4. **`APEX-SPEC-DRIVER-04`**: Contextual matched teammate pace comparisons (paired clusters, Wilcoxon/Benjamini-Yekutieli FDR, no cross-team global rankings).
5. **`APEX-SPEC-TYRE-05`**: Traffic- and fuel-corrected within-stint tyre degradation curves (`SOFT`, `MEDIUM`, `HARD`).
6. **`APEX-SPEC-TRAFFIC-06`**: Dirty-air pace penalties explicitly separating `position == 1` leaders (`interval_s == 0.0`) and excluding missing-interval laps.
7. **`APEX-SPEC-STRAT-07`**: Matched green-flag undercut vs overcut outcomes requiring green-flag status on **every intervening lap** plus pre-gap threshold sensitivity.
8. **`APEX-SPEC-GOV-08`**: Predictive model governance metadata prohibiting `OPERATIONAL` display when `registry/backend_release_candidate.json` shows `independent_approval = "NOT_GRANTED"`.
