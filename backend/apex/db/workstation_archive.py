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
        if not manifest_path.is_file() or not self.db_path.is_file():
            raise FileNotFoundError("Development archive is not configured")
        self.manifest = json.loads(manifest_path.read_text())
        if self.manifest.get("version") != MANIFEST_VERSION:
            raise ValueError("Unsupported development archive version")
        self.races = {
            (row["season"], row["round_number"]): row for row in self.manifest["races"]
            if permitted_race(row["season"], row["round_number"])
        }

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
