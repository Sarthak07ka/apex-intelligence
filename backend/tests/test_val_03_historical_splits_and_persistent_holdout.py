from __future__ import annotations
import json, subprocess, sys, tempfile, unittest
from pathlib import Path
import numpy as np
import pandas as pd
from apex.validation.historical_splits import (
    HoldoutIsolationLedger, build_leave_one_circuit_out_splits,
    build_regulation_era_transfer_split, build_rolling_origin_splits,
    compute_holdout_signature, derive_dataset_metadata, verify_split_isolation,
)
from apex.validation.model_evaluators import validate_model_predictions
from apex.validation.schemas import DataProvenance, ModelFamily, PromotionState
from apex.validation.synthetic_fixtures import make_clean_overtaking_multi_horizon


class TestVal03HistoricalSplitsAndPersistentHoldout(unittest.TestCase):
    def test_01_dataset_derived_metadata_has_no_hardcoded_calendar_and_splits_are_isolated(self):
        """Review Finding #1: All race/season/circuit counts derived strictly from supplied dataset."""
        df = make_clean_overtaking_multi_horizon(n_races=16, rows_per_race=20, seed=77)
        meta = derive_dataset_metadata(df, era_boundary_season=2026)
        self.assertEqual(meta["metadata_source"], "DERIVED_FROM_SUPPLIED_DATASET")
        self.assertEqual(meta["total_unique_races"], 16)
        self.assertEqual(sum(v["observed_races"] for v in meta["seasons"].values()), 16)

        # Rolling-origin splits strictly isolated & chronological
        ro = build_rolling_origin_splits(df, min_train_races=6, cal_races=2, test_races=4, step_races=2)
        self.assertGreaterEqual(len(ro), 3)
        for sp in ro:
            v = verify_split_isolation(df, sp, require_chronological=True)
            self.assertTrue(v["passed"], f"Rolling split failed isolation: {v}")

        # Leave-one-circuit-out splits strictly isolated
        loco = build_leave_one_circuit_out_splits(df)
        self.assertGreaterEqual(len(loco), 5)
        for sp in loco:
            v = verify_split_isolation(df, sp, require_chronological=False)
            self.assertTrue(v["passed"])

        # 4-way regulation-era transfer split strictly disjoint
        era = build_regulation_era_transfer_split(df, source_seasons=(2024, 2025), target_season=2026)
        sets = [set(era[k].tolist()) for k in ("source_train_idx", "target_train_idx", "target_cal_idx", "target_holdout_idx")]
        for i in range(len(sets)):
            for j in range(i + 1, len(sets)):
                self.assertEqual(len(sets[i] & sets[j]), 0)

    def test_02_persistent_holdout_protection_across_restarts_shuffling_renaming_and_subsets(self):
        """Review Finding #4: Prove holdout ledger persists across separate Python subprocesses,
        row-shuffled DataFrames, renamed CSV files, AND overlapping race subsets!"""
        df = make_clean_overtaking_multi_horizon(n_races=8, rows_per_race=20, seed=91)
        cli_script = str(Path(__file__).resolve().parents[1] / "scripts/apex_validate.py")

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            ledger_db = str(td_p / "holdout.db")
            out_dir = str(td_p / "out")

            # Touch 1 (Subprocess 1): original file name & order
            csv1 = td_p / "holdout_alpha.csv"
            df.to_csv(csv1, index=False)
            p1 = subprocess.run([sys.executable, cli_script, "validate", "--family", "overtaking_multi_horizon", "--input-csv", str(csv1), "--model-id", "m1", "--model-version", "v1", "--provenance", "SYNTHETIC_TEST_FIXTURE", "--out-dir", out_dir, "--holdout-ledger-db", ledger_db], capture_output=True, text=True)
            self.assertEqual(p1.returncode, 0, p1.stderr)
            self.assertEqual(json.loads(p1.stdout)["recommended_state"], "RESEARCH_ONLY")

            # Touch 2 (Subprocess 2): ROW-SHUFFLED DataFrame AND RENAMED file!
            csv2 = td_p / "completely_renamed_copy.csv"
            df.sample(frac=1.0, random_state=999).to_csv(csv2, index=False)
            self.assertEqual(compute_holdout_signature(df, np.arange(len(df))), compute_holdout_signature(pd.read_csv(csv2), np.arange(len(df))))
            p2 = subprocess.run([sys.executable, cli_script, "validate", "--family", "overtaking_multi_horizon", "--input-csv", str(csv2), "--model-id", "m1", "--model-version", "v2", "--provenance", "SYNTHETIC_TEST_FIXTURE", "--out-dir", out_dir, "--holdout-ledger-db", ledger_db], capture_output=True, text=True)
            self.assertEqual(p2.returncode, 0, p2.stderr)

            # Touch 3 (Subprocess 3): OVERLAPPING RACE SUBSET (6 of 8 races -> different exact hash, >=75% race overlap!)
            subset_races = sorted(df["race_id"].unique())[:6]
            csv3 = td_p / "subset_six_races.csv"
            df[df["race_id"].isin(subset_races)].to_csv(csv3, index=False)
            p3 = subprocess.run([sys.executable, cli_script, "validate", "--family", "overtaking_multi_horizon", "--input-csv", str(csv3), "--model-id", "m1", "--model-version", "v3", "--provenance", "SYNTHETIC_TEST_FIXTURE", "--out-dir", out_dir, "--holdout-ledger-db", ledger_db], capture_output=True, text=True)
            self.assertEqual(p3.returncode, 0, p3.stderr)

            # Touch 4 (Subprocess 4): Another overlapping subset (5 of those races) -> MUST exceed max_allowed_touches=3 and FAIL_VALIDATION!
            csv4 = td_p / "subset_five_races_sneaky.csv"
            df[df["race_id"].isin(subset_races[:5])].to_csv(csv4, index=False)
            p4 = subprocess.run([sys.executable, cli_script, "validate", "--family", "overtaking_multi_horizon", "--input-csv", str(csv4), "--model-id", "m1", "--model-version", "v4", "--provenance", "SYNTHETIC_TEST_FIXTURE", "--out-dir", out_dir, "--holdout-ledger-db", ledger_db], capture_output=True, text=True)
            self.assertEqual(p4.returncode, 0, p4.stderr)
            r4 = json.loads(p4.stdout)
            self.assertEqual(r4["recommended_state"], PromotionState.FAILED_VALIDATION.value)
            rep4 = json.loads(Path(r4["report_files"]["json_path"]).read_text(encoding="utf-8"))
            self.assertTrue(any(d["defect_id"] == "ADV-02D" for d in rep4["defects"]))
