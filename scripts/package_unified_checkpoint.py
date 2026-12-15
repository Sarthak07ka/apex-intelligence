from __future__ import annotations

import hashlib
import json
import os
import pickle
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

EXCLUDE_DIRS = {
    ".venv",
    "node_modules",
    ".git",
    "__pycache__",
    ".pytest_cache",
    "dist",
    "raw",
    "fastf1_cache",
    "codex_snapshot",
}

EXCLUDE_EXTS = {".pyc", ".pyo", ".log"}


def sha256_file(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def should_exclude(rel: Path) -> bool:
    for part in rel.parts:
        if part in EXCLUDE_DIRS:
            return True
    if rel.name.startswith(".env") and rel.name != ".env.example":
        return True
    if rel.suffix in EXCLUDE_EXTS:
        return True
    if rel.suffix == ".zip":
        return True
    if rel.parts and rel.parts[0] == "data" and (
        rel.suffix in {".db", ".duckdb", ".parquet", ".sqlite"} or "wal" in rel.name or "tmp" in rel.name
    ):
        return True
    return False


def build_model_provenance_report() -> dict:
    models_dir = ROOT / "data" / "models"
    entries = []
    if models_dir.exists():
        for p in sorted(models_dir.glob("*.pkl")):
            with open(p, "rb") as f:
                obj = pickle.load(f)
            prov = obj.get("provenance", {}) if isinstance(obj, dict) else {}
            entries.append(
                {
                    "file": str(p.relative_to(ROOT)),
                    "bytes": p.stat().st_size,
                    "sha256": sha256_file(p),
                    "provenance": prov,
                }
            )
    return {"generated_at_utc": datetime.now(timezone.utc).isoformat(), "model_artifact_count": len(entries), "artifacts": entries}


def main() -> None:
    gates_path = ROOT / "registry" / "audit_readiness_gates.json"
    audit_ready = False
    gates_data = {}
    if gates_path.exists():
        gates_data = json.loads(gates_path.read_text(encoding="utf-8"))
        audit_ready = bool(gates_data.get("all_gates_passed", False))

    zip_name = (
        "APEX_UNIFIED_BACKEND_AUDIT_READY.zip"
        if audit_ready
        else "APEX_UNIFIED_BACKEND_INCOMPLETE_CHECKPOINT.zip"
    )
    out_zip = ROOT / zip_name

    sys.path.insert(0, str(ROOT / "backend"))
    from apex.api.main import app

    openapi_schema = app.openapi()
    prov_report = build_model_provenance_report()
    reg_dir = ROOT / "registry"
    reg_dir.mkdir(parents=True, exist_ok=True)
    (reg_dir / "model_provenance_report.json").write_text(json.dumps(prov_report, indent=2), encoding="utf-8")

    manifest = []
    for stale_name in ("APEX_UNIFIED_BACKEND_AUDIT_READY.zip", "APEX_UNIFIED_BACKEND_INCOMPLETE_CHECKPOINT.zip"):
        p = ROOT / stale_name
        if p.exists():
            p.unlink()

    with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, dirs, files in os.walk(ROOT):
            rel_root = Path(root).relative_to(ROOT)
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
            for fn in sorted(files):
                full_p = Path(root) / fn
                rel_p = rel_root / fn if rel_root != Path(".") else Path(fn)
                if should_exclude(rel_p):
                    continue
                zf.write(full_p, arcname=str(rel_p))
                manifest.append({"path": str(rel_p), "bytes": full_p.stat().st_size, "sha256": sha256_file(full_p)})

        openapi_bytes = json.dumps(openapi_schema, indent=2).encode("utf-8")
        zf.writestr("docs/openapi_contract.json", openapi_bytes)
        manifest.append(
            {
                "path": "docs/openapi_contract.json",
                "bytes": len(openapi_bytes),
                "sha256": hashlib.sha256(openapi_bytes).hexdigest(),
            }
        )

        manifest_bytes = json.dumps(
            {
                "archive_name": zip_name,
                "audit_ready": audit_ready,
                "gates": gates_data,
                "file_count": len(manifest),
                "files": manifest,
            },
            indent=2,
        ).encode("utf-8")
        zf.writestr("INTEGRITY_MANIFEST.json", manifest_bytes)

    with zipfile.ZipFile(out_zip, "r") as zf_check:
        bad = zf_check.testzip()
        if bad is not None:
            raise RuntimeError(f"ZIP CRC error in {bad}")

    print(json.dumps({"archive": str(out_zip), "audit_ready": audit_ready, "size_kb": round(out_zip.stat().st_size / 1024.0, 1), "file_count": len(manifest)}, indent=2))


if __name__ == "__main__":
    main()
