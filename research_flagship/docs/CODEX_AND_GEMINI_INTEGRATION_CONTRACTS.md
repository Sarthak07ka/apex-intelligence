# APEX Flagship Programmes (P1–P4) — Codex & Gemini Integration Contracts

**Research Branch**: `research/flagship-scientific-programmes`  
**Maximum Readiness Status**: `RESEARCH_ONLY`  
**Protected Partition**: `2025-23..2026-23` (25-race Codex audit holdout strictly untouched).

---

## 1. Non-Negotiable Coordination Guarantees

1. **Codex Backend Integration**:
   - Research modules in `research_flagship/` operate independently from `backend/apex/` without altering production runtime state.
   - Any backend consumer wiring Programme 1–4 endpoints MUST enforce `sealed_holdout_excluded: true` until independent post-audit approval, cap `readiness_status` at `"RESEARCH_ONLY"`, use per-event `races.total_laps` (`DB_RACES_TOTAL_LAPS`), and expose `abstention_status` / `infeasibility_reason` transparently.
   - Never pass `competitive_encounters.closing_rate_sps` or `min_gap_s` into prospective prediction inputs (`r = 0.7529` encounter-outcome leakage). Compute causal closing rate strictly from lag-1 pre-encounter intervals (`interval_{t-1} - entry_gap_s`).
2. **Gemini Independent Evaluation Protocol**:
   - Frozen research checkpoints on `research/flagship-scientific-programmes` lock feature sets, hyperparameters (`HistGradientBoostingClassifier` + chronological 2024 Isotonic calibrator), `Kleinman` priors, and `GGV` solver parameters prior to unsealing `2025-23..2026-23`.
   - Any `2026_ACTIVE_AERO` evaluation MUST trigger `OOD_REGULATION_ERA` abstention cleanly unless explicitly flagged under regulation-shift transfer monitoring.

---

## 2. Output Schema Specifications & Workspace Mapping

| Programme | Contract / Artifact ID | Primary Target Workspace | Units & Mathematical Outputs | Explicit Abstention / Infeasibility States |
|---|---|---|---|---|
| **P1: Counterfactual Corner** | `APEX-FLAGSHIP-P1-COUNTERFACTUAL-CORNER` | **Race Replay Studio** & **Performance Laboratory** | `dt_entry_s`, `dt_exit_corner_s`, `dt_downstream_straight_s`, `dt_total_s` (`s`), `dt_total_ci80_s` (`[p10, p90]`), `exit_speed_delta_kmh` (`km/h`), `feasibility_probability`, `identified_envelope` (`P_eff/m`, `k_drag`, `mu0_lat_g`, `brake_0_g`, `traction_max_g`) | `ABSTAIN_MISSING_CIRCUIT_GEOMETRY`, `ABSTAIN_ENVELOPE_UNIDENTIFIABLE`, `EXCEEDS_LATERAL_APEX_GRIP`, `BRAKING_SATURATION_APEX_OVERSHOOT` |
| **P2: Historical Corner Registry** | `APEX-FLAGSHIP-P2-CORNER-REGISTRY` (`corner_intelligence_registry.json`) | **Circuit Atlas** & **Racecraft Intelligence** | Season-matched `layout_version`, non-overlapping Voronoi `geometry_and_window`, `overtakes_per_1k_passages_eb`, `eb_conversion_rate`, `eb_conversion_95ci`, `defensive_survival_rate_eb`, `incidents_per_1k_passages_eb`, `likely_acceleration_kink_or_legacy_overlap` | `OBSERVABLE_TRUE_ZERO` (`passages >= 500`, `0` overtakes), `PROVISIONAL_LOW_EXPOSURE` (`< 500`), `UNOBSERVABLE_NO_COVERAGE` (e.g. geometry-absent venues like Shanghai; never fabricated as zero) |
| **P3: Overtake Origin Attribution** | `APEX-FLAGSHIP-P3-OVERTAKE-ORIGIN` | **Race Replay Studio** & **Racecraft Intelligence** | 1.6 km unwrapped sequence `u_origin_m`, `delta_bic`, `closing_slope_jump_s_per_km`, `detected_origin_corner`, `upstream_corner_lag`, `mechanism`, `gap_closed_upstream_s`, `gap_closed_braking_s`, negative-control false-attribution baselines | `NO_CLEAR_INFLECTION_OR_STALLED`, `ABSTAINED_INSUFFICIENT_DATA`; explicitly flags outputs as **`RETROSPECTIVE_EXPLANATORY`** (temporal precedence, non-causal) |
| **P4: Future Predictive Intelligence** | `APEX-FLAGSHIP-P4-PREDICTIVE-INTELLIGENCE` | **Execution Observatory**, **Strategy Laboratory** & **Race Replay Studio** | Nested monotonic pass CDFs (`within_1_lap`, `within_2_laps`, `within_3_laps`, `within_5_laps`), `opponent_pit_3lap` probabilities, `tyre_cliff_gt_0_75s` probabilities, `HISTORICAL_REPLAY_ONLY` logs | `MISSING_CRITICAL_FEATURE`, `RED_FLAG_OR_SC_ACTIVE`, `OOD_REGULATION_ERA`, `PENDING_AUTHORIZED_2027_LIVE_PROVIDER` |
