# APEX V4.4 — Codex Backend Integration Guide & Research Output Contracts

**Governance Tier**: `RESEARCH_ONLY` (Maximum permissible promotion without independent Codex audit on quarantined 25-race holdout `2025-23..2026-23`).  
**Authoritative Research Branch**: `research/empirical-validation-v4-4`  
**Contract Directory**: `research_v4_4/contracts_v4_4/` (`shared_envelope.json` + `pkg01..pkg07.json`)

---

## 1. Non-Negotiable Integration Rules for Codex

1. **Zero 58-Lap Universal Fallback**: Every scheduled-lap consumer (`PKG-01`, `PKG-05`, `PKG-07`) MUST resolve `scheduled_total_laps` directly from per-event pre-race metadata (`DB_RACES_TOTAL_LAPS` / FIA Official Entry List), never from a hardcoded `58` fallback or unverified circuit-season lookup.
2. **Envelope & Readiness Enforcement**: Every API response integrating a V4.4 module MUST include `shared_envelope.json` keys (`contract_id`, `model_version`, `readiness_status`, `abstained`, `abstention_reasons`), capping `readiness_status` at `"RESEARCH_ONLY"` until Codex independently verifies performance on the sealed holdout.
3. **Fail-Closed Abstention**: Consumers MUST inspect `abstained: true` and surface `abstention_reasons` visibly in the APEX UI rather than coercing `null` metrics to zeros or defaults.
4. **Physical Boundary Integrity**: Do not import `research_v4_4/apex_math/` blindly without the empirical wrappers/fixes documented below (most critically: PKG-01 causal pre-encounter features, PKG-02 boundary gap tolerance, PKG-03 stint centering, PKG-04 regime-reset wrapper, and PKG-05/07 cross-compound shock correlation warning).

---

## 2. Package-to-Workspace Contract Mapping

| Package | Contract File | Contract ID | Target APEX Workspace | Units & Domain | Mandatory Minimum Evidence / Sample Floor | Empirical Abstention & Failure Triggers |
|---|---|---|---|---|---|---|
| **PKG-01** | `pkg01_overtaking.json` | `APEX-PROPOSED-OVT-CR-01` | **Racecraft Intelligence** & **Race Replay Studio** | Probability `CIF in [0,1]` across 6 competing causes; horizon laps (`int >= 1`); `cif_pass_ci90` (`[lo, hi]`) | Valid entry gap `<= 3.5 s`, rolling-3 prior pace, non-SC/Red status, trained regulation era (`2022_2025_DRS`) | `MISSING_CRITICAL_FEATURE`, `RED_FLAG_OR_SC_ACTIVE`, `PIT_IN_OR_OUT`, `OOD_REGULATION_ERA`, `EXCEEDED_MAX_INTERVAL`. **CRITICAL**: Never feed `competitive_encounters.closing_rate_sps` prospectively (contains `r=0.7529` encounter-outcome leakage); use causal `interval_{t-1} - entry_gap_s`. |
| **PKG-02** | `pkg02_corner_physics.json` | `APEX-PROPOSED-CORNER-03` | **Circuit Atlas** & **Performance Laboratory** | Time delta (`s`), delta SE (`s`), exit delta-v (`m/s`), straight carryover (`s`); optional `P/m` (`W/kg`), `CdA/m` (`m^2/kg`), `c_rr*g` (`m/s^2`) | Speed `>= 5.0 m/s` (removes grid/pit stationarity), >= 20 valid samples, spatial span >= 85% of `length_m`, `max_boundary_gap_m = 65.0` | `UNSUPPORTED_BOUNDARY_EXTRAPOLATION` (if gap > tol), `EXCESSIVE_TELEMETRY_GAP`, `PHYSICALLY_INVALID_PARAMETER_ESTIMATE` (abstain longitudinal OLS cleanly when `P/m <= 0`, `CdA/m <= 0`, or `c_rr*g < 0`). |
| **PKG-03** | `pkg03_tyre_deg.json` | `APEX-PROPOSED-TYRE-02` | **Strategy Laboratory** & **Data & Methodology** | Wear slope (`s/lap`), 90% CI (`s/lap`), structural fuel/track bounds (`[min, max] s/lap`) | Clean green dry stints >= 6 laps, excluding lap <= 2, pit-in/out laps, >1.07x running median slow laps; requires `stint` centering | `UNSUPPORTED_COMPOUND` (`INTERMEDIATE`/`WET`), `UNSEEN_CONSTRUCTOR` (triggers `extrapolation_warning = true` & falls back to `COMPOUND_FIXED_EFFECT`). Always center baseline pace per stint before Huber-IRLS fitting to avoid track-length confounding. |
| **PKG-04** | `pkg04_laptime_ssm.json` | `APEX-PROPOSED-LAPTIME-06` | **Performance Laboratory** & **Race Replay Studio** | Predicted next-lap `median_s` (`s`), `pi80_s` (`[lo, hi]` `s`), `traffic_penalty_s` (`s`), `latent_clean_s` (`s`) | >= 1 valid prior GREEN clean lap; exact cohort (`CONDITIONAL_GREEN` vs `UNCONDITIONAL` pit mixture) | `MISSING_FOLLOWER_INTERVAL` (P2+ with missing/zero gap), `NO_GREEN_BASELINE`. **CRITICAL**: Wrap `StudentTSwitchingPaceFilter` with `EmpiricalRegimeResetSSM` (stint-change reset + 2-lap consecutive shift reset) to eliminate Student-t `kappa -> 0.001` state poisoning. |
| **PKG-05** | `pkg05_strategy.json` | `APEX-PROPOSED-STRAT-07` | **Strategy Laboratory** | Total race time (`s`), `var90_s` (`s`), `cvar90_s` (`s`), `objective_s` (`s`), `fia_valid` (`bool`) | Race-specific `sched_laps >= 1`, integer `pit_stops` in `[1, sched_laps - 1]`, explicit `RegulatoryAssumptions` | `FIA_REGULATORY_VIOLATION` (`fia_valid: false` on dry races without >= 2 distinct dry compounds), `INVALID_PIT_LAP`. Outputs represent *counterfactual Monte Carlo rankings under assumed parameters*, not causal treatment effects; note independent-compound MC understates CVaR90 under real cross-compound correlation (`r ~ 0.44..0.59`). |
| **PKG-06** | `pkg06_driver_car.json` | `APEX-PROPOSED-DRIVER-04` | **Research Intelligence** & **Data & Methodology** | Driver offset (`effect_pct`, `%` vs field median), race-clustered `se_pct`, bipartite `component_id`, `status` | Within-team-season bipartite graph (`constructor@season`); >= 2 seasons/driver switches to join global component | `SINGLETON_UNIDENTIFIABLE`, `IDENTIFIABLE_ONLY_VS_TEAMMATE` (disconnected components like `VER`/`HAM` in 2022–2024 raise `ValueError` on cross-component `.contrast()`). **DO NOT USE FOR OUT-OF-SEASON PREDICTION**: `constructor@season` puts 100% of unseen next-season teams out of sample. |
| **PKG-07** | `pkg07_race_sim.json` | `APEX-PROPOSED-SIM-09` | **Strategy Laboratory** & **Execution Observatory** | Event probabilities `win_prob`, `podium_prob`, `top10_prob`, `dnf_prob`, `no_result_race_prob` in `[0,1]`; `exp_points` | Unique `grid_pos >= 1`, finite positive paces `>= 1.0 s`, unique `driver_id`, explicit `RaceClassificationRules` (`0.90` min lap fraction) | Rejects malformed grids / negative paces / illegal pit plans (`ValueError`). Surface as `RESEARCH_ONLY` scenario simulator seeded strictly with causal pre-race pace + historical DNF hazard. |

---

## 3. Provenance & Freshness Checklist for Backend Plumbing

When Codex builds `/api/v4_4/...` research preview endpoints:
- Attach `dataset_partition: "DEV_ONLY_2022_2025_R22"` during shadow verification and compute SHA-256 dataset digests once retrained on an expanded sanctioned training window.
- Never allow a `2026_ACTIVE_AERO` session to query `PKG-01`, `PKG-03`, or `PKG-06` models trained on `2022_2025_DRS` without `OOD_REGULATION_ERA` abstention (`abstained: true`).
- Distinguish `CONDITIONAL_GREEN` lap predictions (valid only conditional on continuing green-flag racing without pit stop) from `UNCONDITIONAL` pit-mixture intervals (`pi80` widens dynamically near pit windows).
