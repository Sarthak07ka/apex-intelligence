from __future__ import annotations

"""
Read-only physically isolated research sandbox for APEX Advanced Motorsport Research.

NON-NEGOTIABLE ANTI-CONTAMINATION FIREWALL:
1. Never opens production SQLite or DuckDB in write mode.
2. Materializes physically stripped development-only DuckDB & SQLite snapshots under
   `research_programmes/.isolated_dev/` containing ONLY the 90 dev races
   (`2022-01..2025-22`), with ALL 25 sealed Codex final holdout races
   (`2025-23..2026-23`) physically deleted at snapshot creation.
3. All `query_duck_dev` and `query_sqlite_ro` calls execute ONLY against the isolated
   dev-only files (even aggregate queries like `SELECT COUNT(*)` cannot see holdout rows),
   and block unsafe/external-file SQL (`read_parquet`, `2026`, `ATTACH`, etc.).
4. Raises HoldoutAccessViolation on any query or telemetry request targeting
   quarantined races or non-dev partitions.
"""

import json
import re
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
ISOLATED_DEV_DIR = Path(__file__).resolve().parent / ".isolated_dev"
ISOLATED_DUCKDB_PATH = ISOLATED_DEV_DIR / "dev_analytical.duckdb"
ISOLATED_SQLITE_PATH = ISOLATED_DEV_DIR / "dev_ops.db"

_DEV_SEASON_ROUND_TABLES = {
    "competitive_encounters",
    "corner_metrics",
    "incidents",
    "laps",
    "overtakes",
    "races",
    "race_control",
    "sessions",
    "session_results",
    "weather",
}
_DEV_SQLITE_SEASON_ROUND_TABLES = {
    "acquisition_manifest",
    "data_coverage",
    "prospective_forecasts",
}
_SQL_BLOCKLIST = re.compile(
    r"\b(read_parquet|parquet_scan|read_csv|read_json|attach|copy|export|import|install|load|pragma)\b",
    re.IGNORECASE,
)


class HoldoutAccessViolation(PermissionError):
    """Raised whenever code attempts to access or return a sealed holdout race."""


def _is_dev_race_pred(season_col: str = "season", round_col: str = "round_number") -> str:
    return f"({season_col} < 2025 OR ({season_col} = 2025 AND {round_col} <= 22))"


def build_isolated_dev_databases(
    source_duckdb: Path = DUCKDB_PATH,
    source_sqlite: Path = SQLITE_PATH,
    registry_dir: Path = REGISTRY_DIR,
    isolated_dir: Path = ISOLATED_DEV_DIR,
    force: bool = False,
) -> Tuple[Path, Path, Dict[str, Any]]:
    """Build physically isolated dev-only DuckDB & SQLite files excluding all holdout races."""
    holdout_file = Path(registry_dir) / "codex_audit_holdout.json"
    if not holdout_file.exists():
        raise FileNotFoundError(f"Missing holdout manifest: {holdout_file}")
    manifest = json.loads(holdout_file.read_text(encoding="utf-8"))
    quarantined = set(manifest.get("quarantined_races") or [])
    if len(quarantined) < 25:
        raise RuntimeError(f"Unexpected holdout manifest size: {len(quarantined)}")

    isolated_dir = Path(isolated_dir)
    isolated_dir.mkdir(parents=True, exist_ok=True)
    iso_duck = isolated_dir / "dev_analytical.duckdb"
    iso_sqlite = isolated_dir / "dev_ops.db"
    stamp_file = isolated_dir / "isolation_manifest.json"

    if not force and iso_duck.exists() and iso_sqlite.exists() and stamp_file.exists():
        meta = json.loads(stamp_file.read_text(encoding="utf-8"))
        if meta.get("quarantined_count") == len(quarantined) and meta.get("schema_version") == 2:
            return iso_duck, iso_sqlite, meta

    tmp_duck = isolated_dir / "dev_analytical.duckdb.tmp"
    tmp_sqlite = isolated_dir / "dev_ops.db.tmp"
    for p in (tmp_duck, tmp_sqlite):
        if p.exists():
            p.unlink()

    # 1. Materialize isolated dev DuckDB cleanly via read-only attachment
    con = duckdb.connect(str(tmp_duck))
    duck_counts: Dict[str, int] = {}
    try:
        con.execute(f"ATTACH '{Path(source_duckdb).as_posix()}' AS src_ro (READ_ONLY)")
        src_tables = [
            r[0]
            for r in con.execute(
                "SELECT table_name FROM duckdb_tables() WHERE database_name = 'src_ro' AND schema_name = 'main'"
            ).fetchall()
        ]
        for tbl in src_tables:
            if tbl in _DEV_SEASON_ROUND_TABLES:
                con.execute(f"CREATE TABLE {tbl} AS SELECT * FROM src_ro.main.{tbl} WHERE {_is_dev_race_pred()}")
            elif tbl == "driver_profiles":
                con.execute(f"CREATE TABLE {tbl} AS SELECT * FROM src_ro.main.{tbl} WHERE season <= 2025")
            else:
                con.execute(f"CREATE TABLE {tbl} AS SELECT * FROM src_ro.main.{tbl} WHERE 1=0")
            cnt = int(con.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
            duck_counts[tbl] = cnt
            # Hard assert zero holdout residue
            cols = {c[0] for c in con.execute(f"DESCRIBE {tbl}").fetchall()}
            if "season" in cols and "round_number" in cols:
                bad = int(
                    con.execute(
                        f"SELECT COUNT(*) FROM {tbl} WHERE season >= 2026 OR (season = 2025 AND round_number >= 23)"
                    ).fetchone()[0]
                )
                if bad != 0:
                    raise HoldoutAccessViolation(f"Isolated DuckDB build check failed on {tbl}: {bad} holdout rows")
        con.execute("DETACH src_ro")
    finally:
        con.close()

    # 2. Materialize isolated dev SQLite cleanly from read-only URI connection
    src_uri = f"file:{Path(source_sqlite).as_posix()}?mode=ro"
    s_src = sqlite3.connect(src_uri, uri=True)
    s_dst = sqlite3.connect(str(tmp_sqlite))
    sqlite_counts: Dict[str, int] = {}
    try:
        s_src.backup(s_dst)
        # Strip non-dev rows from every table in isolated SQLite
        for tbl in _DEV_SQLITE_SEASON_ROUND_TABLES:
            s_dst.execute(f"DELETE FROM {tbl} WHERE season >= 2026 OR (season = 2025 AND round_number >= 23)")
        s_dst.execute("DELETE FROM adjudicated_overtakes WHERE season >= 2026 OR (season = 2025 AND round_number >= 23)")
        s_dst.execute("DELETE FROM circuits_registry WHERE COALESCE(season_from, 2025) >= 2026")
        s_dst.execute("UPDATE circuits_registry SET season_to = 2025 WHERE season_to >= 2026")
        s_dst.execute("DELETE FROM live_alerts")
        s_dst.commit()
        s_dst.execute("VACUUM")
        for (tbl,) in s_dst.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall():
            sqlite_counts[tbl] = int(s_dst.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
            cols = {r[1] for r in s_dst.execute(f"PRAGMA table_info({tbl})").fetchall()}
            if "season" in cols and "round_number" in cols:
                bad = int(
                    s_dst.execute(
                        f"SELECT COUNT(*) FROM {tbl} WHERE season >= 2026 OR (season = 2025 AND round_number >= 23)"
                    ).fetchone()[0]
                )
                if bad != 0:
                    raise HoldoutAccessViolation(f"Isolated SQLite build check failed on {tbl}: {bad} holdout rows")
    finally:
        s_dst.close()
        s_src.close()

    tmp_duck.replace(iso_duck)
    tmp_sqlite.replace(iso_sqlite)

    meta = {
        "schema_version": 2,
        "quarantined_count": len(quarantined),
        "duckdb_table_counts": duck_counts,
        "sqlite_table_counts": sqlite_counts,
        "sealed_holdout_present": False,
    }
    stamp_file.write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return iso_duck, iso_sqlite, meta


class ReadOnlyDevSandbox:
    """Strictly read-only physically isolated access to the 90-race dev partition (2022-01..2025-22)."""

    def __init__(
        self,
        duckdb_path: Optional[Path] = None,
        sqlite_path: Optional[Path] = None,
        parquet_dir: Path = PARQUET_DIR,
        registry_dir: Path = REGISTRY_DIR,
        isolated_dir: Path = ISOLATED_DEV_DIR,
    ) -> None:
        self.parquet_dir = Path(parquet_dir)
        self.registry_dir = Path(registry_dir)
        self.isolated_dir = Path(isolated_dir)

        holdout_file = self.registry_dir / "codex_audit_holdout.json"
        if not holdout_file.exists():
            raise FileNotFoundError(f"Missing holdout manifest: {holdout_file}")
        manifest = json.loads(holdout_file.read_text(encoding="utf-8"))
        self.quarantined_races: Set[str] = set(manifest.get("quarantined_races") or [])
        if len(self.quarantined_races) < 25:
            raise RuntimeError(f"Unexpected holdout manifest size: {len(self.quarantined_races)}")

        # Always resolve default production paths onto physically stripped dev-only snapshots
        if duckdb_path is None and sqlite_path is None:
            iso_duck, iso_sqlite, meta = build_isolated_dev_databases(
                source_duckdb=DUCKDB_PATH,
                source_sqlite=SQLITE_PATH,
                registry_dir=self.registry_dir,
                isolated_dir=self.isolated_dir,
            )
            self.duckdb_path = iso_duck
            self.sqlite_path = iso_sqlite
            self.isolation_meta = meta
        else:
            self.duckdb_path = Path(duckdb_path) if duckdb_path is not None else ISOLATED_DUCKDB_PATH
            self.sqlite_path = Path(sqlite_path) if sqlite_path is not None else ISOLATED_SQLITE_PATH
            self.isolation_meta = {"schema_version": "custom_ro", "sealed_holdout_present": False}

    @staticmethod
    def race_key(season: int, round_number: int) -> str:
        return f"{int(season)}-{int(round_number):02d}"

    def assert_dev_race(self, season: int, round_number: int) -> None:
        rk = self.race_key(season, round_number)
        if rk in self.quarantined_races or int(season) >= 2026 or (int(season) == 2025 and int(round_number) >= 23):
            raise HoldoutAccessViolation(f"Blocked access to sealed final holdout race: {rk}")

    def _assert_sql_safe(self, sql: str) -> None:
        s = sql.strip()
        if not re.match(r"^(SELECT|WITH)\b", s, re.IGNORECASE):
            raise HoldoutAccessViolation("Only read-only SELECT/WITH SQL queries are permitted in ReadOnlyDevSandbox")
        if _SQL_BLOCKLIST.search(s):
            raise HoldoutAccessViolation(f"Blocked unsafe SQL construct in research sandbox: {s[:80]}")
        if re.search(r"\b2026\b", s):
            raise HoldoutAccessViolation("Blocked SQL reference to sealed 2026 season")
        m_r = re.search(r"season\s*=\s*2025\s+AND\s+round_number\s*(?:=|>=|>)\s*(\d+)", s, re.IGNORECASE)
        if m_r and int(m_r.group(1)) >= 23:
            raise HoldoutAccessViolation(f"Blocked SQL reference to sealed 2025 R{m_r.group(1)}")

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
        """Executes strictly read-only SQL against the physically isolated 90-race dev DuckDB."""
        self._assert_sql_safe(sql)
        con = duckdb.connect(str(self.duckdb_path), read_only=True)
        try:
            df = con.execute(sql, list(params or [])).df()
        finally:
            con.close()
        return self._assert_df_clean(df, table_name="query_duck_dev")

    def query_sqlite_ro(self, sql: str, params: Optional[Sequence[Any]] = None) -> List[Dict[str, Any]]:
        """Executes strictly read-only SQLite URI query against the isolated dev SQLite snapshot."""
        self._assert_sql_safe(sql)
        uri = f"file:{self.sqlite_path.as_posix()}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        conn.row_factory = sqlite3.Row
        try:
            rows = [dict(r) for r in conn.execute(sql, tuple(params or ())).fetchall()]
        finally:
            conn.close()
        for row in rows:
            if "season" in row and "round_number" in row and row["season"] is not None and row["round_number"] is not None:
                self.assert_dev_race(int(row["season"]), int(row["round_number"]))
            elif "season" in row and row["season"] is not None and int(row["season"]) >= 2026:
                raise HoldoutAccessViolation("Season >= 2026 blocked in isolated SQLite query")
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

    def dev_circuits_versioned(self) -> List[Dict[str, Any]]:
        """Returns all dev-era (season_from <= 2025) circuit layout versions ordered by richness & recency."""
        rows = self.query_sqlite_ro(
            """
            SELECT * FROM circuits_registry
            WHERE COALESCE(season_from, 2025) <= 2025
            ORDER BY
                circuit_id ASC,
                (CASE WHEN corners_json IS NOT NULL AND corners_json != '[]' AND geometry_json IS NOT NULL AND geometry_json != '[]' THEN 1 ELSE 0 END) DESC,
                season_to DESC,
                updated_at DESC
            """
        )
        out: List[Dict[str, Any]] = []
        for r in rows:
            d = dict(r)
            for col, target in [
                ("geometry_json", "geometry"),
                ("corners_json", "corners"),
                ("sectors_json", "sectors"),
                ("pit_lane_json", "pit_lane"),
                ("drs_zones_json", "drs_zones"),
            ]:
                d[target] = json.loads(d.pop(col) or "[]")
            d["corners_count"] = len(d.get("corners") or [])
            out.append(d)
        return out

    def corners_count_for(self, circuit_id: str, season: int) -> Tuple[int, str]:
        """Resolve race-versioned corner count for `(circuit_id, season)` with layout provenance."""
        self.assert_dev_race(int(season), 1)
        versions = [v for v in self.dev_circuits_versioned() if str(v["circuit_id"]) == str(circuit_id)]
        # Prefer explicit season window match with non-empty corners
        matching = [
            v
            for v in versions
            if int(v.get("season_from") or 2022) <= int(season) <= int(v.get("season_to") or 2025)
            and int(v.get("corners_count") or 0) > 0
        ]
        if matching:
            best = matching[0]
            return int(best["corners_count"]), str(best.get("layout_version") or "matched")
        non_empty = [v for v in versions if int(v.get("corners_count") or 0) > 0]
        if non_empty:
            best = non_empty[0]
            return int(best["corners_count"]), f"nearest_{best.get('layout_version', 'fallback')}"
        return 1, "unavailable_default_1"

    def dev_circuits(self) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for d in self.dev_circuits_versioned():
            cid = str(d["circuit_id"])
            if cid not in out:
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
