"""Deterministic Synthetic Fixtures (10 Families) & 12 Deliberate Scientific Defect Injections.

EXPLICIT PROVENANCE WARNING:
Every DataFrame generated here is tagged `provenance="SYNTHETIC_TEST_FIXTURE"` in an embedded
column AND uses synthetic identifiers so it CANNOT bypass provenance verification by flipping
a CLI flag to OBSERVED!
"""
from __future__ import annotations
import math
from typing import Any
import numpy as np
import pandas as pd
from apex.validation.schemas import DataProvenance, ModelFamily

CIRCUITS = ("BAH", "JED", "MEL", "SUZ", "MIA", "MON", "SIL", "SPA", "MONZA", "ABU")


def make_clean_overtaking_multi_horizon(n_races: int = 10, rows_per_race: int = 24, seed: int = 101) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for r in range(n_races):
        season = 2024 if r < 4 else (2025 if r < 7 else 2026)
        circ = CIRCUITS[r % len(CIRCUITS)]
        race_id = f"{season}_R{r + 1:02d}_{circ}"
        for i in range(rows_per_race):
            signal = float(rng.normal(0.0, 1.15))
            hs = [1.0 / (1.0 + math.exp(-(b + 0.95 * signal))) for b in (-2.0, -1.6, -1.3, -1.1)]
            surv, cums = 1.0, []
            for h in hs:
                surv *= (1.0 - h); cums.append(1.0 - surv)
            u = rng.random(); ys = [int(u < c) for c in cums]
            ft = float(100.0 + i * 30.0)
            rows.append({
                "provenance": DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
                "race_id": race_id, "race_chronological_order": r + 1, "season": season, "circuit_id": circ,
                "driver_id": f"DRV_{1 + (i % 6):02d}", "forecast_ts_s": ft, "outcome_ts_s": ft + 25.0,
                "feature_computed_at_ts": ft - 0.5, "signal_x": signal, "telemetry_completeness": 0.98, "abstained": 0,
                "p_next_corner": round(cums[0], 5), "p_next_sector": round(cums[1], 5),
                "p_next_lap": round(cums[2], 5), "p_next_3_laps": round(cums[3], 5),
                "y_next_corner": ys[0], "y_next_sector": ys[1], "y_next_lap": ys[2], "y_next_3_laps": ys[3],
                "base_p_next_corner": 0.16, "base_p_next_sector": 0.30, "base_p_next_lap": 0.43, "base_p_next_3_laps": 0.55,
            })
    return pd.DataFrame(rows)


def make_clean_competing_risks(n_races: int = 10, rows_per_race: int = 24, seed: int = 102) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for r in range(n_races):
        season = 2024 if r < 4 else (2025 if r < 7 else 2026)
        circ = CIRCUITS[r % len(CIRCUITS)]
        race_id = f"{season}_R{r + 1:02d}_{circ}"
        for i in range(rows_per_race):
            z = float(rng.normal(0.0, 1.2))
            p_pass = float(np.clip(1.0 / (1.0 + math.exp(-(-0.4 + 1.1 * z))) * 0.68, 0.04, 0.72))
            p_pit = float(np.clip(0.14 + 0.08 * math.sin(i), 0.05, 0.25))
            p_sc = 0.04
            p_def = float(np.clip((1.0 - p_pass - p_pit - p_sc) * 0.75, 0.05, 0.75))
            surv = max(0.0, 1.0 - (p_pass + p_def + p_pit + p_sc))
            if rng.random() < 0.15:
                cause, dur = "CENSORED", int(rng.integers(1, 5))
            else:
                pe = np.array([p_pass, p_def, p_pit, p_sc]); pe /= np.sum(pe)
                cause = str(rng.choice(["PASS_CONVERTED", "DEFENDED_RETAINED", "PIT_STOP_ABORT", "SC_OR_INCIDENT_ABORT"], p=pe))
                dur = int(rng.integers(1, 5))
            rows.append({
                "provenance": DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
                "race_id": race_id, "race_chronological_order": r + 1, "season": season, "circuit_id": circ,
                "duration_steps": dur, "event_cause": cause,
                "cif_pass": round(p_pass, 6), "cif_defend": round(p_def, 6), "cif_pit": round(p_pit, 6), "cif_sc": round(p_sc, 6), "surv_ongoing": round(surv, 6),
                "base_cif_pass": 0.30, "base_cif_defend": 0.42, "base_cif_pit": 0.14, "base_cif_sc": 0.04,
            })
    return pd.DataFrame(rows)


def make_clean_next_lap_time(n_races: int = 10, rows_per_race: int = 30, seed: int = 103) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for r in range(n_races):
        season = 2024 if r < 4 else (2025 if r < 7 else 2026)
        circ = CIRCUITS[r % len(CIRCUITS)]
        race_id = f"{season}_R{r + 1:02d}_{circ}"
        for i in range(rows_per_race):
            true_lt = 91.5 + 0.05 * i + (0.20 * max(0, i - 16)) + float(rng.normal(0.0, 0.16))
            pred_lt = true_lt + float(rng.normal(0.0, 0.12))
            rows.append({
                "provenance": DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
                "race_id": race_id, "race_chronological_order": r + 1, "season": season, "circuit_id": circ,
                "lap_number": 5 + i, "y_lap_time_s": round(true_lt, 4), "pred_lap_time_s": round(pred_lt, 4),
                "pi90_low_s": round(pred_lt - 0.20, 4), "pi90_high_s": round(pred_lt + 0.20, 4),
                "base_persistence_s": round(true_lt + float(rng.normal(0.0, 0.24)), 4),
                "base_ols_s": round(true_lt + float(rng.normal(0.0, 0.29)), 4),
            })
    return pd.DataFrame(rows)


def make_clean_tyre_degradation_and_cliff(n_races: int = 10, rows_per_race: int = 24, seed: int = 104) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for r in range(n_races):
        season = 2024 if r < 4 else (2025 if r < 7 else 2026)
        circ = CIRCUITS[r % len(CIRCUITS)]
        race_id = f"{season}_R{r + 1:02d}_{circ}"
        for i in range(rows_per_race):
            age = 4 + i
            p_cl = float(np.clip(1.0 / (1.0 + math.exp(-(-3.5 + 0.22 * age + float(rng.normal(0.0, 0.8))))), 0.03, 0.97))
            y_cl = int(rng.random() < p_cl)
            y_lt = 92.0 + 0.05 * age + float(rng.normal(0.0, 0.15))
            p_lt = y_lt + float(rng.normal(0.0, 0.13))
            rows.append({
                "provenance": DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
                "race_id": race_id, "race_chronological_order": r + 1, "season": season, "circuit_id": circ,
                "tyre_age": age, "y_lap_time_s": round(y_lt, 4), "pred_lap_time_s": round(p_lt, 4),
                "pi90_low_s": round(p_lt - 0.215, 4), "pi90_high_s": round(p_lt + 0.215, 4),
                "base_ols_s": round(y_lt + float(rng.normal(0.0, 0.27)), 4),
                "y_cliff_3laps": y_cl, "p_cliff_3laps": round(p_cl, 5),
                "base_p_cliff_3laps": round(float(np.clip(0.05 + 0.025 * max(0, age - 10), 0.05, 0.65)), 5),
            })
    return pd.DataFrame(rows)


def make_clean_opponent_pit_stop(n_races: int = 12, rows_per_race: int = 32, seed: int = 105) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for r in range(n_races):
        season = 2024 if r < 4 else (2025 if r < 8 else 2026)
        circ = CIRCUITS[r % len(CIRCUITS)]
        race_id = f"{season}_R{r + 1:02d}_{circ}"
        for i in range(rows_per_race):
            lap = 8 + i; rem = max(0, 57 - lap)
            if rem <= 1:
                p_pit, y_pit, b_pit = 0.0, 0, 0.01
            else:
                z = float(rng.normal(-1.8, 1.6))
                p_pit = float(np.clip(1.0 / (1.0 + math.exp(-z)), 0.01, 0.90))
                y_pit = int(rng.random() < p_pit)
                b_pit = 0.14
            rows.append({
                "provenance": DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
                "race_id": race_id, "race_chronological_order": r + 1, "season": season, "circuit_id": circ,
                "lap_number": lap, "laps_remaining": rem, "y_pitted": y_pit,
                "p_pit": round(p_pit, 5), "base_p_pit": round(b_pit, 5),
            })
    return pd.DataFrame(rows)


def make_clean_race_strategy_simulation(n_races: int = 10, n_drivers: int = 12, seed: int = 106) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for r in range(n_races):
        season = 2024 if r < 4 else (2025 if r < 7 else 2026)
        circ = CIRCUITS[r % len(CIRCUITS)]
        race_id = f"{season}_R{r + 1:02d}_{circ}"
        raw_w = np.exp(-0.45 * np.arange(n_drivers)); p_win = raw_w / np.sum(raw_w)
        winner = int(rng.choice(n_drivers, p=p_win))
        rem = [d for d in range(n_drivers) if d != winner]; rng.shuffle(rem)
        ranks = {winner: 0, **{d: rk for rk, d in enumerate(rem, start=1)}}
        for d in range(n_drivers):
            pw = float(p_win[d]); pp = float(min(1.0, pw + 0.25 * (1.0 - d / n_drivers))); ppts = float(min(1.0, pp + 0.35))
            rows.append({
                "provenance": DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
                "race_id": race_id, "race_chronological_order": r + 1, "season": season, "circuit_id": circ,
                "driver_id": f"DRV_{d + 1:02d}", "actual_rank_0idx": ranks[d],
                "pred_win_prob": round(pw, 6), "pred_podium_prob": round(pp, 6), "pred_points_prob": round(ppts, 6),
                "rps_model": round(float(rng.uniform(0.03, 0.08)), 5),
                "rps_uncoupled_baseline": round(float(rng.uniform(0.06, 0.12)), 5),
                "rps_static_baseline": round(float(rng.uniform(0.10, 0.18)), 5),
            })
    return pd.DataFrame(rows)


def make_clean_driver_constructor_separation(n_races: int = 10, seed: int = 107) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    lineups = {
        2024: {"TEAM_01": ("DRV_01", "DRV_02"), "TEAM_02": ("DRV_03", "DRV_04"), "TEAM_03": ("DRV_05", "DRV_06")},
        2025: {"TEAM_01": ("DRV_01", "DRV_03"), "TEAM_02": ("DRV_02", "DRV_05"), "TEAM_03": ("DRV_04", "DRV_06")},
        2026: {"TEAM_01": ("DRV_01", "DRV_05"), "TEAM_02": ("DRV_02", "DRV_04"), "TEAM_03": ("DRV_03", "DRV_06")},
    }
    rows = []
    for r in range(n_races):
        season = 2024 if r < 3 else (2025 if r < 6 else 2026)
        circ = CIRCUITS[r % len(CIRCUITS)]
        race_id = f"{season}_R{r + 1:02d}_{circ}"
        for team, drvs in lineups[season].items():
            for d in drvs:
                y = float(rng.normal(0.0, 0.45))
                rows.append({
                    "provenance": DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
                    "race_id": race_id, "race_chronological_order": r + 1, "season": season, "circuit_id": circ,
                    "driver_id": d, "constructor_id": team,
                    "y_pace_residual_s": round(y, 4),
                    "pred_pace_residual_s": round(y + float(rng.normal(0.0, 0.13)), 4),
                    "base_raw_driver_s": round(y + float(rng.normal(0.0, 0.34)), 4),
                    "base_car_only_s": round(y + float(rng.normal(0.0, 0.26)), 4),
                })
    df = pd.DataFrame(rows)
    df2 = df.copy(); df2["y_pace_residual_s"] = (df2["y_pace_residual_s"] + rng.normal(0.0, 0.04, len(df2))).round(4)
    return pd.concat([df, df2], ignore_index=True)


def make_clean_championship_forecasting(n_snapshots: int = 8, n_contenders: int = 6, seed: int = 108) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for s_idx in range(n_snapshots):
        season = 2024 if s_idx < 3 else (2025 if s_idx < 6 else 2026)
        race_id = f"{season}_SNAP_{s_idx + 1:02d}"
        raw = np.exp(-0.85 * np.arange(n_contenders)); p_mod = raw / np.sum(raw)
        winner = int(rng.choice(n_contenders, p=p_mod))
        p_stat = np.array([0.82 if i == 0 else 0.18 / (n_contenders - 1) for i in range(n_contenders)])
        for i in range(n_contenders):
            final_pts = float(max(20.0, 420.0 - 55.0 * i + rng.normal(0.0, 18.0)))
            rows.append({
                "provenance": DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
                "race_id": race_id, "race_chronological_order": s_idx + 1, "season": season,
                "entity_id": f"DRV_{i + 1:02d}", "entity_type": "WDC",
                "y_won_title": int(i == winner), "p_title_model": round(float(p_mod[i]), 6),
                "p_title_static_baseline": round(float(p_stat[i]), 6),
                "pred_expected_pts": round(final_pts + float(rng.normal(0.0, 14.0)), 2),
                "y_final_pts": round(final_pts, 2),
            })
    return pd.DataFrame(rows)


def make_clean_regulation_era_transfer(n_races: int = 8, rows_per_race: int = 32, seed: int = 109) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows = []
    for r in range(n_races):
        circ = CIRCUITS[r % len(CIRCUITS)]
        race_id = f"2026_R{r + 12:02d}_{circ}"
        for _ in range(rows_per_race):
            z = float(rng.normal(0.0, 1.3))
            p_tr = float(np.clip(1.0 / (1.0 + math.exp(-z)), 0.03, 0.97))
            y = int(rng.random() < p_tr)
            p_src = float(np.clip(1.0 / (1.0 + math.exp(-(z - 0.95))), 0.02, 0.98))
            p_pool = float(np.clip(1.0 / (1.0 + math.exp(-(z - 0.55))), 0.02, 0.98))
            p_tgt = float(np.clip(1.0 / (1.0 + math.exp(-(z + float(rng.normal(0.0, 0.95))))), 0.02, 0.98))
            rows.append({
                "provenance": DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
                "race_id": race_id, "race_chronological_order": r + 12, "season": 2026, "circuit_id": circ,
                "y_true": y, "p_transfer": round(p_tr, 5), "p_source_only": round(p_src, 5),
                "p_target_only": round(p_tgt, 5), "p_unweighted_pooled": round(p_pool, 5),
            })
    return pd.DataFrame(rows)


def make_clean_anomaly_and_discovery(n_races: int = 6, rows_per_race: int = 25, seed: int = 110) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    rows, idx = [], 0
    for r in range(n_races):
        season = 2025 if r < 3 else 2026
        race_id = f"{season}_R{r + 1:02d}"
        for i in range(rows_per_race):
            is_anom = int(i == 0 or i == 1)
            pv = float(rng.uniform(1e-5, 0.0005)) if is_anom else float(rng.uniform(0.02, 0.99))
            qv = pv * 10.0 if is_anom else min(1.0, pv * 3.0)
            rows.append({
                "provenance": DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
                "race_id": race_id, "race_chronological_order": r + 1, "season": season,
                "record_id": f"REC_{idx:04d}", "p_value": round(pv, 6), "fdr_q_value": round(min(1.0, qv), 6),
                "flagged_model": int(qv <= 0.05), "flagged_naive_baseline": int(is_anom or (pv < 0.12)), "y_true_anomaly": is_anom,
            })
            idx += 1
    return pd.DataFrame(rows)


CLEAN_FIXTURE_BUILDERS = {
    ModelFamily.OVERTAKING_MULTI_HORIZON.value: make_clean_overtaking_multi_horizon,
    ModelFamily.COMPETING_RISKS_ATTACK_DEFENCE.value: make_clean_competing_risks,
    ModelFamily.NEXT_LAP_TIME.value: make_clean_next_lap_time,
    ModelFamily.TYRE_DEGRADATION_AND_CLIFF.value: make_clean_tyre_degradation_and_cliff,
    ModelFamily.OPPONENT_PIT_STOP.value: make_clean_opponent_pit_stop,
    ModelFamily.RACE_STRATEGY_SIMULATION.value: make_clean_race_strategy_simulation,
    ModelFamily.DRIVER_CONSTRUCTOR_SEPARATION.value: make_clean_driver_constructor_separation,
    ModelFamily.CHAMPIONSHIP_FORECASTING.value: make_clean_championship_forecasting,
    ModelFamily.REGULATION_ERA_TRANSFER.value: make_clean_regulation_era_transfer,
    ModelFamily.ANOMALY_AND_DISCOVERY.value: make_clean_anomaly_and_discovery,
}


def build_12_defect_injection_scenarios() -> list[dict[str, Any]]:
    scenarios: list[dict[str, Any]] = []
    p_cols = ["p_next_corner", "p_next_sector", "p_next_lap", "p_next_3_laps"]

    # 1. Future leakage
    df1 = make_clean_overtaking_multi_horizon(); df1["future_pit_lap"] = 22
    df1.loc[0, "feature_computed_at_ts"] = df1.loc[0, "forecast_ts_s"] + 12.0
    scenarios.append({"name": "DEFECT_01_FUTURE_LEAKAGE", "family": ModelFamily.OVERTAKING_MULTI_HORIZON.value, "df": df1, "metadata": {"feature_cols": ["signal_x", "future_pit_lap"]}, "expected_defect_category": "future_information_leakage"})

    # 2. Holdout contamination
    df2 = make_clean_overtaking_multi_horizon()
    scenarios.append({"name": "DEFECT_02_HOLDOUT_CONTAMINATION", "family": ModelFamily.OVERTAKING_MULTI_HORIZON.value, "df": df2, "metadata": {"train_races": [str(df2["race_id"].iloc[0]), "2023_R01"]}, "expected_defect_category": "holdout_contamination"})

    # 3. Survivorship bias
    df3 = make_clean_overtaking_multi_horizon(n_races=10); df3["is_dnf"] = 0
    scenarios.append({"name": "DEFECT_03_SURVIVORSHIP_BIAS", "family": ModelFamily.OVERTAKING_MULTI_HORIZON.value, "df": df3, "metadata": {"filter_tags": ["completed_race_finishers_only"]}, "expected_defect_category": "survivorship_bias"})

    # 4. Future-conditioned selection
    df4 = make_clean_overtaking_multi_horizon()
    df4["included_post_hoc"] = np.where(df4["y_next_3_laps"] == 1, 1, np.where(np.arange(len(df4)) % 3 == 0, 1, 0))
    scenarios.append({"name": "DEFECT_04_FUTURE_CONDITIONED_SELECTION", "family": ModelFamily.OVERTAKING_MULTI_HORIZON.value, "df": df4, "metadata": {"filter_tags": ["min_future_encounter_duration"], "selection_indicator_col": "included_post_hoc"}, "expected_defect_category": "future_conditioned_selection"})

    # 5. Incorrect censoring
    df5 = make_clean_competing_risks(); df5.loc[0, "event_cause"] = "UNKNOWN_SILENT_COERCION"
    scenarios.append({"name": "DEFECT_05_INCORRECT_CENSORING", "family": ModelFamily.COMPETING_RISKS_ATTACK_DEFENCE.value, "df": df5, "metadata": {"used_ipcw": False, "dropped_censored_rows": True}, "expected_defect_category": "incorrect_censoring"})

    # 6. Single-circuit overfitting
    df6 = make_clean_overtaking_multi_horizon(n_races=10)
    df6.loc[df6["race_chronological_order"] <= 3, "circuit_id"] = "BAH"
    bah = df6["circuit_id"] == "BAH"; rng6 = np.random.default_rng(606)
    for h in ("next_corner", "next_sector", "next_lap", "next_3_laps"):
        df6.loc[bah, f"p_{h}"] = np.where(df6.loc[bah, f"y_{h}"] == 1, 0.96, 0.04)
        df6.loc[~bah, f"p_{h}"] = np.clip(df6.loc[~bah, f"base_p_{h}"] + rng6.normal(0.0, 0.09, int(np.sum(~bah))), 0.03, 0.97)
    df6[p_cols] = np.maximum.accumulate(df6[p_cols].values, axis=1)
    scenarios.append({"name": "DEFECT_06_SINGLE_CIRCUIT_OVERFIT", "family": ModelFamily.OVERTAKING_MULTI_HORIZON.value, "df": df6, "metadata": {}, "expected_defect_category": "group_overfitting"})

    # 7. Misleading confidence intervals (severe undercoverage ~35% -> CRITICAL!)
    df7 = make_clean_next_lap_time()
    df7["pi90_low_s"] = df7["pred_lap_time_s"] - 0.05; df7["pi90_high_s"] = df7["pred_lap_time_s"] + 0.05
    scenarios.append({"name": "DEFECT_07_MISLEADING_INTERVALS", "family": ModelFamily.NEXT_LAP_TIME.value, "df": df7, "metadata": {}, "expected_defect_category": "misleading_confidence_interval"})

    # 8. Probability miscalibration
    df8 = make_clean_opponent_pit_stop()
    df8["p_pit"] = np.where(df8["p_pit"] >= 0.15, 0.995, 0.005); df8.loc[df8["laps_remaining"] <= 1, "p_pit"] = 0.0
    scenarios.append({"name": "DEFECT_08_PROBABILITY_MISCALIBRATION", "family": ModelFamily.OPPONENT_PIT_STOP.value, "df": df8, "metadata": {}, "expected_defect_category": "probability_calibration"})

    # 9. False statistical discoveries
    df9 = make_clean_anomaly_and_discovery(); df9["flagged_model"] = (df9["p_value"] < 0.25).astype(int)
    scenarios.append({"name": "DEFECT_09_FALSE_STATISTICAL_DISCOVERIES", "family": ModelFamily.ANOMALY_AND_DISCOVERY.value, "df": df9, "metadata": {"used_multiple_testing_correction": False, "used_confirmation_split": False}, "expected_defect_category": "false_statistical_discoveries"})

    # 10. Regulation-era deterioration (significant post-2026 collapse on >=3 races)
    df10 = make_clean_overtaking_multi_horizon(n_races=10)
    post26 = df10["season"] >= 2026
    for h in ("next_corner", "next_sector", "next_lap", "next_3_laps"):
        df10.loc[post26, f"p_{h}"] = np.clip(1.0 - df10.loc[post26, f"p_{h}"], 0.05, 0.95)
    df10[p_cols] = np.maximum.accumulate(df10[p_cols].values, axis=1)
    scenarios.append({"name": "DEFECT_10_REGULATION_ERA_DETERIORATION", "family": ModelFamily.OVERTAKING_MULTI_HORIZON.value, "df": df10, "metadata": {"previously_operationally_validated": True}, "expected_defect_category": "regulation_era_deterioration"})

    # 11. Missing telemetry & unreliable observations without abstention
    df11 = make_clean_overtaking_multi_horizon()
    df11.loc[:25, "telemetry_completeness"] = 0.40; df11.loc[:25, "abstained"] = 0; df11.loc[:20, "p_next_lap"] = np.nan
    scenarios.append({"name": "DEFECT_11_MISSING_TELEMETRY_NO_ABSTENTION", "family": ModelFamily.OVERTAKING_MULTI_HORIZON.value, "df": df11, "metadata": {}, "expected_defect_category": "unreliable_observations_no_abstention"})

    # 12. Sophisticated model underperforms strong simple baseline
    df12 = make_clean_next_lap_time(); rng12 = np.random.default_rng(1212)
    df12["pred_lap_time_s"] = df12["y_lap_time_s"] + rng12.normal(0.0, 0.55, len(df12))
    df12["pi90_low_s"] = df12["pred_lap_time_s"] - 0.90; df12["pi90_high_s"] = df12["pred_lap_time_s"] + 0.90
    scenarios.append({"name": "DEFECT_12_UNDERPERFORMS_SIMPLE_BASELINE", "family": ModelFamily.NEXT_LAP_TIME.value, "df": df12, "metadata": {}, "expected_defect_category": "underperforms_simple_baseline"})

    return scenarios
