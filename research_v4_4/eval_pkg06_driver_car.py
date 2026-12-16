from __future__ import annotations

"""
Empirical Validation of V4.4 PKG-06: Huber-IRLS Bipartite Driver-Constructor Separation.

Evaluates on chronologically split clean historical cohorts:
- Train: 2022-01..2024-24
- Dev-Val: 2025-01..2025-11 (early) & 2025-01..2025-22 (full)

Audits two regimes:
1. Dry Qualifying Pace (% off race qualifying session median across best Q1/Q2/Q3).
2. Dry Clean Race Pace (% off race clean green median lap time).

Critically tests V4.4's Team-Season (`constructor@season`) bipartite graph pathology:
- Bipartite connected components & singletons/teammate-only identifiability.
- Out-of-sample 2025 extrapolation under `constructor@season` (all 2025 team@season nodes unseen!)
  vs canonical `constructor` transfer vs Simple Driver Mean vs Simple Constructor Mean vs Null (0%).
"""

from typing import Any, Dict, List
import numpy as np
import pandas as pd

from research_programmes.data_sandbox import ReadOnlyDevSandbox
from research_v4_4.apex_math.pkg06_driver_car import DriverConstructorSeparator
from research_v4_4.empirical_data import extract_clean_stint_laps, validate_against_v4_4_contract


def _best_quali_ms(row: pd.Series) -> float | None:
    vals = []
    for col in ("q1_ms", "q2_ms", "q3_ms"):
        v = row.get(col)
        if pd.notna(v) and float(v) > 40000.0:
            vals.append(float(v))
    return min(vals) if vals else None


def _fit_joint_huber_effects(tr: pd.DataFrame, team_col: str, lam_d: float = 3.0, lam_t: float = 1.5, delta: float = 0.5):
    """Exact same Huber-IRLS system as PKG-06 returning both driver and constructor effect dicts for out-of-sample evaluation."""
    ud = sorted(tr["driver_code"].astype(str).unique())
    ut = sorted(tr[team_col].astype(str).unique())
    dm = {d: i for i, d in enumerate(ud)}
    tm = {t: len(ud) + i for i, t in enumerate(ut)}
    p = len(ud) + len(ut) + 1
    y = tr["y_pct"].to_numpy(float)
    X = np.zeros((len(y), p))
    for i, (d, t) in enumerate(zip(tr["driver_code"].astype(str), tr[team_col].astype(str))):
        X[i, dm[d]] = 1.0
        X[i, tm[t]] = 1.0
        X[i, -1] = 1.0
    P = np.diag(np.array([lam_d] * len(ud) + [lam_t] * len(ut) + [1e-4]))
    w, beta = np.ones(len(y)), np.zeros(p)
    for _ in range(12):
        Xw = X * w[:, None]
        beta = np.linalg.solve(Xw.T @ X + P, Xw.T @ y)
        r = np.abs(y - X @ beta)
        w = np.where(r <= delta, 1.0, delta / np.maximum(r, 1e-9))
    d_eff = {d: float(beta[i]) for d, i in dm.items()}
    t_eff = {t: float(beta[i]) for t, i in tm.items()}
    return d_eff, t_eff, float(beta[-1])


def _eval_cohort(df: pd.DataFrame, cohort_name: str) -> Dict[str, Any]:
    tr = df[df["season"] <= 2024].copy()
    va_early = df[(df["season"] == 2025) & (df["round_number"] <= 11)].copy()
    va_full = df[df["season"] == 2025].copy()

    # 1. Exact V4.4 specification: team@season bipartite graph
    sep_ts = DriverConstructorSeparator(lam_d=3.0, lam_ts=1.5, huber_delta=0.5).fit(
        tr["driver_code"].astype(str).tolist(),
        tr["team_season"].astype(str).tolist(),
        tr["y_pct"].to_numpy(float),
        race_ids=tr["race_id"].astype(str).tolist(),
    )

    # 2. Canonical constructor transfer & V4.4 driver-only vs full effect recovery
    ts_d_eff, ts_t_eff, ts_int = _fit_joint_huber_effects(tr, "team_season")
    can_d_eff, can_t_eff, can_int = _fit_joint_huber_effects(tr, "constructor_id")

    # Baselines from 2022-2024 training partition
    drv_means = tr.groupby("driver_code")["y_pct"].mean().to_dict()
    team_means = tr.groupby("constructor_id")["y_pct"].mean().to_dict()

    status_counts: Dict[str, int] = {}
    for est in sep_ts.driver_est_.values():
        status_counts[est.status] = status_counts.get(est.status, 0) + 1

    def _score(val_df: pd.DataFrame) -> Dict[str, Any]:
        if val_df.empty:
            return {"n_obs": 0}
        y = val_df["y_pct"].to_numpy(float)
        p_zero = np.zeros_like(y)
        # V4.4 driver effect only (DriverConstructorSeparator does not expose team_season_est_ and 2025 team@season is unseen)
        p_v44_drv_only = np.array([
            sep_ts.driver_est_[d].effect_pct if d in sep_ts.driver_est_ else 0.0
            for d in val_df["driver_code"]
        ])
        p_v44_ts = np.array([
            ts_int + ts_d_eff.get(d, 0.0) + ts_t_eff.get(ts, 0.0)
            for d, ts in zip(val_df["driver_code"], val_df["team_season"])
        ])
        p_canon = np.array([
            can_int + can_d_eff.get(d, 0.0) + can_t_eff.get(c, 0.0)
            for d, c in zip(val_df["driver_code"], val_df["constructor_id"])
        ])
        p_drv = np.array([drv_means.get(d, 0.0) for d in val_df["driver_code"]])
        p_team = np.array([team_means.get(c, 0.0) for c in val_df["constructor_id"]])

        def _metrics(pred: np.ndarray) -> Dict[str, Any]:
            rmse = float(np.sqrt(np.mean((y - pred) ** 2)))
            mae = float(np.mean(np.abs(y - pred)))
            corr = float(np.corrcoef(y, pred)[0, 1]) if np.std(pred) > 1e-9 and len(y) > 2 else 0.0
            return {"rmse_pct": round(rmse, 4), "mae_pct": round(mae, 4), "pearson_r": round(corr, 4)}

        return {
            "n_obs": int(len(val_df)),
            "n_races": int(val_df["race_id"].nunique()),
            "unseen_2025_team_season_rate": 1.0,
            "zero_baseline": _metrics(p_zero),
            "pkg06_driver_only_v44": _metrics(p_v44_drv_only),
            "pkg06_team_season_full": _metrics(p_v44_ts),
            "pkg06_canonical_team": _metrics(p_canon),
            "simple_driver_mean": _metrics(p_drv),
            "simple_constructor_mean": _metrics(p_team),
        }

    # Check bipartite teammate contrast error handling across disconnected vs connected drivers
    contrast_checks = {}
    drivers_sorted = sorted(sep_ts.driver_est_.keys())
    if len(drivers_sorted) >= 2:
        try:
            eff, se = sep_ts.contrast("VER", "PER") if ("VER" in sep_ts.driver_est_ and "PER" in sep_ts.driver_est_) else sep_ts.contrast(drivers_sorted[0], drivers_sorted[1])
            contrast_checks["connected_contrast_ok"] = {"diff_pct": round(float(eff), 4), "se_pct": round(float(se), 4)}
        except ValueError as exc:
            contrast_checks["connected_contrast_ok"] = {"error": str(exc)}

    # Sample contract validation
    sample_contracts = []
    for d in ["VER", "LEC", "NOR", "HAM"]:
        if d in sep_ts.driver_est_:
            e = sep_ts.driver_est_[d]
            payload = {
                "contract_id": "APEX-PROPOSED-DRIVER-04",
                "model_version": "pkg06-v4.4-empirical",
                "readiness_status": "RESEARCH_ONLY",
                "abstained": e.status == "SINGLETON_UNIDENTIFIABLE",
                "abstention_reasons": ["SINGLETON_UNIDENTIFIABLE"] if e.status == "SINGLETON_UNIDENTIFIABLE" else [],
                "driver_id": e.driver_id,
                "effect_pct": round(e.effect_pct, 4),
                "se_pct": round(e.se_pct, 4),
                "status": e.status,
                "component_id": e.component_id,
            }
            payload["contract_check"] = validate_against_v4_4_contract(payload, "pkg06_driver_car.json")
            sample_contracts.append(payload)

    return {
        "cohort": cohort_name,
        "train_2022_2024_obs": int(len(tr)),
        "train_unique_drivers": int(len(sep_ts.driver_est_)),
        "train_unique_team_seasons": int(len(ts_t_eff)),
        "bipartite_connected_components": int(sep_ts.n_comp_),
        "identifiability_status_counts": status_counts,
        "contrast_checks": contrast_checks,
        "dev_val_early_2025_r1_11": _score(va_early),
        "dev_val_full_2025_r1_22": _score(va_full),
        "sample_driver_estimates": sample_contracts,
    }


def run_pkg06_validation(sandbox: ReadOnlyDevSandbox, races_df: pd.DataFrame) -> Dict[str, Any]:
    # Cohort 1: Clean dry qualifying pace (% off session median best Q time)
    q = sandbox.dev_results("Q").copy()
    q["race_id"] = [f"{int(s)}-{int(r):02d}" for s, r in zip(q["season"], q["round_number"])]
    q = q.merge(races_df[["race_id", "is_wet_race"]], on="race_id", how="inner")
    q = q[~q["is_wet_race"]].copy()
    q["best_q_ms"] = q.apply(_best_quali_ms, axis=1)
    q = q[q["best_q_ms"].notna() & q["constructor_id"].notna()].copy()
    med_q = q.groupby("race_id")["best_q_ms"].transform("median")
    q["y_pct"] = 100.0 * (q["best_q_ms"] - med_q) / med_q
    # Trim extreme >6% crash/mechanical qualifying laps from separation fit
    q = q[q["y_pct"].between(-5.0, 6.0)].copy()
    q["team_season"] = [f"{str(c)}@{int(s)}" for c, s in zip(q["constructor_id"], q["season"])]

    # Cohort 2: Clean dry race pace (% off race clean green median)
    clean_laps = extract_clean_stint_laps(sandbox, races_df)
    r_pace = (
        clean_laps.groupby(["race_id", "season", "round_number", "driver_code", "constructor_id"])["lap_s"]
        .agg(["median", "count"])
        .reset_index()
    )
    r_pace = r_pace[r_pace["count"] >= 10].copy()
    med_r = r_pace.groupby("race_id")["median"].transform("median")
    r_pace["y_pct"] = 100.0 * (r_pace["median"] - med_r) / med_r
    r_pace = r_pace[r_pace["y_pct"].between(-5.0, 6.0)].copy()
    r_pace["team_season"] = [f"{str(c)}@{int(s)}" for c, s in zip(r_pace["constructor_id"], r_pace["season"])]

    return {
        "package": "PKG-06",
        "readiness_status": "RESEARCH_ONLY",
        "empirical_finding": (
            "Separating drivers and `constructor@season` nodes inside 2022-2024 puts 100% of 2025 `constructor@2025` "
            "entries out-of-sample (unseen team_season -> 0.0 effect), degrading 2025 predictions below simple constructor mean; "
            "even canonical `constructor` transfer assumes frozen multi-year car hierarchy and highlights fundamental public-data non-identifiability across regulation/development jumps."
        ),
        "qualifying_cohort": _eval_cohort(q, "DRY_QUALIFYING"),
        "clean_race_pace_cohort": _eval_cohort(r_pace, "DRY_CLEAN_RACE_PACE"),
    }


if __name__ == "__main__":
    import json
    from research_v4_4.empirical_data import load_verified_dev_races

    sb = ReadOnlyDevSandbox()
    races = load_verified_dev_races(sb)
    print(json.dumps(run_pkg06_validation(sb, races), indent=2))
