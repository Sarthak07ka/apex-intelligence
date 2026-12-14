from __future__ import annotations

import hashlib
import json
import os
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_ZIP = ROOT / "APEX_INTELLIGENCE_FINAL.zip"

EXCLUDE_DIRS = {
    ".venv",
    "node_modules",
    ".git",
    "__pycache__",
    ".pytest_cache",
    "dist",
    "raw",
    "fastf1_cache",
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
    if rel.name == OUT_ZIP.name or rel.name == "APEX_INTELLIGENCE_INCOMPLETE_CHECKPOINT.zip":
        return True
    # Exclude large local databases/parquet (reproducible via acquire_historical.py / import_codex_snapshot.py)
    if rel.parts[0] == "data" and (rel.suffix in {".db", ".duckdb", ".parquet", ".sqlite"} or "wal" in rel.name or "tmp" in rel.name):
        return True
    return False


def main() -> None:
    manifest = []
    if OUT_ZIP.exists():
        OUT_ZIP.unlink()

    with zipfile.ZipFile(OUT_ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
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

        manifest_bytes = json.dumps({"file_count": len(manifest), "files": manifest}, indent=2).encode("utf-8")
        zf.writestr("INTEGRITY_MANIFEST.json", manifest_bytes)

    print(f"Created {OUT_ZIP} ({OUT_ZIP.stat().st_size / 1024:.1f} KB, {len(manifest)} files)")


if __name__ == "__main__":
    main()
