"""Standalone Reproducible CLI for the APEX Independent Scientific Validation Framework."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
import pandas as pd

from apex.validation.historical_splits import HoldoutIsolationLedger
from apex.validation.model_evaluators import EVALUATOR_DISPATCH, validate_model_predictions
from apex.validation.promotion_registry import ModelPromotionRegistry
from apex.validation.reporting import render_suite_summary_markdown, save_validation_report
from apex.validation.schemas import (
    CRITERIA_SPEC_VERSION, FROZEN_CRITERIA_SHA256, DataProvenance,
    export_json_schemas, serialize_acceptance_criteria,
)
from apex.validation.synthetic_fixtures import CLEAN_FIXTURE_BUILDERS, build_12_defect_injection_scenarios


def cmd_validate(args: argparse.Namespace) -> int:
    if args.provenance == DataProvenance.OBSERVED.value and (not args.holdout_ledger_db or not args.registry_db):
        raise SystemExit("Observed-data validation requires --holdout-ledger-db and --registry-db for persistent tracking")
    df = pd.read_csv(args.input_csv)
    meta = json.loads(Path(args.metadata_json).read_text(encoding="utf-8")) if args.metadata_json else {}
    ledger = HoldoutIsolationLedger(args.holdout_ledger_db) if args.holdout_ledger_db else None

    report = validate_model_predictions(
        model_family=args.family, df=df, model_id=args.model_id, model_version=args.model_version,
        provenance=args.provenance, metadata=meta, holdout_ledger=ledger,
    )
    reg_receipt = ModelPromotionRegistry(args.registry_db).register_report(report) if args.registry_db else None
    paths = save_validation_report(report, args.out_dir, prefix=f"{args.family}_{args.model_id}")
    print(json.dumps({
        "run_id": report.run_id, "model_family": report.model_family, "provenance": report.provenance,
        "criteria_spec_version": report.criteria_spec_version, "criteria_sha256": report.criteria_sha256,
        "recommended_state": report.recommended_state, "defects_count": len(report.defects),
        "registry_receipt": reg_receipt, "report_files": paths,
    }, indent=2))
    return 0


def cmd_demo_synthetic_audit(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    clean_reports = []
    for fam, builder in CLEAN_FIXTURE_BUILDERS.items():
        rep = validate_model_predictions(fam, builder(), f"synth_clean_{fam}", "v1_fixture", DataProvenance.SYNTHETIC_TEST_FIXTURE.value)
        clean_reports.append(rep)
        save_validation_report(rep, out_dir / "clean_fixtures", prefix=f"clean_{fam}")

    defect_reports, detection_audit = [], []
    for sc in build_12_defect_injection_scenarios():
        rep = validate_model_predictions(sc["family"], sc["df"], sc["name"].lower(), "v1_defect_injection", DataProvenance.SYNTHETIC_DEFECT_INJECTION.value, metadata=sc["metadata"])
        defect_reports.append(rep)
        cats = {d["category"] for d in rep.defects}
        detection_audit.append({"scenario": sc["name"], "expected_category": sc["expected_defect_category"], "detected_categories": sorted(cats), "target_defect_detected": sc["expected_defect_category"] in cats, "recommended_state": rep.recommended_state})
        save_validation_report(rep, out_dir / "defect_injections", prefix=sc["name"].lower())

    (out_dir / "SUMMARY_CLEAN_SYNTHETIC.md").write_text(render_suite_summary_markdown("APEX Validation Framework — 10-Family Clean Synthetic Verification Suite", clean_reports, "Executed strictly on SYNTHETIC_TEST_FIXTURE datasets. All clean fixtures are capped at RESEARCH_ONLY and NEVER promoted to OPERATIONALLY_VALIDATED."), encoding="utf-8")
    (out_dir / "SUMMARY_DEFECT_INJECTIONS.md").write_text(render_suite_summary_markdown("APEX Validation Framework — 12-Category Adversarial Defect-Injection Proof Suite", defect_reports, "Executed on SYNTHETIC_DEFECT_INJECTION fixtures with deliberately injected scientific flaws to prove fail-closed detection."), encoding="utf-8")
    summary_json = {
        "provenance": "SYNTHETIC_VERIFICATION_AND_DEFECT_INJECTION_ONLY",
        "criteria_spec_version": CRITERIA_SPEC_VERSION,
        "frozen_criteria_sha256": FROZEN_CRITERIA_SHA256,
        "clean_families_evaluated": len(clean_reports),
        "clean_zero_defects_all_10": all(len(r.defects) == 0 for r in clean_reports),
        "clean_all_capped_below_operational": all(r.recommended_state != "OPERATIONALLY_VALIDATED" for r in clean_reports),
        "defect_scenarios_evaluated": len(defect_reports),
        "all_12_defects_detected": all(x["target_defect_detected"] for x in detection_audit),
        "defect_detection_audit": detection_audit,
    }
    (out_dir / "DEMO_AUDIT_SUMMARY.json").write_text(json.dumps(summary_json, indent=2), encoding="utf-8")
    print(json.dumps(summary_json, indent=2))
    return 0 if summary_json["all_12_defects_detected"] else 1


def cmd_export_schemas(args: argparse.Namespace) -> int:
    out_dir = Path(args.out_dir); out_dir.mkdir(parents=True, exist_ok=True)
    schemas = export_json_schemas()
    (out_dir / "apex_validation_schemas.json").write_text(json.dumps(schemas, indent=2), encoding="utf-8")
    frozen = {"criteria_spec_version": CRITERIA_SPEC_VERSION, "frozen_criteria_sha256": FROZEN_CRITERIA_SHA256, "canonical_payload": json.loads(serialize_acceptance_criteria())}
    (out_dir / "FROZEN_ACCEPTANCE_CRITERIA_V1.json").write_text(json.dumps(frozen, indent=2), encoding="utf-8")
    print(f"Exported schemas and frozen criteria ({FROZEN_CRITERIA_SHA256[:16]}...) to {out_dir}")
    return 0


def cmd_registry_status(args: argparse.Namespace) -> int:
    print(json.dumps({"models": ModelPromotionRegistry(args.registry_db).list_latest_models()}, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="apex-validate", description="APEX Intelligence Independent Scientific Validation CLI")
    sub = p.add_subparsers(dest="command", required=True)
    pv = sub.add_parser("validate", help="Validate a real or synthetic model predictions CSV")
    pv.add_argument("--family", required=True, choices=sorted(EVALUATOR_DISPATCH))
    pv.add_argument("--input-csv", required=True)
    pv.add_argument("--model-id", required=True)
    pv.add_argument("--model-version", required=True)
    pv.add_argument("--provenance", default=DataProvenance.OBSERVED.value, choices=[x.value for x in DataProvenance])
    pv.add_argument("--out-dir", required=True)
    pv.add_argument("--metadata-json", default=None)
    pv.add_argument("--registry-db", default=None)
    pv.add_argument("--holdout-ledger-db", default=None)
    pv.set_defaults(func=cmd_validate)

    pdemo = sub.add_parser("demo-synthetic-audit", help="Run 10 clean synthetic verifications + 12 defect-injection proofs")
    pdemo.add_argument("--out-dir", required=True); pdemo.set_defaults(func=cmd_demo_synthetic_audit)

    ps = sub.add_parser("export-schemas", help="Export JSON schemas and frozen criteria lockfile")
    ps.add_argument("--out-dir", required=True); ps.set_defaults(func=cmd_export_schemas)

    pr = sub.add_parser("registry-status", help="Inspect latest promotion states in an append-only registry DB")
    pr.add_argument("--registry-db", required=True); pr.set_defaults(func=cmd_registry_status)
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
