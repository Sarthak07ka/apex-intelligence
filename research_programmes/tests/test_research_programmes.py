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
from research_programmes.p4_strategy_intelligence import all_intervening_laps_green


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

    # Aggregate queries without season/round_number columns MUST still physically see ONLY the 90 dev races
    agg_races = int(sb.query_duck_dev("SELECT COUNT(*) AS n FROM races")["n"].iloc[0])
    assert agg_races == 90
    agg_laps = int(sb.query_duck_dev("SELECT COUNT(*) AS n FROM laps WHERE session_code = 'R'")["n"].iloc[0])
    assert agg_laps == 98724

    # Generic SQLite queries MUST execute strictly on stripped dev SQLite and contain zero holdout rows
    sqlite_holdout = sb.query_sqlite_ro(
        "SELECT COUNT(*) AS n FROM data_coverage WHERE season >= 2025 AND round_number >= 23 AND season = 2025"
    )
    assert int(sqlite_holdout[0]["n"]) == 0

    # Unsafe SQL constructs & explicit 2026 references MUST raise before execution
    with pytest.raises(HoldoutAccessViolation):
        sb.query_duck_dev("SELECT COUNT(*) FROM races WHERE season = 2026")
    with pytest.raises(HoldoutAccessViolation):
        sb.query_duck_dev("SELECT * FROM read_parquet('data/parquet/telemetry/season=2026/round=01/R.parquet')")

    dev_races = sb.dev_races()
    assert len(dev_races) == 90
    assert (dev_races["season"].astype(int) <= 2025).all()
    assert not any(
        f"{int(r.season)}-{int(r.round_number):02d}" in sb.quarantined_races for r in dev_races.itertuples()
    )


def test_versioned_circuits_and_all_green_undercut_guard() -> None:
    sb = ReadOnlyDevSandbox()
    nc_sg_22, _ = sb.corners_count_for("marina_bay", 2022)
    nc_sg_23, _ = sb.corners_count_for("marina_bay", 2023)
    assert nc_sg_22 >= 1 and nc_sg_23 >= 1

    # Verify all_intervening_laps_green catches an intermediate SC lap ('4') between pit-in (lap 10) and pit-out+1 (lap 13)
    lookup_sc = {
        ("2024-01", "ATT", 10): (5, 1.1, "1", True, 12, "MEDIUM"),
        ("2024-01", "DEF", 10): (4, 0.9, "1", False, 15, "MEDIUM"),
        ("2024-01", "ATT", 11): (9, 2.5, "4", False, 1, "HARD"),  # intervening SC lap!
        ("2024-01", "DEF", 11): (3, 1.0, "4", False, 16, "MEDIUM"),
        ("2024-01", "ATT", 12): (6, 1.8, "1", False, 2, "HARD"),
        ("2024-01", "DEF", 12): (4, 1.2, "1", True, 17, "MEDIUM"),
        ("2024-01", "ATT", 13): (4, 1.4, "1", False, 3, "HARD"),
        ("2024-01", "DEF", 13): (5, 1.1, "1", False, 1, "HARD"),
    }
    assert all_intervening_laps_green(lookup_sc, "2024-01", "ATT", "DEF", 10, 13) is False
    lookup_green = dict(lookup_sc)
    lookup_green[("2024-01", "ATT", 11)] = (9, 2.5, "1", False, 1, "HARD")
    lookup_green[("2024-01", "DEF", 11)] = (3, 1.0, "1", False, 16, "MEDIUM")
    assert all_intervening_laps_green(lookup_green, "2024-01", "ATT", "DEF", 10, 13) is True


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


def test_generated_research_outputs_consistent_and_governance_clean() -> None:
    rep_path = REPO_ROOT / "reports" / "research_results.json"
    if not rep_path.exists():
        pytest.skip("Run python research_programmes/run_all_programmes.py first to verify generated artifacts.")
    data = json.loads(rep_path.read_text(encoding="utf-8"))
    assert data["sealed_holdout_accessed"] is False
    assert data["quarantined_holdout_count"] == 25
    assert data.get("p6_repeated_evaluation_blocked") is True
    for pkey in [
        "P1_autonomous_discovery",
        "P2_overtaking_science",
        "P3_driver_performance",
        "P4_strategy_intelligence",
        "P5_predictive_failure_analysis",
        "P6_regulation_transfer",
    ]:
        assert pkey in data["programmes"]
        fig = REPO_ROOT / data["programmes"][pkey]["figure"] if not str(data["programmes"][pkey]["figure"]).startswith("/") else Path(data["programmes"][pkey]["figure"])
        assert fig.exists() and fig.stat().st_size > 10_000

    # Consistency guards: P2 83.87% across JSON + Markdown, P5 NOT_GRANTED, P4 all-green verified, specs valid
    p2 = data["programmes"]["P2_overtaking_science"]
    assert p2["sequential_propagation"]["upstream_origin_fraction"] == 0.8387
    p2_md = (REPO_ROOT / "reports" / "PROGRAMME_2_OVERTAKING_SCIENCE.md").read_text(encoding="utf-8")
    synth_md = (REPO_ROOT / "reports" / "EXECUTIVE_RESEARCH_SYNTHESIS.md").read_text(encoding="utf-8")
    assert "83.87%" in p2_md and "83.87%" in synth_md
    assert "86.27%" not in synth_md

    p4 = data["programmes"]["P4_strategy_intelligence"]
    assert p4["undercut_analysis"]["all_intervening_laps_verified_green"] is True
    assert p4["interval_integrity_audit"]["leader_zero_interval_reclassified_to_clean_air"] > 0

    p5 = data["programmes"]["P5_predictive_failure_analysis"]
    assert p5["ovt_hgb_success_contrast"]["reconciled_independent_approval"] == "NOT_GRANTED"
    assert p5["ovt_hgb_success_contrast"]["reconciled_release_candidate_state"] == "RESEARCH_ONLY"

    p6 = data["programmes"]["P6_regulation_transfer"]
    assert p6["evaluation_policy"] == "ARCHIVED_NO_REPEAT_EXPOSURE_FROM_bdac65d"

    specs = json.loads((REPO_ROOT / "research_specs" / "apex_research_output_specs_v1.json").read_text(encoding="utf-8"))
    assert len(specs["output_specifications"]) == 8
