from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO_ROOT / "backend"))
sys.path.insert(0, str(REPO_ROOT))

from research_programmes.data_sandbox import HoldoutAccessViolation, ReadOnlyDevSandbox
from research_programmes.p1_autonomous_discovery import _benjamini_yekutieli
from research_programmes.p2_overtaking_science import _empirical_bayes_beta_binomial, _wilson_ci


def test_sandbox_firewall_blocks_all_sealed_holdout_races() -> None:
    sb = ReadOnlyDevSandbox()
    assert len(sb.quarantined_races) == 25
    # Verify every single quarantined race is blocked at query & telemetry boundaries
    for rk in sorted(sb.quarantined_races):
        s_str, r_str = rk.split("-")
        with pytest.raises(HoldoutAccessViolation):
            sb.assert_dev_race(int(s_str), int(r_str))
        with pytest.raises(HoldoutAccessViolation):
            sb.dev_telemetry(int(s_str), int(r_str))

    # Verify SQL result-row assertion catches illegal 2026 leakage even inside raw query_duck_dev
    with pytest.raises(HoldoutAccessViolation):
        sb.query_duck_dev("SELECT season, round_number FROM races WHERE season = 2026 LIMIT 5")

    dev_races = sb.dev_races()
    assert len(dev_races) == 90
    assert (dev_races["season"].astype(int) <= 2025).all()
    assert not any(
        f"{int(r.season)}-{int(r.round_number):02d}" in sb.quarantined_races for r in dev_races.itertuples()
    )


def test_by_fdr_and_empirical_bayes_invariants() -> None:
    # Benjamini-Yekutieli adjusted p-values are monotone vs sorted input, in [0, 1], and >= raw p
    p = np.array([0.001, 0.02, 0.04, 0.50])
    q = _benjamini_yekutieli(p)
    assert np.all((q >= 0.0) & (q <= 1.0))
    assert np.all(q >= p)
    assert q[0] <= q[1] <= q[2] <= q[3]

    # Wilson CI & Beta-Binomial shrinkage stay inside [0, 1] and pull tiny samples toward prior
    lo, hi = _wilson_ci(3, 10)
    assert 0.0 <= lo < 0.3 < hi <= 1.0
    k = np.array([2, 120, 40])
    n = np.array([5, 400, 150])
    a0, b0, post = _empirical_bayes_beta_binomial(k, n)
    assert a0 > 0 and b0 > 0
    assert np.all((post > 0.0) & (post < 1.0))


def test_generated_research_outputs_exist_and_production_clean() -> None:
    rep_path = REPO_ROOT / "reports" / "research_results.json"
    if not rep_path.exists():
        pytest.skip("Run python research_programmes/run_all_programmes.py first to verify generated artifacts.")
    data = json.loads(rep_path.read_text(encoding="utf-8"))
    assert data["sealed_holdout_accessed"] is False
    assert data["quarantined_holdout_count"] == 25
    for pkey in [
        "P1_autonomous_discovery",
        "P2_overtaking_science",
        "P3_driver_performance",
        "P4_strategy_intelligence",
        "P5_predictive_failure_analysis",
        "P6_regulation_transfer",
    ]:
        assert pkey in data["programmes"]
        fig = REPO_ROOT / data["programmes"][pkey]["figure"]
        assert fig.exists() and fig.stat().st_size > 10_000
