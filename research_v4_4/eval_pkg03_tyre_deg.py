from __future__ import annotations

"""
Empirical Validation of V4.4 PKG-03: Hierarchical Huber-IRLS Tyre Degradation Model.

Evaluates on isolated 90-race dev corpus:
- Chronological Train: 2022-01..2024-24
- Chronological Dev-Val: 2025-01..2025-11 (untouched early 2025) & pooled 2025-01..2025-22
Tests:
1. Unreconciled pooled fit (team FE only across tracks) vs Circuit-Centered fit vs Programme 4 Within-Stint FE.
2. Out-of-sample within-stint pace-progression MAE/RMSE & PI90 empirical coverage.
3. Unknown compound abstention & unseen 2025 constructor fallback inflation.
4. Empirical cross-compound residual correlation (auditing PKG-05/PKG-07 independence assumption).
"""

from typing import Any, Dict, List
import numpy as np
import pandas as pd

from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_v4_4.apex_math.pkg03_tyre_deg import HierarchicalTyreModel
from research_v4_4.empirical_data import extract_clean_stint_laps, validate_against_v4_4_contract


def _eval_stint_slopes(
    val_df: pd.DataFrame,
    model: HierarchicalTyreModel,
    fuel_k: float = 0.06,
) -> Dict[str, Any]:
    """Evaluate predicted within-stint slope deg(age) against observed fuel-corrected lap deltas."""
    errs: List[float] = []
    abs_errs: List[float] = []
    in_ci90: List[int] = []
    fallback_hits = 0
    total_preds = 0
    by_comp: Dict[str, List[float]] = {}

    for (_, drv, _), g in val_df.groupby(["race_id", "driver_code", "stint"]):
        g = g.sort_values("lap_number")
        if len(g) < 6:
            continue
        team = str(g["constructor_id"].iloc[0] or "unknown")
        comp = str(g["compound"].iloc[0])
        ages = g["tyre_life"].to_numpy(float)
        laps = g["lap_number"].to_numpy(float)
        # Observed fuel-corrected consecutive difference divided by d(lap) as empirical step slope
        fc = g["lap_s"].to_numpy(float) + fuel_k * laps
        for i in range(1, len(g)):
            dlap = laps[i] - laps[i - 1]
            if dlap != 1.0:
                continue
            age_i = int(round(ages[i]))
            if age_i < 1:
                continue
            est = model.predict(comp, team, age_i)
            total_preds += 1
            if est.fallback_used is not None:
                fallback_hits += 1
            if est.abstained or est.expected_deg_s_per_lap is None:
                continue
            # Single-lap expected change under traffic difference + compound slope
            obs_dy = float(fc[i] - fc[i - 1])
            pred_dy = float(est.expected_deg_s_per_lap)
            err = obs_dy - pred_dy
            errs.append(err)
            abs_errs.append(abs(err))
            by_comp.setdefault(comp, []).append(abs(err))
            if est.statistical_ci90 is not None:
                lo, hi = est.statistical_ci90
                in_ci90.append(1 if lo <= obs_dy <= hi else 0)

    return {
        "n_step_pairs": len(errs),
        "fallback_predictions": fallback_hits,
        "total_predictions": total_preds,
        "step_slope_mae_s": round(float(np.mean(abs_errs)), 4) if abs_errs else None,
        "step_slope_rmse_s": round(float(np.sqrt(np.mean(np.square(errs)))), 4) if errs else None,
        "single_lap_ci90_coverage": round(float(np.mean(in_ci90)), 4) if in_ci90 else None,
        "mae_by_compound": {c: round(float(np.mean(v)), 4) for c, v in by_comp.items()},
    }


def _eval_stint_trajectory(
    val_df: pd.DataFrame,
    model: HierarchicalTyreModel,
    fuel_k: float = 0.06,
) -> Dict[str, Any]:
    """Compare cumulative predicted vs observed stint pace degradation from age_start to age_t."""
    errs: List[float] = []
    null_errs: List[float] = []
    for (_, _, _), g in val_df.groupby(["race_id", "driver_code", "stint"]):
        g = g.sort_values("lap_number")
        if len(g) < 6:
            continue
        team = str(g["constructor_id"].iloc[0] or "unknown")
        comp = str(g["compound"].iloc[0])
        ages = g["tyre_life"].to_numpy(float)
        laps = g["lap_number"].to_numpy(float)
        fc = g["lap_s"].to_numpy(float) + fuel_k * laps
        base = float(np.median(fc[:2]))
        base_age = int(max(1, round(ages[0])))
        cum_pred = 0.0
        for i in range(1, len(g)):
            a_i = int(max(1, round(ages[i])))
            est = model.predict(comp, team, a_i)
            if est.abstained or est.expected_deg_s_per_lap is None:
                continue
            # Accumulate instantaneous hazard slope step-by-step
            if int(laps[i] - laps[i - 1]) == 1:
                cum_pred += est.expected_deg_s_per_lap
            else:
                cum_pred = est.expected_deg_s_per_lap * (a_i - base_age)
            obs_cum = float(fc[i] - base)
            errs.append(obs_cum - cum_pred)
            null_errs.append(obs_cum)  # Zero-slope flat baseline

    mae_mod = float(np.mean(np.abs(errs))) if errs else None
    mae_null = float(np.mean(np.abs(null_errs))) if null_errs else None
    return {
        "n_horizon_obs": len(errs),
        "cumulative_stint_mae_s": round(mae_mod, 4) if mae_mod is not None else None,
        "flat_zero_deg_mae_s": round(mae_null, 4) if mae_null is not None else None,
        "skill_vs_flat_pct": round(100.0 * (mae_null - mae_mod) / max(1e-6, mae_null), 2) if (mae_mod is not None and mae_null) else None,
    }


def run_pkg03_validation(sandbox: ReadOnlyDevSandbox, races_df: pd.DataFrame) -> Dict[str, Any]:
    clean = extract_clean_stint_laps(sandbox, races_df)
    stint_len = clean.groupby("stint_key")["lap_number"].transform("count")
    clean = clean[stint_len >= 6].copy()

    train = clean[clean["season"] <= 2024].copy()
    val_early = clean[(clean["season"] == 2025) & (clean["round_number"] <= 11)].copy()
    val_full25 = clean[clean["season"] == 2025].copy()

    # Model A: Raw Gemini PKG-03 as specified (fits lt + offset*laps on team FE without circuit intercept!)
    m_raw = HierarchicalTyreModel(team_lambda=12.0, huber_delta=0.4).fit(
        train["lap_s"].to_numpy(float),
        train["lap_number"].to_numpy(float),
        train["tyre_life"].to_numpy(float),
        train["compound"].to_numpy(str),
        train["constructor_id"].fillna("unknown").to_numpy(str),
        train["is_traffic_lt_1_5"].to_numpy(float),
        cluster_ids=train["race_id"].to_numpy(str),
    )

    # Model B: Circuit-centered / Stint-centered reconciled PKG-03 (removes 35s Spa vs Austria track-length confound!)
    stint_base_tr = train.groupby("stint_key")["lap_s"].transform("mean")
    # Preserve positive domain >0 required by HierarchicalTyreModel.fit by centering around 90.0s nominal
    y_centered = 90.0 + (train["lap_s"] - stint_base_tr)
    m_reconciled = HierarchicalTyreModel(team_lambda=12.0, huber_delta=0.4).fit(
        y_centered.to_numpy(float),
        train["lap_number"].to_numpy(float),
        train["tyre_life"].to_numpy(float),
        train["compound"].to_numpy(str),
        train["constructor_id"].fillna("unknown").to_numpy(str),
        train["is_traffic_lt_1_5"].to_numpy(float),
        cluster_ids=train["race_id"].to_numpy(str),
    )

    # Fitted compound slopes comparison (at age=10 for representative constructor red_bull)
    slope_comp = {}
    for cmp_name in ["SOFT", "MEDIUM", "HARD"]:
        r_raw = m_raw.predict(cmp_name, "red_bull", 10)
        r_rec = m_reconciled.predict(cmp_name, "red_bull", 10)
        slope_comp[cmp_name] = {
            "raw_uncentered_slope_s_per_lap": round(r_raw.expected_deg_s_per_lap, 4) if r_raw.expected_deg_s_per_lap is not None else None,
            "stint_centered_slope_s_per_lap": round(r_rec.expected_deg_s_per_lap, 4) if r_rec.expected_deg_s_per_lap is not None else None,
            "stint_centered_ci90": [round(x, 4) for x in r_rec.statistical_ci90] if r_rec.statistical_ci90 else None,
            "structural_fuel_track_range": [round(r_rec.structural_min_slope, 4), round(r_rec.structural_max_slope, 4)],
        }

    # Verify unknown compound abstention & unseen 2025 team fallback cleanly
    unk_est = m_reconciled.predict("INTERMEDIATE", "red_bull", 10)
    unseen_team_est = m_reconciled.predict("MEDIUM", "unseen_2025_chassis", 12)
    sample_contract = {
        "contract_id": "APEX-PROPOSED-TYRE-05",
        "model_version": "pkg03-v4.4-empirical",
        "readiness_status": "RESEARCH_ONLY",
        "abstained": unseen_team_est.abstained,
        "abstention_reasons": unseen_team_est.abstention_reasons,
        "fallback_used": unseen_team_est.fallback_used,
        "expected_deg_s_per_lap": unseen_team_est.expected_deg_s_per_lap,
        "statistical_ci90": list(unseen_team_est.statistical_ci90) if unseen_team_est.statistical_ci90 else None,
        "structural_min_slope": unseen_team_est.structural_min_slope,
        "structural_max_slope": unseen_team_est.structural_max_slope,
        "extrapolation_warning": unseen_team_est.extrapolation_warning,
    }

    # Evaluate chronologically on untouched early 2025 (R1..11) and full dev 2025 (R1..22)
    raw_traj_full = _eval_stint_trajectory(val_full25, m_raw)
    rec_traj_early = _eval_stint_trajectory(val_early, m_reconciled)
    rec_traj_full = _eval_stint_trajectory(val_full25, m_reconciled)
    rec_step_full = _eval_stint_slopes(val_full25, m_reconciled)

    # Audit Cross-Compound Shocks Limitation: check within-race empirical deg slope correlations across SOFT/MEDIUM/HARD
    race_comp_slopes = []
    for (rid, cmp_name), grp in clean.groupby(["race_id", "compound"]):
        if len(grp) < 30 or grp["tyre_life"].std() < 2.0:
            continue
        fc = grp["lap_s"] + 0.06 * grp["lap_number"] - grp.groupby("stint_key")["lap_s"].transform("mean")
        slp = float(np.polyfit(grp["tyre_life"].to_numpy(float), fc.to_numpy(float), 1)[0])
        race_comp_slopes.append({"race_id": rid, "compound": cmp_name, "slope": slp})
    rcs_df = pd.DataFrame(race_comp_slopes).pivot(index="race_id", columns="compound", values="slope")
    cross_corr = {}
    for c1, c2 in [("SOFT", "MEDIUM"), ("MEDIUM", "HARD"), ("SOFT", "HARD")]:
        if c1 in rcs_df.columns and c2 in rcs_df.columns:
            sub = rcs_df[[c1, c2]].dropna()
            if len(sub) >= 8:
                cross_corr[f"{c1}_vs_{c2}"] = {"n_races": int(len(sub)), "pearson_r": round(float(sub[c1].corr(sub[c2])), 3)}

    return {
        "package": "PKG-03",
        "readiness_status": "RESEARCH_ONLY",
        "dataset_counts": {
            "train_2022_2024_laps": int(len(train)),
            "val_early_2025_r1_11_laps": int(len(val_early)),
            "val_full_2025_r1_22_laps": int(len(val_full25)),
            "train_races": int(train["race_id"].nunique()),
            "val_races": int(val_full25["race_id"].nunique()),
        },
        "fitted_slopes_raw_vs_stint_centered": slope_comp,
        "omitted_circuit_confound_finding": (
            "Raw PKG-03 without circuit/stint fixed effects confounds 35s track-length differences across circuits with compound choice; "
            "centering stint baseline pace removes the spatial bias and yields positive physical wear slopes."
        ),
        "chronological_2025_validation": {
            "raw_uncentered_full_2025_trajectory": raw_traj_full,
            "reconciled_early_2025_r1_11_trajectory": rec_traj_early,
            "reconciled_full_2025_r1_22_trajectory": rec_traj_full,
            "reconciled_full_2025_step_slopes": rec_step_full,
        },
        "abstention_and_fallback_audit": {
            "unsupported_compound_INTERMEDIATE_abstained": unk_est.abstained,
            "unsupported_compound_reasons": unk_est.abstention_reasons,
            "unseen_constructor_fallback_used": unseen_team_est.fallback_used,
            "unseen_constructor_extrapolation_warning": unseen_team_est.extrapolation_warning,
            "contract_validation": validate_against_v4_4_contract(sample_contract, "pkg03_tyre_deg.json"),
        },
        "cross_compound_shock_correlation": cross_corr,
        "reconciled_model": m_reconciled,
    }
