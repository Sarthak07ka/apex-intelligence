#!/usr/bin/env python3
"""Package the committed reconciled backend without local data or model binaries."""
from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
ALLOWED_TOP = {"backend", "docs", "registry", "scripts"}
ALLOWED_ROOT = {"README.md", "pytest.ini", "Dockerfile.backend", "docker-compose.yml"}
BLOCKED_PARTS = {"__pycache__", "node_modules", ".venv", "venv", "raw", "cache", "fastf1_cache"}
BLOCKED_SUFFIXES = {".pkl", ".parquet", ".duckdb", ".db", ".zip", ".pyc", ".log"}


def main() -> None:
    commit = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    dirty = subprocess.check_output(["git", "status", "--porcelain"], cwd=ROOT, text=True).strip()
    if dirty:
        raise SystemExit("Commit changes before packaging")
    paths = subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT).split(b"\0")
    selected = []
    for raw in paths:
        if not raw:
            continue
        rel = Path(raw.decode())
        if rel.parts[0] not in ALLOWED_TOP and str(rel) not in ALLOWED_ROOT:
            continue
        if any(part in BLOCKED_PARTS for part in rel.parts) or rel.suffix in BLOCKED_SUFFIXES:
            continue
        if rel.suffix == ".sqlite" and str(rel) != "registry/holdout_evaluation_audit.sqlite":
            continue
        if rel.name.startswith(".env") or "secret" in rel.name.lower() or "credential" in rel.name.lower():
            continue
        path = ROOT / rel
        if path.is_file() and path.stat().st_size < 5_000_000:
            selected.append(rel)
    selected.sort()
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = Path.home() / "Downloads" / f"APEX_BACKEND_RECONCILED_RC_{stamp}.zip"
    output.parent.mkdir(parents=True, exist_ok=True)
    hashes = {}
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for rel in selected:
            data = (ROOT / rel).read_bytes()
            hashes[str(rel)] = hashlib.sha256(data).hexdigest()
            archive.writestr(str(rel), data)
        manifest = {"git_commit": commit, "base_commits": ["a14444ac75348d2746e61f017b5aa8b26af0ed68", "a48432104892a91ea26df20aaef97aaa9f5ddd9e"], "release_status": "HOLD_INDEPENDENT_APPROVAL_REQUIRED", "files_sha256": hashes}
        archive.writestr("RECONCILIATION_PACKAGE_MANIFEST.json", json.dumps(manifest, indent=2) + "\n")
    with zipfile.ZipFile(output) as archive:
        if archive.testzip() is not None:
            raise RuntimeError("Archive integrity failure")
        for name, expected in hashes.items():
            if hashlib.sha256(archive.read(name)).hexdigest() != expected:
                raise RuntimeError(f"Archive hash failure: {name}")
    print(json.dumps({"archive": str(output), "bytes": output.stat().st_size, "files": len(hashes), "commit": commit, "integrity": "verified"}))


if __name__ == "__main__":
    main()
