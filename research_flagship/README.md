# APEX Flagship Scientific Research & Mathematical Development (`research_flagship/`)

**Branch**: `research/flagship-scientific-programmes`  
**Isolated Scope**: Strictly 90 development races (`2022-01..2025-22`) via `ReadOnlyDevSandbox` (all `90/90` races verified with `R.parquet` telemetry and `DB_RACES_TOTAL_LAPS` distances). All 25 Codex holdout races (`2025-23..2026-23`) are physically excluded.

## Modules

- `research_flagship/common.py` — Data firewall wrapper, `0.1 m` decimetre coordinate conversion, start-of-lap geometry alignment, season-matched layout resolver, and non-overlapping Voronoi corner windows.
- `research_flagship/p1_counterfactual_corner.py` — Programme 1: Uniform 5 Hz Savitzky-Golay kinematics, constrained `g-g-v` envelope identification, energy-conserving reference-anchored counterfactual solver, Monte Carlo uncertainty propagation, and clean dry held-out validation.
- `research_flagship/p2_historical_corner_registry.py` — Programme 2: Season-matched multi-year corner intelligence registry (`corner_intelligence_registry.json`), speed-class Kleinman Empirical Bayes priors, true-zero vs unobservable coverage classification, and Benjamini-Yekutieli FDR context tests.
- `research_flagship/p3_overtake_origin.py` — Programme 3: Unwrapped 1.6 km sequence reconstruction, BIC piecewise slope-break changepoint attribution, matched negative-control falsification (`SUCCESSFUL_DEFENCE`), and sequence discriminator validation.
- `research_flagship/p4_predictive_intelligence.py` — Programme 4: Leak-free multi-horizon coherent HGBC + Isotonic survival model (`within_1/2/3/5_laps`), competing-risk survival comparison, opponent 3-lap pit hazard & tyre-cliff siblings, and timestamped causal historical replay harness.
- `research_flagship/run_all_flagship_programmes.py` — Deterministic end-to-end orchestrator + scientific figure generator.
- `research_flagship/tests/test_flagship_programmes.py` — Regression, adversarial, anti-leakage, physics invariance, and contract governance suite.

## Reproducibility

```bash
# Run all flagship scientific programmes & generate synthesis JSON + corner registry + figures
./.venv/bin/python -u research_flagship/run_all_flagship_programmes.py

# Run complete verification test suites (Flagship + V4.4 Foundation/Empirical + Research Firewall)
PYTHONPATH=research_v4_4:. ./.venv/bin/pytest -v research_flagship/tests/ research_v4_4/tests_foundation/ research_v4_4/tests_empirical/ research_programmes/tests/
```
