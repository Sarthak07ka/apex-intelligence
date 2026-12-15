from __future__ import annotations

"""
Read-only isolated research sandbox for APEX Advanced Motorsport Research.

NON-NEGOTIABLE ANTI-CONTAMINATION FIREWALL:
1. Never opens production SQLite or DuckDB in write mode.
2. Enforces strict exclusion of ALL 25 sealed Codex final holdout races
   (2025-23 through 2026-23) read from registry/codex_audit_holdout.json.
3. Raises HoldoutAccessViolation on any query or telemetry request targeting
   or returning a quarantined race.
"""

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import duckdb
import pandas as pd

REPO_ROOT = Path(__file__).resolve().parents[1]
DUCKDB_PATH = REPO_ROOT / "data" / "apex_analytical.duckdb"
SQLITE_PATH = REPO_ROOT / "data" / "apex_ops.db"
PARQUET_DIR = REPO_ROOT / "data" / "parquet"
REGISTRY_DIR = REPO_ROOT / "registry"


class HoldoutAccessViolation(PermissionError):
    """Raised whenever code attempts to access or return a sealed holdout race."""


class ReadOnlyDevSandbox:
    """Strictly read-only access to the 90-race development partition (2022-01..2025-22)."""

    def __init__(
        self,
        duckdb_path: Path = DUCKDB_PATH,
        sqlite_path: Path = SQLITE_PATH,
        parquet_dir: Path = PARQUET_DIR,
        registry_dir: Path = REGISTRY_DIR,
    ) -> None:
        self.duckdb_path = Path(duckdb_path)
        self.sqlite_path = Path(sqlite_path)
        self.parquet_dir = Path(parquet_dir)
        self.registry_dir = Path(registry_dir)

        holdout_file = self.registry_dir / "codex_audit_holdout.json"
        if not holdout_file.exists():
            raise FileNotFoundError(f"Missing holdout manifest: {holdout_file}")
        manifest = json.loads(holdout_file.read_text(encoding="utf-8"))
        self.quarantined_races: Set[str] = set(manifest.get("quarantined_races") or [])
        if len(self.quarantined_races) < 25:
            raise RuntimeError(f"Unexpected holdout manifest size: {len(self.quarantined_races)}")

    @staticmethod
    def race_key(season: int, round_number: int) -> str:
        return f"{int(season)}-{int(round_number):02d}"

    def assert_dev_race(self, season: int, round_number: int) -> None:
        rk = self.race_key(season, round_number)
        if rk in self.quarantined_races or int(season) >= 2026 or (int(season) == 2025 and int(round_number) >= 23):
            raise HoldoutAccessViolation(f"Blocked access to sealed final holdout race: {rk}")

    def _assert_df_clean(self, df: pd.DataFrame, table_name: str = "query") -> pd.DataFrame:
        if df.empty:
            return df
        if "season" in df.columns and "round_number" in df.columns:
            rks = df.apply(lambda r: self.race_key(int(r["season"]), int(r["round_number"])), axis=1)
            bad = set(rks[rks.isin(self.quarantined_races)].tolist())
            if bad:
                raise HoldoutAccessViolation(f"Quarantined holdout rows leaked in {table_name}: {sorted(bad)}")
        elif "season" in df.columns:
            if (df["season"].astype(int) >= 2026).any():
                raise HoldoutAccessViolation(f"Season >= 2026 blocked in {table_name}")
        return df

    def query_duck_dev(self, sql: str, params: Optional[Sequence[Any]] = None) -> pd.DataFrame:
        """Executes a strictly read-only SQL query and verifies zero holdout rows escape."""
        con = duckdb.connect(str(self.duckdb_path), read_only=True)
        try:
            df = con.execute(sql, list(params or [])).df()
        finally:
            con.close()
        return self._assert_df_clean(df, table_name="query_duck_dev")

    def query_sqlite_ro(self, sql: str, params: Optional[Sequence[Any]] = None) -> List[Dict[str, Any]]:
        """Executes a strictly read-only SQLite URI query."""
        uri = f"file:{self.sqlite_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        try:
            rows = [dict(r) for r in conn.execute(sql, tuple(params or ())).fetchall()]
        finally:
            conn.close()
        return rows

    def read_registry_json(self, filename: str) -> Dict[str, Any]:
        p = self.registry_dir / filename
        return json.loads(p.read_text(encoding="utf-8"))

    # ------------------------------------------------------------------
    # Pre-firewalled development partition loaders (90 races max)
    # ------------------------------------------------------------------
    _DEV_PRED = "(season < 2025 OR (season = 2025 AND round_number <= 22))"

    def dev_races(self) -> pd.DataFrame:
        return self.query_duck_dev(f"SELECT * FROM races WHERE {self._DEV_PRED} ORDER BY season, round_number")

    def dev_laps(self, clean_green_only: bool = False) -> pd.DataFrame:
        extra = ""
        if clean_green_only:
            extra = (
                " AND lap_time_ms BETWEEN 55000 AND 160000"
                " AND NOT COALESCE(is_pit_in_lap, FALSE)"
                " AND NOT COALESCE(is_pit_out_lap, FALSE)"
                " AND COALESCE(track_status, '1') = '1'"
            )
        return self.query_duck_dev(
            f"SELECT * FROM laps WHERE session_code = 'R' AND {self._DEV_PRED} {extra} ORDER BY season, round_number, driver_code, lap_number"
        )

    def dev_results(self, session_code: str = "R") -> pd.DataFrame:
        return self.query_duck_dev(
            f"SELECT * FROM session_results WHERE session_code = ? AND {self._DEV_PRED} ORDER BY season, round_number, position",
            [session_code],
        )

    def dev_encounters(self) -> pd.DataFrame:
        return self.query_duck_dev(
            f"SELECT * FROM competitive_encounters WHERE {self._DEV_PRED} ORDER BY season, round_number, start_time_s"
        )

    def dev_overtakes(self, genuine_only: bool = False) -> pd.DataFrame:
        extra = "AND is_genuine_on_track" if genuine_only else ""
        return self.query_duck_dev(
            f"SELECT * FROM overtakes WHERE {self._DEV_PRED} {extra} ORDER BY season, round_number, event_time_s"
        )

    def dev_incidents(self) -> pd.DataFrame:
        return self.query_duck_dev(
            f"SELECT * FROM incidents WHERE {self._DEV_PRED} ORDER BY season, round_number, event_time_s"
        )

    def dev_corner_metrics(self) -> pd.DataFrame:
        return self.query_duck_dev(
            f"SELECT * FROM corner_metrics WHERE {self._DEV_PRED} ORDER BY season, round_number, corner_number"
        )

    def dev_weather(self) -> pd.DataFrame:
        return self.query_duck_dev(
            f"SELECT * FROM weather WHERE session_code = 'R' AND {self._DEV_PRED} ORDER BY season, round_number, event_time_s"
        )

    def dev_race_control(self) -> pd.DataFrame:
        return self.query_duck_dev(
            f"SELECT * FROM race_control WHERE session_code = 'R' AND {self._DEV_PRED} ORDER BY season, round_number, event_time_s"
        )

    def dev_circuits(self) -> Dict[str, Dict[str, Any]]:
        rows = self.query_sqlite_ro(
            """
            SELECT * FROM circuits_registry
            WHERE COALESCE(season_from, 2025) <= 2025
            ORDER BY
                (CASE WHEN corners_json IS NOT NULL AND corners_json != '[]' AND geometry_json IS NOT NULL AND geometry_json != '[]' THEN 1 ELSE 0 END) DESC,
                season_to DESC,
                updated_at DESC
            """
        )
        out: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            cid = str(r["circuit_id"])
            if cid not in out:
                d = dict(r)
                for col, target in [
                    ("geometry_json", "geometry"),
                    ("corners_json", "corners"),
                    ("sectors_json", "sectors"),
                    ("pit_lane_json", "pit_lane"),
                    ("drs_zones_json", "drs_zones"),
                ]:
                    d[target] = json.loads(d.pop(col) or "[]")
                out[cid] = d
        return out

    def dev_telemetry(self, season: int, round_number: int, columns: Optional[Sequence[str]] = None) -> pd.DataFrame:
        self.assert_dev_race(season, round_number)
        pq = self.parquet_dir / "telemetry" / f"season={int(season)}" / f"round={int(round_number):02d}" / "R.parquet"
        if not pq.exists():
            raise FileNotFoundError(f"Telemetry parquet missing for dev race {season} R{round_number}")
        cols = ", ".join(columns) if columns else "*"
        con = duckdb.connect()
        try:
            df = con.execute(f"SELECT {cols} FROM read_parquet('{pq}')").df()
        finally:
            con.close()
        return self._assert_df_clean(df, table_name=f"parquet:{season}-{round_number:02d}")
