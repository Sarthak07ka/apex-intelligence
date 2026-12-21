"""Read-only development snapshot used by the interactive workstation."""
from __future__ import annotations

import json
from contextlib import closing
from pathlib import Path

import duckdb

TABLES = (
    "races", "sessions", "session_results", "laps", "race_control", "weather",
    "competitive_encounters", "overtakes", "incidents",
)
MANIFEST_VERSION = 1


def permitted_race(season: int, round_number: int) -> bool:
    return (
        2022 <= season <= 2025 and 1 <= round_number <= 24
        and (season < 2025 or round_number <= 22)
    )


def telemetry_file(root: Path, season: int, round_number: int, session: str) -> Path:
    return root / "telemetry" / f"season={season}" / f"round={round_number:02}" / f"{session}.parquet"


class WorkstationArchive:
    def __init__(self, root: Path):
        self.root = root.resolve()
        manifest_path = self.root / "manifest.json"
        self.db_path = self.root / "workstation.duckdb"
        for path in (manifest_path, self.db_path):
            if not path.resolve().is_relative_to(self.root):
                raise ValueError("Workstation archive file resolves outside the isolated snapshot")
            if not path.is_file():
                raise FileNotFoundError("Development archive is not configured")
        self.manifest = json.loads(manifest_path.read_text())
        if not isinstance(self.manifest, dict) or self.manifest.get("version") != MANIFEST_VERSION:
            raise ValueError("Unsupported development archive version")
        entries = self.manifest.get("races")
        if not isinstance(entries, list):
            raise ValueError("Invalid development race catalogue")
        self.races = {}
        for row in entries:
            if not isinstance(row, dict):
                raise ValueError("Invalid development race entry")
            season, round_number = row.get("season"), row.get("round_number")
            if type(season) is not int or type(round_number) is not int:
                raise ValueError("Invalid development race identity")
            key = (season, round_number)
            if not permitted_race(*key):
                continue
            sessions = row.get("telemetry_sessions", [])
            if not isinstance(sessions, list) or any(
                not isinstance(session, str) or session not in ("R", "Q", "S", "SQ", "FP1", "FP2", "FP3")
                for session in sessions
            ):
                raise ValueError("Invalid development session catalogue")
            if key in self.races:
                raise ValueError("Duplicate development race identity")
            self.races[key] = row

    def query(self, sql, params=()):
        with closing(duckdb.connect(str(self.db_path), read_only=True)) as connection:
            result = connection.execute(sql, list(params))
            return [dict(zip([field[0] for field in result.description], row))
                    for row in result.fetchall()]

    def partition(self, season: int, round_number: int, session: str) -> Path | None:
        if session not in self.races.get((season, round_number), {}).get("telemetry_sessions", []):
            return None
        path = telemetry_file(self.root, season, round_number, session)
        # Only local files inside the physically isolated snapshot may be opened.
        return path if path.is_file() and path.resolve().is_relative_to(self.root) else None
