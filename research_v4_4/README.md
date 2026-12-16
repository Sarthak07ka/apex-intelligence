# APEX Intelligence — Empirical Scientific Validation of V4.4 (`PKG-01..PKG-07`)

**Branch**: `research/empirical-validation-v4-4`  
**Base Checkpoint**: `research/motorsport-science` (`2a71a1c5d1fe1fe9ea81b6e1c82fff2bd4f65e33`)  
**Foundation Archive**: `APEX_MATHEMATICAL_FOUNDATION_V4_4.zip` (31/31 SHA-256 verified)  
**Authoritative Data Firewall**: `ReadOnlyDevSandbox` (physically stripped 90 development races `2022-01..2025-22`; 25-race Codex holdout `2025-23..2026-23` untouched).

---

## Directory Layout

- `research_v4_4/apex_math/` — Ported V4.4 mathematical foundation modules (`pkg01`..`pkg07`, `risk_and_uncertainty`), with NumPy 2.x `np.trapezoid` fix in `pkg02_corner_physics.py`.
- `research_v4_4/contracts_v4_4/` — V4.4 JSON contracts (`shared_envelope.json` + `pkg01..pkg07`).
- `research_v4_4/empirical_data.py` — Shared dev-sandbox loader, FIA status mapper, clean stint extractor, `DB_RACES_TOTAL_LAPS` distance verifier (zero 58-lap fallback), and contract validator.
- `research_v4_4/eval_pkg02_corner_physics.py` — Corner decomposition, boundary gap audit, stationary lap-1 filter, and longitudinal `P/m`, `CdA/m`, `c_rr*g` evaluation.
- `research_v4_4/eval_pkg03_tyre_deg.py` — Unreconciled vs stint-centered Huber-IRLS degradation validation and cross-compound correlation audit.
- `research_v4_4/eval_pkg04_laptime_ssm.py` — `StudentTSwitchingPaceFilter` state-poisoning diagnosis, `EmpiricalRegimeResetSSM` fix, and conditional/unconditional interval benchmarks.
- `research_v4_4/eval_pkg01_overtaking.py` — 6-cause competing-risks survival benchmark, `AbstentionGate` audit, and `closing_rate_sps` leakage isolation.
- `research_v4_4/eval_pkg06_driver_car.py` — Bipartite driver-constructor identifiability and 2025 out-of-sample generalization on qualifying and race pace.
- `research_v4_4/eval_pkg05_strategy.py` — Mean-CVaR CRN strategy evaluation with causal 2022–2024 priors, FIA checks, and cross-compound shock correlation sensitivity.
- `research_v4_4/eval_pkg07_race_sim.py` — Coupled multi-car race simulation vs historical grid base rates and `RaceClassificationRules` enforcement.
- `research_v4_4/run_all_empirical_validation.py` — Master deterministic runner (`PKG-02 -> PKG-03 -> PKG-04 -> PKG-01 -> PKG-06 -> PKG-05 -> PKG-07`), outputting `results/v4_4_empirical_validation_results.json` and `figures/*.png`.
- `research_v4_4/tests_foundation/` & `research_v4_4/tests_empirical/` — Automated foundation & empirical invariant test suites.
- `research_v4_4/docs/` — Scientific Readiness Synthesis, Defects Register, and Codex Backend Integration Guide.

---

## Reproducibility

```bash
# 1. Run all foundation (21) and empirical regression tests
PYTHONPATH=research_v4_4:. ./.venv/bin/pytest -v research_v4_4/tests_foundation/ research_v4_4/tests_empirical/

# 2. Execute full chronological 7-package validation & regenerate results/figures
./.venv/bin/python -u research_v4_4/run_all_empirical_validation.py
```
