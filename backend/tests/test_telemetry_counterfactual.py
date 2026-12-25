from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient

from apex.api.main import app
from apex.api.routers import telemetry_counterfactual as cf
from apex.config import ROOT_DIR, settings

REAL_REL = Path("parquet/telemetry/season=2022/round=10/R.parquet")


def _synthetic_lap_frame(
    driver: str,
    lap_number: int,
    sector_times_s: tuple[float, float, float],
    *,
    length_m: float = 5000.0,
    n_samples: int = 800,
    time_gap_s: float | None = None,
) -> pd.DataFrame:
    """A deterministic piecewise-constant-speed lap with piecewise-linear t(d)."""
    d = np.linspace(0.0, length_m, n_samples)
    knots = np.array([0.0, length_m / 3.0, 2.0 * length_m / 3.0, length_m])
    cumulative_t = np.concatenate([[0.0], np.cumsum(sector_times_s)])
    t = np.interp(d, knots, cumulative_t)
    segment = np.clip(np.searchsorted(knots, d, side="right") - 1, 0, 2)
    speeds_mps = (length_m / 3.0) / np.asarray(sector_times_s, dtype=float)
    speed_kmh = speeds_mps[segment] * 3.6
    if time_gap_s is not None:
        # Insert a telemetry outage after the first sample: elapsed clock time jumps
        # while distance is unchanged, making the lap ineligible.
        t = t.copy()
        t[1:] = t[1:] + time_gap_s
    return pd.DataFrame(
        {
            "driver_code": driver,
            "lap_number": lap_number,
            "session_time_s": 1000.0 + t,
            "distance_m": d,
            "speed_kmh": speed_kmh,
            "provenance_source": np.where(np.arange(n_samples) % 2 == 0, "pos", "car"),
        }
    )


def _write_fixture(tmp_path: Path) -> Path:
    frames = [
        # Baseline: 90.0 s total, 30.0 s per distance third.
        _synthetic_lap_frame("AAA", 1, (30.0, 30.0, 30.0)),
        # Entry/exit speed differs by ~3.4 km/h; opening third is 0.5 s faster.
        _synthetic_lap_frame("AAA", 2, (29.5, 30.5, 30.5)),
        # Entry/exit speed differs by ~6.9 km/h: outside +/-5 km/h.
        _synthetic_lap_frame("AAA", 3, (29.0, 31.0, 31.0)),
        # Entry/exit speed differs by ~1.6 km/h; opening third is 0.4 s slower.
        _synthetic_lap_frame("AAA", 4, (30.4, 30.2, 30.2)),
        # Entry/exit speed differs by ~4.9 km/h; opening third is 0.75 s slower.
        _synthetic_lap_frame("AAA", 5, (30.75, 30.1, 30.1)),
        # Telemetry gap >= 2 s: never eligible as baseline or donor.
        _synthetic_lap_frame("AAA", 6, (29.0, 30.5, 30.5), time_gap_s=5.0),
        # Another driver supplies available_drivers and contributes to reference length.
        _synthetic_lap_frame("BBB", 1, (30.0, 30.0, 30.0)),
    ]
    path = tmp_path / "R.parquet"
    pd.concat(frames, ignore_index=True).to_parquet(path, index=False)
    return path


def test_synthetic_custom_corner_window_arithmetic_and_uncertainty(tmp_path: Path) -> None:
    path = _write_fixture(tmp_path)
    # A bounded window wholly inside the opening third: 0.10-0.20 of a 5000 m lap.
    result = cf.build_counterfactual(
        driver="AAA",
        start_fraction=0.10,
        end_fraction=0.20,
        corner_number=3,
        telemetry_path=path,
    )

    assert result["supported"] is True
    assert result["abstained"] is False
    assert result["counterfactual_id"] == "silverstone-2022-aaa-l1-c3-from-l2"
    assert result["window"]["kind"] == "corner_window"
    assert result["window"]["corner_number"] == 3
    assert result["window"]["start_fraction"] == pytest.approx(0.10, abs=1e-6)
    assert result["window"]["end_fraction"] == pytest.approx(0.20, abs=1e-6)
    assert "Corner 3 window" in result["window"]["label"]

    assert result["baseline"]["lap_number"] == 1
    assert result["baseline"]["telemetry_lap_time_s"] == pytest.approx(90.0, abs=1e-6)
    assert result["baseline"]["window"]["distance_m"] == pytest.approx(500.0, abs=0.1)
    assert result["baseline"]["window"]["time_s"] == pytest.approx(9.0, abs=0.002)
    assert result["baseline"]["rest_of_lap_s"] == pytest.approx(81.0, abs=0.002)

    # Lap 2 is the fastest compatible donor; lap 3 is deliberately out of tolerance.
    assert result["alternate"]["donor_lap_number"] == 2
    assert result["alternate"]["window_time_s"] == pytest.approx(8.85, abs=0.002)
    assert result["alternate"]["entry_speed_mismatch_kmh"] == pytest.approx(3.4, abs=0.1)
    assert result["alternate"]["exit_speed_mismatch_kmh"] == pytest.approx(3.4, abs=0.1)
    assert result["matching"]["matched_donor_count"] == 3
    assert [row["lap_number"] for row in result["donor_pool"]] == [2, 4, 5]
    assert {row["lap_number"] for row in result["donor_pool"] if row["selected"]} == {2}

    whole = result["whole_lap"]
    assert whole["delta_s"] == pytest.approx(-0.15, abs=0.002)
    assert whole["counterfactual_lap_time_s"] == pytest.approx(89.85, abs=0.002)
    assert whole["rest_of_lap_held_fixed_s"] == pytest.approx(81.0, abs=0.002)
    assert whole["direction"] == "faster"
    assert whole["observed_lap_time_s"] - whole["rest_of_lap_held_fixed_s"] == pytest.approx(
        result["baseline"]["window"]["time_s"], abs=0.002
    )

    unc = result["uncertainty"]
    assert unc["kind"] == "sensitivity_envelope_not_confidence_interval"
    assert unc["donor_delta_range_s"] == pytest.approx([-0.15, 0.225], abs=0.002)
    assert unc["donor_delta_range_s"][0] <= whole["delta_s"] <= unc["donor_delta_range_s"][1]
    assert unc["combined_sensitivity_range_s"] == pytest.approx([-0.16, 0.24], abs=0.02)
    assert unc["n_faster_donors"] == 1
    assert unc["n_slower_donors"] == 2
    assert unc["sign_robust"] is False
    assert "not robust" in unc["sign_interpretation"].lower()
    assert result["available_drivers"] == ["AAA", "BBB"]


def test_synthetic_sector_preset_still_works_when_bounds_are_omitted(tmp_path: Path) -> None:
    path = _write_fixture(tmp_path)
    result = cf.build_counterfactual(driver="AAA", sector=1, telemetry_path=path)

    assert result["supported"] is True
    assert result["window"]["kind"] == "distance_third"
    assert result["counterfactual_id"] == "silverstone-2022-aaa-l1-s1-from-l2"
    assert result["baseline"]["window"]["distance_m"] == pytest.approx(5000.0 / 3.0, abs=0.1)
    assert result["baseline"]["window"]["time_s"] == pytest.approx(30.0, abs=0.002)
    assert result["whole_lap"]["delta_s"] == pytest.approx(-0.5, abs=0.002)
    assert result["uncertainty"]["donor_delta_range_s"] == pytest.approx([-0.5, 0.75], abs=0.002)
    assert result["uncertainty"]["sign_robust"] is False


def test_synthetic_tighter_matching_tolerance_and_short_window_abstain(tmp_path: Path) -> None:
    path = _write_fixture(tmp_path)
    result = cf.build_counterfactual(driver="AAA", start_fraction=0.10, end_fraction=0.20, match_tolerance_kmh=1.0, telemetry_path=path)

    assert result["supported"] is False
    assert result["abstained"] is True
    assert result["status"] == "abstained"
    assert result["abstention"]["code"] == "insufficient_matched_donors"
    assert "at least 3" in result["abstention"]["message"]
    assert result["fixed_assumptions"]

    short = cf.build_counterfactual(driver="AAA", start_fraction=0.100, end_fraction=0.101, telemetry_path=path)
    assert short["abstained"] is True
    assert short["abstention"]["code"] == "window_too_short"

    with pytest.raises(ValueError):
        cf.build_counterfactual(driver="AAA", start_fraction=0.20, telemetry_path=path)
    with pytest.raises(ValueError):
        cf.build_counterfactual(driver="AAA", start_fraction=0.30, end_fraction=0.20, telemetry_path=path)


def test_synthetic_ineligible_baseline_and_missing_dataset_abstain(tmp_path: Path) -> None:
    path = _write_fixture(tmp_path)
    ineligible = cf.build_counterfactual(driver="AAA", baseline_lap=6, start_fraction=0.10, end_fraction=0.20, telemetry_path=path)
    assert ineligible["abstained"] is True
    assert ineligible["abstention"]["code"] == "baseline_lap_not_eligible"

    missing = cf.build_counterfactual(driver="AAA", telemetry_path=tmp_path / "does-not-exist.parquet")
    assert missing["abstained"] is True
    assert missing["abstention"]["code"] == "telemetry_unavailable"
    assert missing["dataset"]["read_only"] is True


def test_api_router_custom_bounds_abstention_and_validation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _write_fixture(tmp_path)
    monkeypatch.setattr(cf, "_resolve_telemetry_path", lambda *_args, **_kwargs: path)
    client = TestClient(app)

    ok = client.get(
        "/api/v1/telemetry/counterfactual",
        params={"driver": "AAA", "start_fraction": 0.10, "end_fraction": 0.20, "corner_number": 3},
    )
    assert ok.status_code == 200
    body = ok.json()
    assert body["supported"] is True
    assert body["counterfactual_id"] == "silverstone-2022-aaa-l1-c3-from-l2"
    assert body["whole_lap"]["delta_s"] == pytest.approx(-0.15, abs=0.002)
    assert body["uncertainty"]["sign_robust"] is False

    abstained = client.get(
        "/api/v1/telemetry/counterfactual",
        params={"driver": "AAA", "start_fraction": 0.10, "end_fraction": 0.20, "match_tolerance_kmh": 1.0},
    )
    assert abstained.status_code == 200
    assert abstained.json()["abstained"] is True
    assert abstained.json()["abstention"]["code"] == "insufficient_matched_donors"

    # Contract errors are HTTP 422; missing data is a scientific abstention at HTTP 200.
    assert client.get("/api/v1/telemetry/counterfactual", params={"start_fraction": 0.10}).status_code == 422
    assert client.get("/api/v1/telemetry/counterfactual", params={"start_fraction": 0.20, "end_fraction": 0.10}).status_code == 422
    assert client.get("/api/v1/telemetry/counterfactual", params={"sector": "sector_4"}).status_code == 422
    assert client.get("/api/v1/telemetry/counterfactual", params={"match_tolerance_kmh": 99}).status_code == 422

    monkeypatch.undo()
    # The test environment isolates settings.parquet_dir to an empty temp directory.
    assert client.get("/api/v1/telemetry/counterfactual").json()["abstention"]["code"] == "telemetry_unavailable"


def _real_parquet() -> Path:
    path = ROOT_DIR / "data" / REAL_REL
    if not path.is_file():
        pytest.skip("2022 Silverstone telemetry extract is not present under data/parquet in this checkout")
    return path


def test_real_2022_silverstone_turn3_window_is_read_only_and_defensible(monkeypatch: pytest.MonkeyPatch) -> None:
    real_path = _real_parquet()
    before = hashlib.sha256(real_path.read_bytes()).hexdigest()

    # Exercise the real read-only extract through settings.parquet_dir only.
    monkeypatch.setattr(settings, "apex_data_dir", ROOT_DIR / "data")
    assert cf._resolve_telemetry_path(cf.SEASON, cf.ROUND_NUMBER, cf.SESSION_CODE) == real_path

    response = TestClient(app).get("/api/v1/telemetry/counterfactual")
    after = hashlib.sha256(real_path.read_bytes()).hexdigest()

    assert response.status_code == 200
    body = response.json()
    assert after == before
    assert body["supported"] is True
    assert body["dataset"]["source_path"] == "parquet/telemetry/season=2022/round=10/R.parquet"
    assert body["dataset"]["eligible_driver_count"] == 17
    assert body["dataset"]["eligible_lap_count"] == 639

    # Default practical counterfactual: LEC's fastest eligible lap (38), bounded Turn 3 window.
    window = body["window"]
    assert window["kind"] == "corner_window"
    assert window["corner_number"] == 3
    assert window["start_fraction"] == pytest.approx(0.123054, abs=1e-6)
    assert window["end_fraction"] == pytest.approx(0.174728, abs=1e-6)
    assert body["counterfactual_id"] == "silverstone-2022-lec-l38-c3-from-l44"

    assert body["baseline"]["driver_code"] == "LEC"
    assert body["baseline"]["lap_number"] == 38
    assert body["baseline"]["telemetry_lap_time_s"] == pytest.approx(90.989, abs=0.002)
    assert body["baseline"]["window"]["time_s"] == pytest.approx(7.583, abs=0.002)
    assert body["baseline"]["window"]["distance_m"] == pytest.approx(299.01, abs=0.1)
    assert body["baseline"]["window"]["entry_speed_kmh"] == pytest.approx(284.2, abs=0.1)
    assert body["baseline"]["window"]["exit_speed_kmh"] == pytest.approx(83.0, abs=0.1)

    assert body["alternate"]["donor_lap_number"] == 44
    assert body["alternate"]["window_time_s"] == pytest.approx(7.248, abs=0.002)
    assert body["alternate"]["entry_speed_kmh"] == pytest.approx(280.0, abs=0.1)
    assert body["alternate"]["exit_speed_kmh"] == pytest.approx(85.9, abs=0.1)
    assert body["alternate"]["max_abs_boundary_speed_mismatch_kmh"] <= 5.0
    assert body["matching"]["matched_donor_count"] == 8
    assert body["matching"]["lap_metadata_cross_checked"] is True
    assert body["matching"]["compound_filter_applied"] is True

    whole = body["whole_lap"]
    assert whole["delta_s"] == pytest.approx(-0.335, abs=0.002)
    assert whole["counterfactual_lap_time_s"] == pytest.approx(90.654, abs=0.002)
    assert whole["rest_of_lap_held_fixed_s"] == pytest.approx(83.406, abs=0.002)
    assert whole["direction"] == "faster"
    assert whole["observed_lap_time_s"] - whole["rest_of_lap_held_fixed_s"] == pytest.approx(
        body["baseline"]["window"]["time_s"], abs=0.002
    )

    unc = body["uncertainty"]
    assert unc["donor_delta_range_s"] == pytest.approx([-0.335, 0.007], abs=0.002)
    assert unc["donor_delta_median_s"] == pytest.approx(-0.119, abs=0.002)
    assert unc["winners_curse_gap_s"] == pytest.approx(0.216, abs=0.002)
    assert unc["combined_sensitivity_range_s"] == pytest.approx([-0.336, 0.007], abs=0.004)
    assert unc["n_faster_donors"] == 7
    assert unc["n_slower_donors"] == 1
    assert unc["sign_robust"] is False
    assert "not robust" in unc["sign_interpretation"].lower()
    assert {row["lap_number"] for row in body["donor_pool"] if row["selected"]} == {44}
    assert len(body["fixed_assumptions"]) == 6
    assert "not an independent verification" in " ".join(body["fixed_assumptions"])


def test_real_2022_selected_corner_bounds_override_default_and_can_abstain(monkeypatch: pytest.MonkeyPatch) -> None:
    real_path = _real_parquet()
    monkeypatch.setattr(settings, "apex_data_dir", ROOT_DIR / "data")
    client = TestClient(app)

    # Selected Turn 4 window (+/-150 m): explicit normalized bounds, not the default Turn 3 bounds.
    lap_length_m = 5805.6
    start = (1035.0 - 150.0) / lap_length_m
    end = (1035.0 + 150.0) / lap_length_m
    selected = client.get(
        "/api/v1/telemetry/counterfactual",
        params={"driver": "LEC", "start_fraction": start, "end_fraction": end, "corner_number": 4},
    )
    assert selected.status_code == 200
    body = selected.json()
    assert body["supported"] is True
    assert body["counterfactual_id"] == "silverstone-2022-lec-l38-c4-from-l34"
    assert body["window"]["corner_number"] == 4
    assert body["window"]["source"] == "caller_supplied_normalized_bounds"
    assert body["whole_lap"]["delta_s"] == pytest.approx(0.155, abs=0.002)
    assert body["uncertainty"]["sign_robust"] is True

    # Tight boundary-speed matching can abstain even when the data file is healthy.
    abstained = client.get(
        "/api/v1/telemetry/counterfactual",
        params={"driver": "HAM", "sector": "sector_2", "match_tolerance_kmh": 5.0},
    )
    assert abstained.status_code == 200
    assert abstained.json()["abstained"] is True
    assert abstained.json()["abstention"]["code"] == "insufficient_matched_donors"
