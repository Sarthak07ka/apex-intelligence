"""Set F1DB_ZIP to the local v2026.23.0 CSV archive to run this integration test."""
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import duckdb
import pytest


@pytest.mark.skipif(not os.getenv("F1DB_ZIP"), reason="requires offline F1DB release")
def test_f1db_snapshot(tmp_path):
    script = Path(__file__).resolve().parents[1] / "scripts" / "import_f1db.py"

    def run(*args):
        return json.loads(subprocess.check_output(
            [sys.executable, str(script), os.environ["F1DB_ZIP"], "--data-dir", str(tmp_path), *args],
            env={**os.environ, "APEX_REGISTRY_DIR": str(tmp_path / "registry")},
        ))

    summary = run()
    assert summary["inserted"] == {"races": 115, "sessions": 230, "session_results": 4682}
    assert summary["classifications"] == {"R": 2345, "Q": 2337}
    database = str(tmp_path / "apex_analytical.duckdb")
    with duckdb.connect(database) as db:
        assert db.execute("SELECT count(*) FROM laps").fetchone() == (0,)
        assert db.execute("SELECT circuit_id FROM races WHERE season=2022 AND round_number=3").fetchone() == ("albert_park",)
        assert db.execute("""SELECT driver_code, q3_ms FROM session_results
                             WHERE season=2022 AND round_number=1 AND session_code='Q'
                             AND position=1""").fetchone() == ("LEC", 90558)
        db.execute("UPDATE sessions SET source='openf1', openf1_session_key=123 WHERE season=2022")
        db.execute("UPDATE session_results SET source='jolpica' WHERE season=2022")
    assert not any(run("--seasons", "2022")["inserted"].values())
    with duckdb.connect(database) as db:
        assert db.execute("SELECT count(*) FROM sessions WHERE openf1_session_key=123").fetchone() == (44,)
        assert db.execute("SELECT count(*) FROM session_results WHERE source='jolpica'").fetchone() == (879,)
    with sqlite3.connect(tmp_path / "apex_ops.db") as ops:
        assert ops.execute("SELECT count(*) FROM data_coverage WHERE channel='results'").fetchone() == (230,)
