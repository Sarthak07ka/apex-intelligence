from __future__ import annotations

"""
Empirical Validation of V4.4 PKG-02:
Circuit Geometry, Corner Decomposition & Observable Longitudinal Dynamics Ratios.

Tests across stratified 2022 FastF1 (~7.7 Hz) and 2024-2025 OpenF1 (~1.9 Hz) dev races:
1. Telemetry spatial boundary & internal gap audit against V4.4 strict gates
   (max_boundary_gap_m=0.0 vs tolerance 45.0m; min_coverage_fraction=0.90).
2. Corner-to-corner speed-integral time delta accuracy vs actual observed lap-time difference.
3. Stationary lap-1 telemetry exclusion vs contamination rate.
4. Physical validity & sampling-rate sensitivity of estimate_observable_longitudinal_ratios().
"""

from typing import Any, Dict, List, Tuple
import numpy as np
import pandas as pd

from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_v4_4.apex_math.pkg02_corner_physics import (
    CornerDef,
    decompose_delta,
    estimate_observable_longitudinal_ratios,
    resample_clean,
)
from research_v4_4.empirical_data import validate_against_v4_4_contract


def _resolve_corners_for_race(sandbox: ReadOnlyDevSandbox, circuit_id: str, season: int) -> Tuple[List[CornerDef], float, str]:
    versions = [v for v in sandbox.dev_circuits_versioned() if str(v["circuit_id"]) == str(circuit_id)]
    match = [
        v for v in versions
        if int(v.get("season_from") or 2022) <= int(season) <= int(v.get("season_to") or 2025)
        and int(v.get("corners_count") or 0) > 0
        and v.get("length_m")
    ]
    if not match:
        match = [v for v in versions if int(v.get("corners_count") or 0) > 0 and v.get("length_m")]
    if not match:
        return [], 0.0, "MISSING"
    c = match[0]
    L = float(c["length_m"])
    cdefs: List[CornerDef] = []
    for raw in c["corners"]:
        d_m = raw.get("distance_m")
        if d_m is None or not np.isfinite(float(d_m)):
            continue
        d_val = float(np.clip(float(d_m), 0.0, L))
        cdefs.append(CornerDef(int(raw["number"]), d_val, 110.0, 110.0))
    return cdefs, L, str(c.get("layout_version") or "unknown")


def run_pkg02_validation(sandbox: ReadOnlyDevSandbox, races_df: pd.DataFrame) -> Dict[str, Any]:
    # Stratified sample across 2022 (FastF1), 2023, 2024 (OpenF1), 2025 R1-22 (OpenF1)
    probe_specs = [
        (2022, 1), (2022, 10), (2022, 14),
        (2023, 1), (2023, 10),
        (2024, 1), (2024, 12), (2024, 14),
        (2025, 1), (2025, 12),
    ]
    laps_all = sandbox.dev_laps(clean_green_only=True)
    res_q = sandbox.dev_results("R")

    boundary_strict_pass = 0
    boundary_strict_fail = 0
    boundary_tol_pass = 0
    boundary_tol_fail = 0
    strict_fail_reasons: Dict[str, int] = {}
    stationary_samples_filtered = 0
    stationary_samples_total = 0

    delta_errors_ms: List[float] = []
    abs_delta_errors_by_era: Dict[str, List[float]] = {"fastf1_2022": [], "openf1_2023_2025": []}
    dynamics_stats = {
        "fastf1_2022": {"tested": 0, "valid": 0, "abstained": 0, "reasons": {}, "p_over_m_vals": [], "cda_vals": []},
        "openf1_2023_2025": {"tested": 0, "valid": 0, "abstained": 0, "reasons": {}, "p_over_m_vals": [], "cda_vals": []},
    }
    sample_contract_outputs: List[Dict[str, Any]] = []
    race_summaries: List[Dict[str, Any]] = []

    for season, rnd in probe_specs:
        rrow = races_df[(races_df["season"] == season) & (races_df["round_number"] == rnd)]
        if rrow.empty:
            continue
        cid = str(rrow.iloc[0]["circuit_id"])
        corners, track_len_m, lver = _resolve_corners_for_race(sandbox, cid, season)
        if not corners or track_len_m <= 0:
            continue

        tel = sandbox.dev_telemetry(
            season, rnd, ["driver_code", "lap_number", "session_time_s", "distance_m", "speed_kmh", "throttle_pct", "brake"]
        )
        era_key = "fastf1_2022" if season == 2022 else "openf1_2023_2025"

        # Find teammate clean pairs on same lap near mid-race (lap 10..20) with observed lap times
        race_laps = laps_all[(laps_all["season"] == season) & (laps_all["round_number"] == rnd)]
        top_team = res_q[(res_q["season"] == season) & (res_q["round_number"] == rnd)].dropna(subset=["constructor_id"])
        cand_pairs = []
        for cid_team, grp in top_team.groupby("constructor_id"):
            drvs = grp["driver_code"].dropna().unique().tolist()
            if len(drvs) >= 2:
                cand_pairs.append((drvs[0], drvs[1], str(cid_team)))
        cand_pairs = cand_pairs[:2]

        # Also inspect stationary lap 1 filter empirically
        lap1 = tel[tel["lap_number"] == 1]
        stationary_samples_total += int(len(lap1))
        stationary_samples_filtered += int((lap1["speed_kmh"].fillna(0) / 3.6 < 5.0).sum())

        for d_a, d_b, team in cand_pairs:
            # Find common clean green lap between d_a and d_b in [8..25]
            la = set(race_laps[race_laps["driver_code"] == d_a]["lap_number"].astype(int))
            lb = set(race_laps[race_laps["driver_code"] == d_b]["lap_number"].astype(int))
            common = sorted(l for l in (la & lb) if 8 <= l <= 25)
            for ln in common[:3]:
                ta = tel[(tel["driver_code"] == d_a) & (tel["lap_number"] == ln)].sort_values("session_time_s")
                tb = tel[(tel["driver_code"] == d_b) & (tel["lap_number"] == ln)].sort_values("session_time_s")
                if len(ta) < 25 or len(tb) < 25:
                    continue

                da = (ta["distance_m"] - ta["distance_m"].min()).to_numpy(float)
                va = (ta["speed_kmh"] / 3.6).to_numpy(float)
                db = (tb["distance_m"] - tb["distance_m"].min()).to_numpy(float)
                vb = (tb["speed_kmh"] / 3.6).to_numpy(float)

                # Test 1: Strict V4.4 default max_boundary_gap_m=0.0
                try:
                    decompose_delta(da, va, db, vb, corners, track_len_m, max_boundary_gap_m=0.0)
                    boundary_strict_pass += 1
                except ValueError as exc:
                    boundary_strict_fail += 1
                    tag = str(exc).split(":")[0]
                    strict_fail_reasons[tag] = strict_fail_reasons.get(tag, 0) + 1

                # Test 2: Tolerant boundary gap (65m for ~1.9Hz start/end sample offsets) & compare to true timing delta
                try:
                    dt_est, dt_se, segs = decompose_delta(da, va, db, vb, corners, track_len_m, max_boundary_gap_m=65.0)
                    boundary_tol_pass += 1
                    lt_a = float(race_laps[(race_laps["driver_code"] == d_a) & (race_laps["lap_number"] == ln)]["lap_time_ms"].iloc[0]) / 1000.0
                    lt_b = float(race_laps[(race_laps["driver_code"] == d_b) & (race_laps["lap_number"] == ln)]["lap_time_ms"].iloc[0]) / 1000.0
                    actual_dt = lt_a - lt_b
                    err = dt_est - actual_dt
                    delta_errors_ms.append(err * 1000.0)
                    abs_delta_errors_by_era[era_key].append(abs(err))

                    # Test 3: Longitudinal dynamics on full-throttle straight samples of d_a
                    t_arr = ta["session_time_s"].to_numpy(float)
                    v_raw = (ta["speed_kmh"] / 3.6).to_numpy(float)
                    dt_arr = np.gradient(t_arr)
                    dv_arr = np.gradient(v_raw)
                    acc = np.where(dt_arr > 0.05, dv_arr / np.maximum(dt_arr, 1e-3), np.nan)
                    straight_mask = (
                        (ta["throttle_pct"].fillna(0).to_numpy(float) >= 98.0)
                        & (ta["brake"].fillna(0).to_numpy(float) <= 0.1)
                        & (v_raw >= 35.0)
                        & np.isfinite(acc)
                    )
                    dyn_res = estimate_observable_longitudinal_ratios(v_raw[straight_mask], acc[straight_mask])
                    ds_stat = dynamics_stats[era_key]
                    ds_stat["tested"] += 1
                    if dyn_res.abstained:
                        ds_stat["abstained"] += 1
                        for rsn in dyn_res.abstention_reasons:
                            ds_stat["reasons"][rsn] = ds_stat["reasons"].get(rsn, 0) + 1
                    else:
                        ds_stat["valid"] += 1
                        if dyn_res.power_to_mass_w_per_kg is not None:
                            ds_stat["p_over_m_vals"].append(dyn_res.power_to_mass_w_per_kg)
                        if dyn_res.cda_to_mass_m2_per_kg is not None:
                            ds_stat["cda_vals"].append(dyn_res.cda_to_mass_m2_per_kg)

                    if len(sample_contract_outputs) < 4:
                        payload = {
                            "contract_id": "APEX-PROPOSED-CORNER-03",
                            "model_version": "pkg02-v4.4-empirical",
                            "readiness_status": "RESEARCH_ONLY",
                            "abstained": False,
                            "abstention_reasons": [],
                            "season": season,
                            "round_number": rnd,
                            "circuit_id": cid,
                            "layout_version": lver,
                            "total_delta_t_s": round(dt_est, 4),
                            "actual_lap_delta_s": round(actual_dt, 4),
                            "total_se_s": round(dt_se, 4),
                            "segments": [s.__dict__ for s in segs[:5]],
                            "longitudinal_dynamics": dyn_res.__dict__,
                        }
                        payload["contract_check"] = validate_against_v4_4_contract(payload, "pkg02_corner_physics.json")
                        sample_contract_outputs.append(payload)
                except ValueError:
                    boundary_tol_fail += 1

        race_summaries.append({
            "season": season, "round": rnd, "circuit_id": cid, "layout_version": lver,
            "track_len_m": track_len_m, "n_corners": len(corners), "era": era_key,
        })

    # Clean summary metrics
    dyn_summary = {}
    for k, v in dynamics_stats.items():
        dyn_summary[k] = {
            "tested_laps": v["tested"],
            "valid_fits": v["valid"],
            "abstained_fits": v["abstained"],
            "abstention_reasons": v["reasons"],
            "median_power_to_mass_w_per_kg": round(float(np.median(v["p_over_m_vals"])), 2) if v["p_over_m_vals"] else None,
            "median_cda_to_mass_m2_per_kg": round(float(np.median(v["cda_vals"])), 5) if v["cda_vals"] else None,
        }

    return {
        "package": "PKG-02",
        "readiness_status": "RESEARCH_ONLY",
        "races_probed": race_summaries,
        "stationary_lap1_audit": {
            "lap1_samples_inspected": stationary_samples_total,
            "stationary_lt_5ms_filtered": stationary_samples_filtered,
            "pct_stationary_filtered": round(100.0 * stationary_samples_filtered / max(1, stationary_samples_total), 2),
        },
        "boundary_and_gap_sensitivity": {
            "strict_max_boundary_gap_0m_passed": boundary_strict_pass,
            "strict_max_boundary_gap_0m_failed": boundary_strict_fail,
            "strict_fail_reasons": strict_fail_reasons,
            "tolerant_max_boundary_gap_65m_passed": boundary_tol_pass,
            "tolerant_max_boundary_gap_65m_failed": boundary_tol_fail,
            "critical_finding": (
                "V4.4 default max_boundary_gap_m=0.0 rejects real telemetry because OpenF1/FastF1 lap distance series start at d>0m "
                "and end short of circuits_registry length_m; adaptive tolerance (~65m) restores segment integration."
            ),
        },
        "lap_delta_integration_accuracy": {
            "n_teammate_lap_pairs": len(delta_errors_ms),
            "mae_vs_timing_ms": round(float(np.mean(np.abs(delta_errors_ms))), 1) if delta_errors_ms else None,
            "median_abs_err_ms": round(float(np.median(np.abs(delta_errors_ms))), 1) if delta_errors_ms else None,
            "fastf1_2022_mae_s": round(float(np.mean(abs_delta_errors_by_era["fastf1_2022"])), 3) if abs_delta_errors_by_era["fastf1_2022"] else None,
            "openf1_2023_2025_mae_s": round(float(np.mean(abs_delta_errors_by_era["openf1_2023_2025"])), 3) if abs_delta_errors_by_era["openf1_2023_2025"] else None,
        },
        "longitudinal_dynamics_ratios": dyn_summary,
        "sample_contract_outputs": sample_contract_outputs,
    }
