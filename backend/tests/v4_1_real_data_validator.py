#!/usr/bin/env python3
"""Executable Real-Data Validation Runner for APEX V4.1 (Antigravity & Codex Integration).

Validates real observed 2022-2026 F1 CSV exports through V4.1 fail-closed statistical gates:
  1. M9 Chronological Race-Grouped Transfer Validation:
       PYTHONPATH=backend python3 tests/v4_1_real_data_validator.py --transfer-source-csv src_22_25.csv --transfer-target-csv tgt_26.csv
  2. M7 Corner Anomaly Null/Correlated/Race-Block Check:
       PYTHONPATH=backend python3 tests/v4_1_real_data_validator.py --corner-csv corners.csv
  3. Default (no CSVs): Runs standalone V4.1 mathematical sanity & null-calibration audit.
"""
from __future__ import annotations
import argparse, json, sys
from pathlib import Path
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from apex.research_v4.anomaly_discovery import AutomatedAnomalyDiscoveryEngine, exact_bernoulli_surprise_pvalues
from apex.research_v4.regulation_transfer import RegulationTransferLearner, chronological_race_grouped_split


def main() -> None:
    parser = argparse.ArgumentParser(description="APEX V4.1 Real-Data Validation Runner")
    parser.add_argument("--transfer-source-csv", default=None)
    parser.add_argument("--transfer-target-csv", default=None)
    parser.add_argument("--corner-csv", default=None)
    args = parser.parse_args()

    out: dict[str, object] = {}

    if args.transfer_source_csv and args.transfer_target_csv:
        src = pd.read_csv(args.transfer_source_csv)
        tgt = pd.read_csv(args.transfer_target_csv)
        fcols = [c for c in ["gap_s", "closing_rate_mps", "tyre_age_delta", "overtaking_aid_eligible", "traffic_ahead_flag"] if c in src.columns and c in tgt.columns]
        tr, cal, te = chronological_race_grouped_split(tgt["race_id"].values, tgt["race_chronological_order"].values)
        trl = RegulationTransferLearner()
        out["m9_real_data_transfer"] = trl.fit_and_benchmark(
            src[fcols].values, src["outcome_converted"].values,
            tgt.iloc[tr][fcols].values, tgt.iloc[tr]["outcome_converted"].values,
            tgt.iloc[cal][fcols].values, tgt.iloc[cal]["outcome_converted"].values,
            tgt.iloc[te][fcols].values, tgt.iloc[te]["outcome_converted"].values,
            feature_names=fcols,
            race_ids_train=tgt.iloc[tr]["race_id"].values,
            race_ids_cal=tgt.iloc[cal]["race_id"].values,
            race_ids_test=tgt.iloc[te]["race_id"].values,
            race_order_train=tgt.iloc[tr]["race_chronological_order"].values,
            race_order_cal=tgt.iloc[cal]["race_chronological_order"].values,
            race_order_test=tgt.iloc[te]["race_chronological_order"].values,
        )

    if args.corner_csv:
        cdf = pd.read_csv(args.corner_csv)
        num_cols = [c for c in cdf.columns if c not in ("record_id", "race_id")]
        eng = AutomatedAnomalyDiscoveryEngine(fdr_alpha=0.05, fdr_method="BY")
        out["m7_real_corner_anomalies"] = eng.detect_corner_anomalies(
            cdf[num_cols].values,
            cdf["record_id"].astype(str).tolist() if "record_id" in cdf.columns else [f"ROW_{i}" for i in range(len(cdf))],
            race_ids=cdf["race_id"].astype(str).tolist() if "race_id" in cdf.columns else None,
        )

    if not out:
        eng = AutomatedAnomalyDiscoveryEngine(fdr_alpha=0.05)
        out["m7_null_fdr_validation"] = eng.validate_fdr_null_calibration(n_reps=20, n=160, d=4, seed=42)
        p_grid = np.linspace(0.05, 0.95, 1000)
        rng = np.random.default_rng(7)
        y = (rng.random(1000) < p_grid).astype(int)
        pv = exact_bernoulli_surprise_pvalues(p_grid, y)
        out["m7_bernoulli_super_uniform_p05_rate"] = round(float(np.mean(pv <= 0.05)), 4)

    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()
