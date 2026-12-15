from __future__ import annotations
import unittest
from apex.validation.model_evaluators import validate_model_predictions
from apex.validation.schemas import (
    ACCEPTANCE_CRITERIA, FROZEN_CRITERIA_SHA256, DataProvenance,
    ModelFamily, PromotionState, export_json_schemas,
)
from apex.validation.synthetic_fixtures import CLEAN_FIXTURE_BUILDERS


class TestVal01EvaluatorsAndFrozenCriteria(unittest.TestCase):
    def test_01_all_10_clean_synthetic_model_families_pass_gates_and_cap_at_research_only(self):
        self.assertEqual(len(CLEAN_FIXTURE_BUILDERS), 10)
        for fam, builder in CLEAN_FIXTURE_BUILDERS.items():
            df = builder()
            rep = validate_model_predictions(
                fam, df, model_id=f"clean_{fam}", model_version="1.0",
                provenance=DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
            )
            self.assertEqual(rep.defects, [], f"Clean fixture {fam} had unexpected defects: {rep.defects}")
            self.assertTrue(all(g["passed"] for g in rep.gate_checks), f"Clean fixture {fam} failed gate: {rep.gate_checks}")
            # Synthetic provenance MUST NEVER be promoted to OPERATIONALLY_VALIDATED!
            self.assertEqual(rep.recommended_state, PromotionState.RESEARCH_ONLY.value)
            self.assertEqual(rep.criteria_sha256, FROZEN_CRITERIA_SHA256)

    def test_02_frozen_criteria_tamper_fails_closed(self):
        df = CLEAN_FIXTURE_BUILDERS[ModelFamily.NEXT_LAP_TIME.value]()
        rep = validate_model_predictions(
            ModelFamily.NEXT_LAP_TIME.value, df, "tamper_test", "1.0",
            provenance=DataProvenance.SYNTHETIC_TEST_FIXTURE.value,
            metadata={"expected_criteria_sha256": "0" * 64},
        )
        self.assertEqual(rep.recommended_state, PromotionState.FAILED_VALIDATION.value)
        self.assertTrue(any(d["defect_id"] == "CRIT-TAMPER" for d in rep.defects))

    def test_03_schema_export_covers_all_10_families_and_output_contract(self):
        sc = export_json_schemas()
        self.assertEqual(len(sc["input_schemas"]), 10)
        self.assertEqual(sc["frozen_criteria_sha256"], FROZEN_CRITERIA_SHA256)
        self.assertIn("criteria_sha256", sc["output_report_schema"]["required"])
        # Missing columns fail closed with SCHEMA-003
        bad_df = CLEAN_FIXTURE_BUILDERS[ModelFamily.OPPONENT_PIT_STOP.value]().drop(columns=["p_pit"])
        rep = validate_model_predictions(ModelFamily.OPPONENT_PIT_STOP.value, bad_df, "bad_schema", "1.0", DataProvenance.SYNTHETIC_TEST_FIXTURE.value)
        self.assertEqual(rep.recommended_state, PromotionState.FAILED_VALIDATION.value)
        self.assertTrue(any(d["defect_id"] == "SCHEMA-003" for d in rep.defects))
