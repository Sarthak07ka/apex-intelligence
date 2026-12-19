from __future__ import annotations
import sqlite3, tempfile, unittest
from pathlib import Path
import numpy as np
from apex.validation.model_evaluators import validate_model_predictions
from apex.validation.historical_splits import HoldoutIsolationLedger
from apex.validation.promotion_registry import ModelPromotionRegistry
from apex.validation.schemas import (
    DataProvenance, ModelFamily, PromotionState, build_observed_data_attestation,
)
from apex.validation.synthetic_fixtures import make_clean_next_lap_time


class TestVal04RegistryProvenanceAndCLI(unittest.TestCase):
    @staticmethod
    def _development_identities(df):
        order = df["race_chronological_order"]
        df["season"] = np.where(order <= 5, 2024, 2025)
        df["race_id"] = df["season"].astype(str) + "-" + order.astype(str).str.zfill(2)
        return df

    def _make_attested_observed_mock(self):
        """Build a clean table with realistic non-synthetic IDs and cryptographic SHA-256 attestation
        solely to test the OPERATIONALLY_VALIDATED -> SUSPENDED_DUE_TO_DETERIORATION registry state machine."""
        df = make_clean_next_lap_time(n_races=10, rows_per_race=30, seed=404).drop(columns=["provenance"])
        df = self._development_identities(df)
        att = build_observed_data_attestation(df, source_provider="OPENF1", extraction_timestamp_utc="2026-12-01T00:00:00Z", source_manifest_ref="test_harness_only")
        return df, att

    def test_01_provenance_spoofing_blocked_when_flipping_label_on_synthetic_fixture(self):
        """Review Finding #6: Passing provenance='OBSERVED' on a synthetic fixture MUST FAIL CLOSED!"""
        path = self.enterContext(tempfile.TemporaryDirectory())
        ledger = HoldoutIsolationLedger(Path(path) / "holdout.db")
        df_synth = self._development_identities(make_clean_next_lap_time())
        # Attempt 1: Simply flip provenance flag to OBSERVED with no attestation
        r1 = validate_model_predictions(ModelFamily.NEXT_LAP_TIME.value, df_synth, "spoof_1", "1.0", provenance=DataProvenance.OBSERVED.value, holdout_ledger=ledger)
        self.assertEqual(r1.recommended_state, PromotionState.FAILED_VALIDATION.value)
        self.assertNotEqual(r1.provenance, DataProvenance.OBSERVED.value)
        self.assertTrue(any(d["defect_id"] == "PROV-001" for d in r1.defects))
        self.assertTrue(any(d["defect_id"] == "PROV-003" for d in r1.defects))

        # Attempt 2: Strip embedded 'provenance' column and pass fake/wrong SHA-256 attestation -> blocked by PROV-006!
        df_stripped = df_synth.drop(columns=["provenance"])
        bad_att = build_observed_data_attestation(df_stripped, "OPENF1", "2026-12-01T00:00:00Z")
        bad_att["dataset_sha256"] = "a" * 64
        r2 = validate_model_predictions(ModelFamily.NEXT_LAP_TIME.value, df_stripped, "spoof_2", "1.0", provenance=DataProvenance.OBSERVED.value, metadata={"observed_data_attestation": bad_att}, holdout_ledger=ledger)
        self.assertEqual(r2.recommended_state, PromotionState.FAILED_VALIDATION.value)
        self.assertTrue(any(d["defect_id"] == "PROV-006" for d in r2.defects))

    def test_02_all_5_promotion_states_and_append_only_registry_immutability(self):
        df_obs, att = self._make_attested_observed_mock()
        with tempfile.TemporaryDirectory() as td:
            reg = ModelPromotionRegistry(Path(td) / "registry.db")
            ledger = HoldoutIsolationLedger(Path(td) / "holdout.db")

            # State 1: INSUFFICIENT_EVIDENCE (only 2 races < min 5)
            df_small = df_obs[df_obs["race_chronological_order"] <= 2].copy()
            att_small = build_observed_data_attestation(df_small, "OPENF1", "2026-12-01T00:00:00Z")
            r_ins = validate_model_predictions(ModelFamily.NEXT_LAP_TIME.value, df_small, "mod_small", "1.0", DataProvenance.OBSERVED.value, metadata={"observed_data_attestation": att_small}, holdout_ledger=ledger)
            self.assertEqual(r_ins.recommended_state, PromotionState.INSUFFICIENT_EVIDENCE.value)
            reg.register_report(r_ins)

            # State 2: RESEARCH_ONLY (clean synthetic fixture)
            r_res = validate_model_predictions(ModelFamily.NEXT_LAP_TIME.value, make_clean_next_lap_time(), "mod_synth", "1.0", DataProvenance.SYNTHETIC_TEST_FIXTURE.value)
            self.assertEqual(r_res.recommended_state, PromotionState.RESEARCH_ONLY.value)
            reg.register_report(r_res)

            # State 3: OPERATIONALLY_VALIDATED (attested OBSERVED, all gates pass, 0 defects)
            r_op = validate_model_predictions(ModelFamily.NEXT_LAP_TIME.value, df_obs, "mod_prod", "1.0", DataProvenance.OBSERVED.value, metadata={"observed_data_attestation": att}, holdout_ledger=ledger)
            self.assertEqual(r_op.recommended_state, PromotionState.OPERATIONALLY_VALIDATED.value, f"Expected OPERATIONAL: {r_op.defects} / {r_op.gate_checks}")
            reg.register_report(r_op)

            # State 4: SUSPENDED_DUE_TO_DETERIORATION at a mock development-era boundary.
            df_deg = df_obs.copy()
            post = df_deg["season"] >= 2025
            df_deg.loc[post, "pred_lap_time_s"] = df_deg.loc[post, "y_lap_time_s"] + 0.65
            att_deg = build_observed_data_attestation(df_deg, "OPENF1", "2026-12-10T00:00:00Z")
            r_deg = validate_model_predictions(ModelFamily.NEXT_LAP_TIME.value, df_deg, "mod_prod", "1.0", DataProvenance.OBSERVED.value, metadata={"observed_data_attestation": att_deg, "era_boundary_season": 2025}, holdout_ledger=ledger)
            rec_deg = reg.register_report(r_deg)
            self.assertEqual(rec_deg["new_state"], PromotionState.SUSPENDED_DUE_TO_DETERIORATION.value)
            self.assertEqual(reg.get_latest_state("mod_prod"), PromotionState.SUSPENDED_DUE_TO_DETERIORATION.value)

            # State 5: FAILED_VALIDATION (critical defect)
            df_bad = df_obs.copy(); df_bad["pi90_low_s"] = df_bad["pi90_high_s"] + 1.0
            df_bad["race_id"] = df_bad["season"].astype(str) + "-" + (df_bad["race_chronological_order"] + 10).astype(str)
            att_bad = build_observed_data_attestation(df_bad, "OPENF1", "2026-12-10T00:00:00Z")
            r_fail = validate_model_predictions(ModelFamily.NEXT_LAP_TIME.value, df_bad, "mod_broken", "1.0", DataProvenance.OBSERVED.value, metadata={"observed_data_attestation": att_bad}, holdout_ledger=ledger)
            self.assertEqual(r_fail.recommended_state, PromotionState.FAILED_VALIDATION.value)
            self.assertTrue(any(d["defect_id"] == "INV-M3-PI" for d in r_fail.defects))
            reg.register_report(r_fail)

            # Append-only trigger blocks UPDATE and DELETE
            with sqlite3.connect(str(reg.db_path)) as c:
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("UPDATE model_validation_registry SET promotion_state = 'OPERATIONALLY_VALIDATED'")
                with self.assertRaises(sqlite3.IntegrityError):
                    c.execute("DELETE FROM model_validation_registry")
