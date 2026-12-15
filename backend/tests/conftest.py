from __future__ import annotations

import hashlib
import sys
from pathlib import Path
from typing import Dict

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import apex.api.deps as deps
from apex.config import ROOT_DIR, settings


def snapshot_production_hashes() -> Dict[str, str]:
    """Captures SHA-256 hashes of all mutable production files in data/ and registry/."""
    targets: list[Path] = []
    prod_data = ROOT_DIR / "data"
    prod_reg = ROOT_DIR / "registry"
    if prod_data.exists():
        for name in ("apex_ops.db", "apex_ops.db-wal", "apex_analytical.duckdb", "apex_analytical.duckdb.wal"):
            p = prod_data / name
            if p.exists():
                targets.append(p)
        m_dir = prod_data / "models"
        if m_dir.exists():
            targets.extend(sorted(m_dir.glob("*.pkl")))
        pq_dir = prod_data / "parquet"
        if pq_dir.exists():
            targets.extend(sorted(pq_dir.rglob("*.parquet")))
    if prod_reg.exists():
        targets.extend(sorted(prod_reg.glob("*.json")))
        targets.extend(sorted(prod_reg.glob("*.db")))

    out: Dict[str, str] = {}
    for p in targets:
        h = hashlib.sha256()
        with p.open("rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                h.update(chunk)
        out[str(p.relative_to(ROOT_DIR))] = h.hexdigest()
    return out


_BASELINE_PROD_HASHES = snapshot_production_hashes()


@pytest.fixture(scope="session", autouse=True)
def isolate_test_environment(tmp_path_factory: pytest.TempPathFactory):
    """
    Guarantees 100% filesystem isolation for the entire pytest suite:
    production `data/` and `registry/` directories are NEVER written to by any test.
    """
    iso_root = tmp_path_factory.mktemp("apex_iso")
    iso_data = iso_root / "data"
    iso_reg = iso_root / "registry"
    iso_data.mkdir(parents=True, exist_ok=True)
    iso_reg.mkdir(parents=True, exist_ok=True)

    orig_data = settings.apex_data_dir
    orig_reg = settings.apex_registry_dir

    settings.apex_data_dir = iso_data
    settings.apex_registry_dir = iso_reg
    settings.ensure_dirs()

    deps._sqlite = None
    deps._duck = None
    deps._live_processor = None

    yield {"iso_data": iso_data, "iso_reg": iso_reg, "baseline_hashes": _BASELINE_PROD_HASHES}

    deps._sqlite = None
    deps._duck = None
    deps._live_processor = None
    settings.apex_data_dir = orig_data
    settings.apex_registry_dir = orig_reg
