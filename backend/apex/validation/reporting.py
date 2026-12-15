"""Machine-Readable JSON & Human-Readable Markdown Scientific Validation Report Generator."""
from __future__ import annotations
import json
from pathlib import Path
from apex.validation.schemas import ModelValidationReport


def render_report_markdown(report: ModelValidationReport) -> str:
    d = report.to_dict()
    lines = [
        f"# APEX Independent Scientific Validation Report — `{d['model_id']}` (`{d['model_version']}`)",
        "",
        f"> **Provenance:** `{d['provenance']}` | **Criteria Spec:** `{d['criteria_spec_version']}` (`{d['criteria_sha256'][:12]}...`) | **Recommended State:** **`{d['recommended_state']}`**",
        "",
        "## Overview",
        f"- **Run ID:** `{d['run_id']}`",
        f"- **Model Family:** `{d['model_family']}`",
        f"- **Evaluated At (UTC):** `{d['evaluated_at_utc']}`",
        f"- **Sample Size / Race Clusters:** `{d['sample_size']}` rows across `{d['race_clusters']}` race clusters",
        f"- **Seasons Covered:** `{d['seasons_covered']}`",
        f"- **Promotion Rationale:** {d['promotion_rationale']}",
        "",
        "## Scientific Gate Checks",
        "| Gate | Passed | Observed | Threshold |",
        "| :--- | :--- | :--- | :--- |",
    ]
    for g in d["gate_checks"]:
        lines.append(f"| `{g['gate_name']}` | {'PASS' if g['passed'] else 'FAIL'} | `{g['observed_value']}` | `{g['threshold']}` |")

    lines.extend(["", "## Detected Scientific Defects"])
    if not d["defects"]:
        lines.append("None detected.")
    else:
        lines.extend(["| Defect ID | Category | Severity | Description |", "| :--- | :--- | :--- | :--- |"])
        for dfc in d["defects"]:
            lines.append(f"| `{dfc['defect_id']}` | `{dfc['category']}` | **{dfc['severity']}** | {dfc['message']} |")

    lines.extend([
        "",
        "## Metrics, Baseline Comparisons & Calibration",
        "```json",
        json.dumps({"metrics": d["metrics"], "baseline_comparisons": d["baseline_comparisons"], "calibration": d["calibration"], "invariants": d["invariants"]}, indent=2),
        "```",
        "",
        "## Limitations & Epistemic Caveats",
    ])
    for lim in d["limitations"]:
        lines.append(f"- {lim}")
    return "\n".join(lines) + "\n"


def save_validation_report(report: ModelValidationReport, out_dir: str | Path, prefix: str | None = None) -> dict[str, str]:
    out_p = Path(out_dir)
    out_p.mkdir(parents=True, exist_ok=True)
    stem = prefix or f"{report.model_family}_{report.model_id}_{report.run_id}"
    json_path = out_p / f"{stem}.json"
    md_path = out_p / f"{stem}.md"
    json_path.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
    md_path.write_text(render_report_markdown(report), encoding="utf-8")
    return {"json_path": str(json_path), "markdown_path": str(md_path)}


def render_suite_summary_markdown(title: str, reports: list[ModelValidationReport], provenance_note: str) -> str:
    lines = [
        f"# {title}",
        "",
        f"> **Provenance & Scientific Scope:** {provenance_note}",
        "",
        "| Model ID | Model Family | Provenance | Samples (Races) | Critical / High Defects | Recommended State |",
        "| :--- | :--- | :--- | :--- | :--- | :--- |",
    ]
    for r in reports:
        nc = sum(1 for x in r.defects if x["severity"] == "CRITICAL")
        nh = sum(1 for x in r.defects if x["severity"] == "HIGH")
        lines.append(f"| `{r.model_id}` | `{r.model_family}` | `{r.provenance}` | {r.sample_size} ({r.race_clusters}) | {nc} / {nh} | **`{r.recommended_state}`** |")
    return "\n".join(lines) + "\n"
