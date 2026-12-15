# Phase 1 Scientific Research Remediation & Audit Ledger

**Branch:** `research/motorsport-science`  
**Resumed From Commit:** `bdac65da7b9ebd4ddfa119489ce86a3a97d63a24`  
**Production Baseline Untouched:** `a48432104892a91ea26df20aaef97aaa9f5ddd9e` (`backend/development`)

## 1. Independent Verification & Resolution of All 9 Audit Findings

| # | Audit Finding | Independent Verification Outcome | Implemented Phase 1 Fix |
|---|---|---|---|
| 1 | `query_duck_dev` ran SQL before `_assert_df_clean`, letting `COUNT/AVG` queries touch holdout rows | **CONFIRMED** (`data_sandbox.py` pre-Phase 1) | `ReadOnlyDevSandbox` now materializes physically stripped `research_programmes/.isolated_dev/dev_analytical.duckdb` (`90` races, `98,724` race laps, `0` holdout rows) and validates SQL pre-execution (`SELECT COUNT(*) FROM races == 90`). |
| 2 | `query_sqlite_ro` lacked equivalent season/holdout filtering | **CONFIRMED** (`data_sandbox.py` pre-Phase 1) | Materializes `dev_ops.db` with `DELETE` stripping all `2025-23..2026-23` rows across `data_coverage`, `acquisition_manifest`, `adjudicated_overtakes`, `prospective_forecasts`, and `circuits_registry` (`season_from >= 2026`), plus pre/post SQL checks. |
| 3 | Programme 6 re-evaluated the already-exposed `2025-12..2025-22` test split | **CONFIRMED** (`run_all_programmes.py` pre-Phase 1) | Original `bdac65d` results archived verbatim to `research_results_bdac65d_original.json`; `run_all_programmes.py` preserves `P6_regulation_transfer` verbatim (`evaluation_policy: ARCHIVED_NO_REPEAT_EXPOSURE_FROM_bdac65d`) and never re-queries `2025-12..2025-22`. |
| 4 | Overtake origin lag used single layout corner count per `circuit_id` instead of `(circuit_id, season)` | **CONFIRMED** (`p2_overtaking_science.py` L206; multi-version layouts in `circuits_registry` for `albert_park`, `marina_bay`, `yas_marina`, etc.) | Added `dev_circuits_versioned()` and `corners_count_for(cid, season)` in `data_sandbox.py`; `p2_overtaking_science.py` now resolves per-race corner counts and logs resolution provenance. |
| 5 | Undercut battles did not check green-flag status on every intervening lap (`ln+2..def_pit_lap+1`) | **CONFIRMED** (`p4_strategy_intelligence.py` L166-187) | Added `all_intervening_laps_green(...)` requiring `track_status == '1'` on every lap `[ln+1..def_pit_lap+2]` for both drivers (`18` candidate battles rejected, leaving `n = 203`). |
| 6 | Missing `interval_s` laps + P1 `interval_s == 0.0` contaminated clean-air reference | **CONFIRMED** (`laps` query proved `5,381` P1 laps had `interval_s == 0.0` and `position > 1` had `1.22%` NULLs) | Excluded `813` missing `interval_s`/`position` rows, mapped `3,497` clean P1 leader laps out of `< 1.5s` dirty air, and added `followers_only` sensitivity (`n = 58,078`). |
| 7 | Later-race information inside explanatory variables (`car_pace_advantage_s`, full-race `drv_med`) | **CONFIRMED** (`p2` full-race constructor median & `p4` full-race outlier median) | Primary `p2` model now uses strictly pre-encounter Qualifying/prior-round car pace (`beta = +0.2583`, revealing `~4x` inflation in legacy `+1.0112`); `p4` outlier check uses causal expanding prior medians. |
| 8 | Report drift (`86.27%` / `372` lag-0 in Prose vs `83.87%` / `437` lag-0 in JSON) | **CONFIRMED** | Reconciled both `PROGRAMME_2_OVERTAKING_SCIENCE.md` and `EXECUTIVE_RESEARCH_SYNTHESIS.md` to exact verified `83.87%` (`437` lag-0), preserving `research_results_bdac65d_original.json` alongside revised JSON. |
| 9 | Programme 5 labeled `ovt-hgb-v1` `OPERATIONAL` despite `backend_release_candidate.json` `independent_approval: "NOT_GRANTED"` | **CONFIRMED** | `p5_predictive_failure_analysis.py` & Markdown reports now cite `backend_release_candidate.json` (`RESEARCH_ONLY`, `independent_approval: "NOT_GRANTED"`, `ece_model = 0.03211 > ece_baseline = 0.02679`). |

## 2. Independent Subagent Review (`4d0824d9`) & Exposure Discipline

- Prior independent audit (`4d0824d9`) caught absorbed-FE DoF inflation (`p4`), BY-FDR across `47` teammate contrasts (`p3`), Kleinman shrinkage weights + `1,785` pit-interruption disclosure (`p2`), LOO Student-$t$ multiplicity (`p1`), and `ADV-06` protective groups (`p3`). All remain active in Phase 1.
- Exposure records live in `registry/holdout_evaluation_audit.sqlite`, `registry/codex_audit_holdout.json`, and `reports/research_results_bdac65d_original.json`; sealed holdout (`2025-23..2026-23`, `25` races) remains `0` accesses.

## 3. Unresolved Codex / External Dependencies & Postponed Scope

- **Codex Backend Dependencies:** (a) Upstream `circuits_registry` corner completeness (`71` genuine passes fell back to `unavailable_default_1`); (b) OpenF1 `1.92 Hz` coordinate sampling vs FastF1 `7.69 Hz` attenuation affecting corner/GGV fidelity; (c) runtime API integration of `research_specs/apex_research_output_specs_v1.json`.
- **Intentionally Postponed (35% Quota Reserve Rule):** Full tyre degradation expansion across circuits/weather, expanded driver hierarchical modeling, and the 3 publication-quality manuscripts await weekly quota reset.
