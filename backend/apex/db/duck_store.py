from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional

import duckdb
import pandas as pd
import polars as pl

from apex.config import settings


class DuckStore:
    """Analytical DuckDB + Parquet engine for historical and derived F1 datasets."""

    def __init__(
        self,
        db_path: Optional[Path] = None,
        parquet_dir: Optional[Path] = None,
    ) -> None:
        self.db_path = Path(db_path or settings.duckdb_path)
        self.parquet_dir = Path(parquet_dir or settings.parquet_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.parquet_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_tables()

    def _connect(self) -> duckdb.DuckDBPyConnection:
        return duckdb.connect(str(self.db_path))

    def _init_tables(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS races (
                    season INTEGER,
                    round_number INTEGER,
                    race_name VARCHAR,
                    official_name VARCHAR,
                    circuit_id VARCHAR,
                    circuit_name VARCHAR,
                    country VARCHAR,
                    locality VARCHAR,
                    race_date VARCHAR,
                    status VARCHAR,
                    total_laps INTEGER,
                    format VARCHAR,
                    source VARCHAR,
                    PRIMARY KEY (season, round_number)
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    season INTEGER,
                    round_number INTEGER,
                    session_code VARCHAR,
                    session_name VARCHAR,
                    session_date_utc VARCHAR,
                    status VARCHAR,
                    openf1_session_key BIGINT,
                    openf1_meeting_key BIGINT,
                    source VARCHAR,
                    PRIMARY KEY (season, round_number, session_code)
                );

                CREATE TABLE IF NOT EXISTS session_results (
                    season INTEGER,
                    round_number INTEGER,
                    session_code VARCHAR,
                    driver_code VARCHAR,
                    driver_number INTEGER,
                    driver_name VARCHAR,
                    constructor_id VARCHAR,
                    constructor_name VARCHAR,
                    grid_position INTEGER,
                    position INTEGER,
                    status VARCHAR,
                    points DOUBLE,
                    laps_completed INTEGER,
                    time_text VARCHAR,
                    q1_ms DOUBLE,
                    q2_ms DOUBLE,
                    q3_ms DOUBLE,
                    fastest_lap_rank INTEGER,
                    source VARCHAR,
                    PRIMARY KEY (season, round_number, session_code, driver_code)
                );

                CREATE TABLE IF NOT EXISTS laps (
                    season INTEGER,
                    round_number INTEGER,
                    session_code VARCHAR,
                    driver_code VARCHAR,
                    driver_number INTEGER,
                    constructor_id VARCHAR,
                    lap_number INTEGER,
                    position INTEGER,
                    lap_time_ms DOUBLE,
                    sector1_ms DOUBLE,
                    sector2_ms DOUBLE,
                    sector3_ms DOUBLE,
                    compound VARCHAR,
                    tyre_life INTEGER,
                    stint INTEGER,
                    is_pit_out_lap BOOLEAN,
                    is_pit_in_lap BOOLEAN,
                    pit_duration_ms DOUBLE,
                    track_status VARCHAR,
                    is_accurate BOOLEAN,
                    speed_i1 DOUBLE,
                    speed_i2 DOUBLE,
                    speed_fl DOUBLE,
                    speed_st DOUBLE,
                    lap_start_time_s DOUBLE,
                    gap_to_leader_s DOUBLE,
                    interval_s DOUBLE,
                    source VARCHAR
                );

                CREATE TABLE IF NOT EXISTS race_control (
                    season INTEGER,
                    round_number INTEGER,
                    session_code VARCHAR,
                    event_time_s DOUBLE,
                    utc_time VARCHAR,
                    lap_number INTEGER,
                    category VARCHAR,
                    flag VARCHAR,
                    scope VARCHAR,
                    sector INTEGER,
                    driver_number INTEGER,
                    message VARCHAR,
                    source VARCHAR
                );

                CREATE TABLE IF NOT EXISTS weather (
                    season INTEGER,
                    round_number INTEGER,
                    session_code VARCHAR,
                    event_time_s DOUBLE,
                    air_temp_c DOUBLE,
                    track_temp_c DOUBLE,
                    humidity_pct DOUBLE,
                    pressure_mbar DOUBLE,
                    rainfall BOOLEAN,
                    wind_direction_deg DOUBLE,
                    wind_speed_ms DOUBLE,
                    source VARCHAR
                );

                CREATE TABLE IF NOT EXISTS competitive_encounters (
                    encounter_id VARCHAR PRIMARY KEY,
                    season INTEGER,
                    round_number INTEGER,
                    circuit_id VARCHAR,
                    attacker VARCHAR,
                    defender VARCHAR,
                    attacker_constructor VARCHAR,
                    defender_constructor VARCHAR,
                    lap_start INTEGER,
                    lap_end INTEGER,
                    start_time_s DOUBLE,
                    end_time_s DOUBLE,
                    duration_s DOUBLE,
                    min_gap_s DOUBLE,
                    entry_gap_s DOUBLE,
                    closing_rate_sps DOUBLE,
                    attacker_compound VARCHAR,
                    defender_compound VARCHAR,
                    attacker_tyre_age INTEGER,
                    defender_tyre_age INTEGER,
                    tyre_age_delta INTEGER,
                    origin_corner INTEGER,
                    conversion_corner INTEGER,
                    converted BOOLEAN,
                    defended BOOLEAN,
                    event_class VARCHAR,
                    confidence DOUBLE,
                    evidence_json VARCHAR
                );

                CREATE TABLE IF NOT EXISTS overtakes (
                    overtake_id VARCHAR PRIMARY KEY,
                    encounter_id VARCHAR,
                    season INTEGER,
                    round_number INTEGER,
                    circuit_id VARCHAR,
                    lap_number INTEGER,
                    event_time_s DOUBLE,
                    attacker VARCHAR,
                    defender VARCHAR,
                    attacker_constructor VARCHAR,
                    defender_constructor VARCHAR,
                    new_position INTEGER,
                    event_class VARCHAR,
                    is_genuine_on_track BOOLEAN,
                    confidence DOUBLE,
                    origin_corner INTEGER,
                    completion_corner INTEGER,
                    track_distance_m DOUBLE,
                    speed_delta_kmh DOUBLE,
                    closing_rate_sps DOUBLE,
                    attacker_compound VARCHAR,
                    defender_compound VARCHAR,
                    tyre_age_delta INTEGER,
                    drs_or_assist BOOLEAN,
                    autopsy_json VARCHAR
                );

                CREATE TABLE IF NOT EXISTS incidents (
                    incident_id VARCHAR PRIMARY KEY,
                    season INTEGER,
                    round_number INTEGER,
                    circuit_id VARCHAR,
                    session_code VARCHAR,
                    lap_number INTEGER,
                    event_time_s DOUBLE,
                    driver_code VARCHAR,
                    constructor_id VARCHAR,
                    incident_type VARCHAR,
                    severity VARCHAR,
                    corner_number INTEGER,
                    weather_condition VARCHAR,
                    race_phase VARCHAR,
                    triggered_sc BOOLEAN,
                    triggered_vsc BOOLEAN,
                    triggered_red_flag BOOLEAN,
                    confidence DOUBLE,
                    evidence_text VARCHAR,
                    source VARCHAR
                );

                CREATE TABLE IF NOT EXISTS corner_metrics (
                    season INTEGER,
                    round_number INTEGER,
                    circuit_id VARCHAR,
                    corner_number INTEGER,
                    passages_count INTEGER,
                    encounters_count INTEGER,
                    overtake_candidates_count INTEGER,
                    genuine_overtakes_count INTEGER,
                    failed_opportunities_count INTEGER,
                    opportunity_creation_count INTEGER,
                    incidents_count INTEGER,
                    entry_speed_p50 DOUBLE,
                    min_speed_p50 DOUBLE,
                    exit_speed_p50 DOUBLE,
                    entry_speed_p90 DOUBLE,
                    exit_speed_p90 DOUBLE,
                    braking_peak_g DOUBLE,
                    PRIMARY KEY (season, round_number, circuit_id, corner_number)
                );

                CREATE TABLE IF NOT EXISTS driver_profiles (
                    season INTEGER,
                    driver_code VARCHAR,
                    driver_name VARCHAR,
                    constructor_id VARCHAR,
                    races_count INTEGER,
                    qualifying_pace_z DOUBLE,
                    race_pace_z DOUBLE,
                    consistency_score DOUBLE,
                    braking_score DOUBLE,
                    high_speed_corner_score DOUBLE,
                    low_speed_corner_score DOUBLE,
                    traction_exit_score DOUBLE,
                    tyre_management_score DOUBLE,
                    opportunity_creation_rate DOUBLE,
                    opportunity_conversion_rate DOUBLE,
                    defensive_retention_rate DOUBLE,
                    traffic_management_score DOUBLE,
                    wet_adaptability_score DOUBLE,
                    uncertainty_radius DOUBLE,
                    sample_laps INTEGER,
                    PRIMARY KEY (season, driver_code)
                );
                """
            )

    def upsert_df(
        self, table: str, df: pd.DataFrame | pl.DataFrame, delete_where: Optional[str] = None, params: Optional[List[Any]] = None
    ) -> int:
        if isinstance(df, pl.DataFrame):
            pdf = df.to_pandas()
        else:
            pdf = df
        if pdf.empty:
            return 0
        with self._lock, self._connect() as conn:
            if delete_where:
                conn.execute(f"DELETE FROM {table} WHERE {delete_where}", params or [])
            conn.register("_tmp_df", pdf)
            cols = ", ".join(f'"{c}"' for c in pdf.columns)
            pk_tables = {
                "races",
                "sessions",
                "session_results",
                "competitive_encounters",
                "overtakes",
                "incidents",
                "corner_metrics",
                "driver_profiles",
            }
            verb = "INSERT OR REPLACE" if table in pk_tables else "INSERT"
            conn.execute(f"{verb} INTO {table} ({cols}) SELECT {cols} FROM _tmp_df")
            conn.unregister("_tmp_df")
        return len(pdf)

    def write_telemetry_parquet(
        self, season: int, round_number: int, session_code: str, df: pl.DataFrame | pd.DataFrame
    ) -> Path:
        if isinstance(df, pd.DataFrame):
            pl_df = pl.from_pandas(df)
        else:
            pl_df = df
        out_dir = self.parquet_dir / "telemetry" / f"season={season}" / f"round={round_number:02d}"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{session_code}.parquet"
        tmp_path = out_dir / f".{session_code}.parquet.tmp"
        pl_df.write_parquet(tmp_path, compression="zstd")
        tmp_path.replace(out_path)
        return out_path

    def telemetry_path(self, season: int, round_number: int, session_code: str) -> Path:
        return (
            self.parquet_dir
            / "telemetry"
            / f"season={season}"
            / f"round={round_number:02d}"
            / f"{session_code}.parquet"
        )

    def query(self, sql: str, params: Optional[List[Any]] = None) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            cur = conn.execute(sql, params or [])
            cols = [desc[0] for desc in cur.description]
            return [dict(zip(cols, row)) for row in cur.fetchall()]

    def query_df(self, sql: str, params: Optional[List[Any]] = None) -> pd.DataFrame:
        with self._lock, self._connect() as conn:
            return conn.execute(sql, params or []).df()

    def query_telemetry_parquet(
        self,
        season: int,
        round_number: int,
        session_code: str,
        sql_where: str = "1=1",
        params: Optional[List[Any]] = None,
        limit: Optional[int] = None,
    ) -> pd.DataFrame:
        p = self.telemetry_path(season, round_number, session_code)
        if not p.exists():
            return pd.DataFrame()
        lim_clause = f" LIMIT {int(limit)}" if limit else ""
        with self._lock, self._connect() as conn:
            return conn.execute(
                f"SELECT * FROM read_parquet(?) WHERE {sql_where}{lim_clause}",
                [str(p), *(params or [])],
            ).df()
