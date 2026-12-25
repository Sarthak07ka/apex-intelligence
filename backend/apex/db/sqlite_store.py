from __future__ import annotations

import json
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional

from apex.config import settings
from apex.db.schemas import SCHEMA_VERSION, SQLITE_DDL
from apex.v2_interfaces import HashChainedLedger


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SQLiteStore:
    """Thread-safe SQLite WAL operational store for manifests, coverage, models, forecasts, and research."""

    def __init__(self, db_path: Optional[Path] = None) -> None:
        self.db_path = Path(db_path or settings.sqlite_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._write_lock = threading.RLock()
        self._init_db()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self.connection() as conn:
            conn.executescript(SQLITE_DDL)
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(prospective_forecasts)").fetchall()}
            if "prev_hash" not in cols:
                conn.execute("ALTER TABLE prospective_forecasts ADD COLUMN prev_hash TEXT")
            if "record_hash" not in cols:
                conn.execute("ALTER TABLE prospective_forecasts ADD COLUMN record_hash TEXT")
            # Enforce unique prev_hash idempotently when existing data has no forked links
            dup = conn.execute(
                """
                SELECT 1 FROM prospective_forecasts
                WHERE prev_hash IS NOT NULL
                GROUP BY prev_hash
                HAVING COUNT(*) > 1
                LIMIT 1
                """
            ).fetchone()
            if not dup:
                conn.execute(
                    """
                    CREATE UNIQUE INDEX IF NOT EXISTS idx_prospective_forecasts_prev_hash
                    ON prospective_forecasts(prev_hash)
                    WHERE prev_hash IS NOT NULL
                    """
                )
            existing = conn.execute(
                "SELECT version FROM schema_migrations WHERE version = ?",
                (SCHEMA_VERSION,),
            ).fetchone()
            if not existing:
                conn.execute(
                    "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
                    (SCHEMA_VERSION, utc_now_iso()),
                )

    def upsert_manifest(
        self,
        task_key: str,
        source: str,
        season: int,
        round_number: int,
        session_code: str,
        channel: str,
        status: str,
        attempts: int = 1,
        failure_class: Optional[str] = None,
        last_error: Optional[str] = None,
        checksum: Optional[str] = None,
        record_count: int = 0,
        bytes_size: int = 0,
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO acquisition_manifest (
                    task_key, source, season, round_number, session_code, channel,
                    status, attempts, failure_class, last_error, checksum,
                    record_count, bytes_size, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(task_key) DO UPDATE SET
                    status = excluded.status,
                    attempts = excluded.attempts,
                    failure_class = excluded.failure_class,
                    last_error = excluded.last_error,
                    checksum = COALESCE(excluded.checksum, acquisition_manifest.checksum),
                    record_count = excluded.record_count,
                    bytes_size = excluded.bytes_size,
                    updated_at = excluded.updated_at
                """,
                (
                    task_key,
                    source,
                    season,
                    round_number,
                    session_code,
                    channel,
                    status,
                    attempts,
                    failure_class,
                    last_error,
                    checksum,
                    record_count,
                    bytes_size,
                    utc_now_iso(),
                ),
            )

    def get_manifest_entry(self, task_key: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM acquisition_manifest WHERE task_key = ?", (task_key,)
            ).fetchone()
            return dict(row) if row else None

    def list_manifest(
        self, season: Optional[int] = None, status: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM acquisition_manifest WHERE 1=1"
        params: List[Any] = []
        if season is not None:
            query += " AND season = ?"
            params.append(season)
        if status is not None:
            query += " AND status = ?"
            params.append(status)
        query += " ORDER BY season, round_number, session_code, channel"
        with self.connection() as conn:
            rows = conn.execute(query, params).fetchall()
            return [dict(r) for r in rows]

    def reclaim_stale_manifest_running(self, max_age_s: int = 1800) -> int:
        """Expire stale RUNNING manifest leases back to FAILED/TRANSIENT so workers can retry."""
        now_dt = datetime.now(timezone.utc)
        reclaimed = 0
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT task_key, updated_at FROM acquisition_manifest WHERE status = 'RUNNING'"
            ).fetchall()
            stale_keys: List[str] = []
            for r in rows:
                raw_ts = str(r["updated_at"] or "")
                try:
                    ts = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                    if ts.tzinfo is None:
                        ts = ts.replace(tzinfo=timezone.utc)
                except ValueError:
                    stale_keys.append(str(r["task_key"]))
                    continue
                if (now_dt - ts).total_seconds() >= max_age_s:
                    stale_keys.append(str(r["task_key"]))
            if stale_keys:
                now_iso = utc_now_iso()
                conn.executemany(
                    """
                    UPDATE acquisition_manifest
                    SET status = 'FAILED',
                        failure_class = 'TRANSIENT',
                        last_error = ?,
                        updated_at = ?
                    WHERE task_key = ? AND status = 'RUNNING'
                    """,
                    [(f"Stale RUNNING lease expired (>{max_age_s}s)", now_iso, k) for k in stale_keys],
                )
                reclaimed = len(stale_keys)
        return reclaimed

    def record_heartbeat(
        self,
        worker_id: str,
        worker_type: str,
        status: str,
        current_task: Optional[str] = None,
        metrics: Optional[Dict[str, Any]] = None,
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO worker_heartbeats (
                    worker_id, worker_type, status, current_task, last_heartbeat, metrics_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(worker_id) DO UPDATE SET
                    status = excluded.status,
                    current_task = excluded.current_task,
                    last_heartbeat = excluded.last_heartbeat,
                    metrics_json = excluded.metrics_json
                """,
                (
                    worker_id,
                    worker_type,
                    status,
                    current_task,
                    utc_now_iso(),
                    json.dumps(metrics or {}),
                ),
            )

    def list_workers(self) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM worker_heartbeats ORDER BY last_heartbeat DESC"
            ).fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["metrics"] = json.loads(d.pop("metrics_json", "{}") or "{}")
                out.append(d)
            return out

    def upsert_coverage(
        self,
        season: int,
        round_number: int,
        race_name: str,
        circuit_id: str,
        session_code: str,
        channel: str,
        status: str,
        record_count: int,
        expected_drivers: int,
        covered_drivers: int,
        sampling_hz: Optional[float],
        readiness_tier: str,
        provenance: str,
        notes: str = "",
    ) -> None:
        key = f"{season}:{round_number:02d}:{session_code}:{channel}"
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO data_coverage (
                    coverage_key, season, round_number, race_name, circuit_id,
                    session_code, channel, status, record_count, expected_drivers,
                    covered_drivers, sampling_hz, readiness_tier, provenance, notes, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(coverage_key) DO UPDATE SET
                    race_name = excluded.race_name,
                    circuit_id = excluded.circuit_id,
                    status = excluded.status,
                    record_count = excluded.record_count,
                    expected_drivers = excluded.expected_drivers,
                    covered_drivers = excluded.covered_drivers,
                    sampling_hz = excluded.sampling_hz,
                    readiness_tier = excluded.readiness_tier,
                    provenance = excluded.provenance,
                    notes = excluded.notes,
                    updated_at = excluded.updated_at
                """,
                (
                    key,
                    season,
                    round_number,
                    race_name,
                    circuit_id,
                    session_code,
                    channel,
                    status,
                    record_count,
                    expected_drivers,
                    covered_drivers,
                    sampling_hz,
                    readiness_tier,
                    provenance,
                    notes,
                    utc_now_iso(),
                ),
            )

    def get_coverage(self, season: Optional[int] = None) -> List[Dict[str, Any]]:
        query = "SELECT * FROM data_coverage WHERE 1=1"
        params: List[Any] = []
        if season is not None:
            query += " AND season = ?"
            params.append(season)
        query += " ORDER BY season DESC, round_number ASC, session_code, channel"
        with self.connection() as conn:
            return [dict(r) for r in conn.execute(query, params).fetchall()]

    def upsert_circuit(self, circuit: Dict[str, Any]) -> None:
        key = f"{circuit['circuit_id']}:{circuit['layout_version']}"
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO circuits_registry (
                    circuit_key, circuit_id, layout_version, season_from, season_to,
                    circuit_name, country, locality, length_m, rotation_deg, source,
                    registration_uncertainty_m, overtaking_assistance_type,
                    geometry_json, corners_json, sectors_json, pit_lane_json, drs_zones_json, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(circuit_key) DO UPDATE SET
                    season_to = MAX(circuits_registry.season_to, excluded.season_to),
                    length_m = COALESCE(excluded.length_m, circuits_registry.length_m),
                    rotation_deg = excluded.rotation_deg,
                    source = excluded.source,
                    registration_uncertainty_m = excluded.registration_uncertainty_m,
                    geometry_json = CASE WHEN length(excluded.geometry_json) > 2 THEN excluded.geometry_json ELSE circuits_registry.geometry_json END,
                    corners_json = CASE WHEN length(excluded.corners_json) > 2 THEN excluded.corners_json ELSE circuits_registry.corners_json END,
                    sectors_json = CASE WHEN length(excluded.sectors_json) > 2 THEN excluded.sectors_json ELSE circuits_registry.sectors_json END,
                    pit_lane_json = CASE WHEN length(excluded.pit_lane_json) > 2 THEN excluded.pit_lane_json ELSE circuits_registry.pit_lane_json END,
                    drs_zones_json = CASE WHEN length(excluded.drs_zones_json) > 2 THEN excluded.drs_zones_json ELSE circuits_registry.drs_zones_json END,
                    updated_at = excluded.updated_at
                """,
                (
                    key,
                    circuit["circuit_id"],
                    circuit["layout_version"],
                    circuit["season_from"],
                    circuit["season_to"],
                    circuit["circuit_name"],
                    circuit["country"],
                    circuit["locality"],
                    circuit.get("length_m"),
                    circuit.get("rotation_deg", 0.0),
                    circuit["source"],
                    circuit.get("registration_uncertainty_m"),
                    circuit.get("overtaking_assistance_type", "DRS"),
                    json.dumps(circuit.get("geometry", [])),
                    json.dumps(circuit.get("corners", [])),
                    json.dumps(circuit.get("sectors", [])),
                    json.dumps(circuit.get("pit_lane", [])),
                    json.dumps(circuit.get("drs_zones", [])),
                    utc_now_iso(),
                ),
            )

    def list_circuits(self) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM circuits_registry ORDER BY circuit_name"
            ).fetchall()
            out = []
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
                out.append(d)
            return out

    def get_circuit(self, circuit_id: str, season: Optional[int] = None) -> Optional[Dict[str, Any]]:
        from apex.processing.canonical import normalize_circuit_id

        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM circuits_registry WHERE circuit_id = ?",
                (circuit_id,),
            ).fetchall()
            if not rows:
                norm_id = normalize_circuit_id(circuit_id)
                if norm_id and norm_id != circuit_id:
                    rows = conn.execute(
                        "SELECT * FROM circuits_registry WHERE circuit_id = ?",
                        (norm_id,),
                    ).fetchall()
            if not rows:
                return None

            def _score(r: sqlite3.Row) -> tuple:
                geom_raw = r["geometry_json"] or "[]"
                corners_raw = r["corners_json"] or "[]"
                has_geom = 1 if len(geom_raw) > 2 else 0
                has_corners = 1 if len(corners_raw) > 2 else 0
                s_from = int(r["season_from"]) if r["season_from"] is not None else 0
                s_to = int(r["season_to"]) if r["season_to"] is not None else 0
                if season is not None:
                    in_range = 1 if s_from <= season <= s_to else 0
                    if in_range:
                        dist = 0
                    elif season < s_from:
                        dist = s_from - season
                    else:
                        dist = season - s_to
                    # Prefer valid geometry over empty geometry stubs (e.g. spa:2022.v1),
                    # then prefer layouts covering the requested season.
                    return (has_geom, in_range, has_corners, -dist, s_to)
                return (has_geom, has_corners, s_to)

            row = max(rows, key=_score)
            d = dict(row)
            for col, target in [
                ("geometry_json", "geometry"),
                ("corners_json", "corners"),
                ("sectors_json", "sectors"),
                ("pit_lane_json", "pit_lane"),
                ("drs_zones_json", "drs_zones"),
            ]:
                d[target] = json.loads(d.pop(col) or "[]")
            return d

    def register_model(self, model: Dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO model_registry (
                    model_id, model_family, target, version, stage, metrics_json,
                    release_gate_passed, leakage_audit_passed, artifact_path,
                    feature_schema_json, notes, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(model_id) DO UPDATE SET
                    stage = excluded.stage,
                    metrics_json = excluded.metrics_json,
                    release_gate_passed = excluded.release_gate_passed,
                    leakage_audit_passed = excluded.leakage_audit_passed,
                    artifact_path = excluded.artifact_path,
                    feature_schema_json = excluded.feature_schema_json,
                    notes = excluded.notes
                """,
                (
                    model["model_id"],
                    model["model_family"],
                    model["target"],
                    model["version"],
                    model["stage"],
                    json.dumps(model["metrics"]),
                    1 if model.get("release_gate_passed") else 0,
                    1 if model.get("leakage_audit_passed") else 0,
                    model.get("artifact_path"),
                    json.dumps(model.get("feature_schema", [])),
                    model.get("notes", ""),
                    utc_now_iso(),
                ),
            )

    def list_models(self, target: Optional[str] = None) -> List[Dict[str, Any]]:
        query = "SELECT * FROM model_registry WHERE 1=1"
        params: List[Any] = []
        if target:
            query += " AND target = ?"
            params.append(target)
        query += " ORDER BY created_at DESC"
        with self.connection() as conn:
            out = []
            for r in conn.execute(query, params).fetchall():
                d = dict(r)
                d["metrics"] = json.loads(d.pop("metrics_json") or "{}")
                d["feature_schema"] = json.loads(d.pop("feature_schema_json") or "[]")
                d["release_gate_passed"] = bool(d["release_gate_passed"])
                d["leakage_audit_passed"] = bool(d["leakage_audit_passed"])
                out.append(d)
            return out

    def record_prospective_forecast(self, forecast: Dict[str, Any]) -> None:
        """Append-only cryptographic hash-chained forecast registration prior to outcome observation."""
        with self._write_lock:
            max_attempts = 10
            for attempt in range(max_attempts):
                conn = sqlite3.connect(
                    str(self.db_path),
                    timeout=30.0,
                    isolation_level=None,
                    check_same_thread=False,
                )
                conn.row_factory = sqlite3.Row
                try:
                    conn.execute("BEGIN IMMEDIATE")
                    exists = conn.execute(
                        "SELECT 1 FROM prospective_forecasts WHERE forecast_id = ?",
                        (forecast["forecast_id"],),
                    ).fetchone()
                    if exists:
                        conn.execute("COMMIT")
                        return
                    last_row = conn.execute(
                        "SELECT record_hash FROM prospective_forecasts WHERE record_hash IS NOT NULL ORDER BY rowid DESC LIMIT 1"
                    ).fetchone()
                    prev_hash = str(last_row["record_hash"]) if last_row else HashChainedLedger.GENESIS_HASH
                    rec_hash = HashChainedLedger.compute_record_hash(prev_hash, forecast)
                    conn.execute(
                        """
                        INSERT INTO prospective_forecasts (
                            forecast_id, mode, model_id, season, round_number, session_code,
                            prediction_ts, lap_number, horizon, subject_key,
                            predicted_prob, predicted_value, ci_low, ci_high,
                            features_json, outcome_observed, prev_hash, record_hash, created_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, ?, ?, ?)
                        """,
                        (
                            forecast["forecast_id"],
                            forecast["mode"],
                            forecast["model_id"],
                            forecast["season"],
                            forecast["round_number"],
                            forecast["session_code"],
                            forecast["prediction_ts"],
                            forecast.get("lap_number"),
                            forecast["horizon"],
                            forecast["subject_key"],
                            forecast.get("predicted_prob"),
                            forecast.get("predicted_value"),
                            forecast.get("ci_low"),
                            forecast.get("ci_high"),
                            json.dumps(forecast.get("features", {})),
                            prev_hash,
                            rec_hash,
                            utc_now_iso(),
                        ),
                    )
                    conn.execute("COMMIT")
                    return
                except sqlite3.OperationalError as exc:
                    try:
                        conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    msg = str(exc).lower()
                    if ("locked" in msg or "busy" in msg) and attempt + 1 < max_attempts:
                        time.sleep(min(0.25, 0.01 * (2 ** min(attempt, 5))))
                        continue
                    raise
                except sqlite3.IntegrityError:
                    try:
                        conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    if attempt + 1 < max_attempts:
                        time.sleep(min(0.1, 0.01 * (attempt + 1)))
                        continue
                    raise
                except Exception:
                    try:
                        conn.execute("ROLLBACK")
                    except sqlite3.Error:
                        pass
                    raise
                finally:
                    conn.close()

    def verify_forecast_hash_chain(self) -> Dict[str, Any]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM prospective_forecasts WHERE record_hash IS NOT NULL ORDER BY rowid ASC"
            ).fetchall()
            return HashChainedLedger.verify_chain([dict(r) for r in rows])

    def score_prospective_forecast(
        self,
        forecast_id: str,
        outcome_value: float,
        brier_score: Optional[float] = None,
        abs_error: Optional[float] = None,
    ) -> None:
        """Record observed outcome once horizon expires without altering predicted values."""
        with self.connection() as conn:
            conn.execute(
                """
                UPDATE prospective_forecasts
                SET outcome_observed = 1,
                    outcome_value = ?,
                    brier_score = ?,
                    abs_error = ?,
                    scored_at = ?
                WHERE forecast_id = ? AND outcome_observed = 0
                """,
                (outcome_value, brier_score, abs_error, utc_now_iso(), forecast_id),
            )

    def list_prospective_forecasts(
        self, mode: Optional[str] = None, limit: int = 200
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM prospective_forecasts WHERE 1=1"
        params: List[Any] = []
        if mode:
            query += " AND mode = ?"
            params.append(mode)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self.connection() as conn:
            out = []
            for r in conn.execute(query, params).fetchall():
                d = dict(r)
                d["features"] = json.loads(d.pop("features_json") or "{}")
                d["outcome_observed"] = bool(d["outcome_observed"])
                out.append(d)
            return out

    def upsert_research_finding(self, finding: Dict[str, Any]) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO research_findings (
                    finding_id, title, category, question, executive_summary,
                    methodology, dataset_scope, sample_size, statistical_assumptions,
                    results_json, uncertainty_json, supporting_evidence_json,
                    alternative_explanations, limitations, practical_implications,
                    validation_status, repro_command, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(finding_id) DO UPDATE SET
                    title = excluded.title,
                    executive_summary = excluded.executive_summary,
                    methodology = excluded.methodology,
                    dataset_scope = excluded.dataset_scope,
                    sample_size = excluded.sample_size,
                    results_json = excluded.results_json,
                    uncertainty_json = excluded.uncertainty_json,
                    supporting_evidence_json = excluded.supporting_evidence_json,
                    validation_status = excluded.validation_status
                """,
                (
                    finding["finding_id"],
                    finding["title"],
                    finding["category"],
                    finding["question"],
                    finding["executive_summary"],
                    finding["methodology"],
                    finding["dataset_scope"],
                    finding["sample_size"],
                    finding["statistical_assumptions"],
                    json.dumps(finding["results"]),
                    json.dumps(finding["uncertainty"]),
                    json.dumps(finding["supporting_evidence"]),
                    finding["alternative_explanations"],
                    finding["limitations"],
                    finding["practical_implications"],
                    finding["validation_status"],
                    finding["repro_command"],
                    utc_now_iso(),
                ),
            )

    def list_research_findings(self, category: Optional[str] = None) -> List[Dict[str, Any]]:
        query = "SELECT * FROM research_findings WHERE 1=1"
        params: List[Any] = []
        if category:
            query += " AND category = ?"
            params.append(category)
        query += " ORDER BY created_at DESC"
        with self.connection() as conn:
            out = []
            for r in conn.execute(query, params).fetchall():
                d = dict(r)
                d["results"] = json.loads(d.pop("results_json") or "{}")
                d["uncertainty"] = json.loads(d.pop("uncertainty_json") or "{}")
                d["supporting_evidence"] = json.loads(d.pop("supporting_evidence_json") or "[]")
                out.append(d)
            return out

    def save_workspace(self, workspace_id: str, name: str, description: str, config: Dict[str, Any]) -> None:
        now = utc_now_iso()
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO saved_workspaces (workspace_id, name, description, config_json, created_at, updated_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(workspace_id) DO UPDATE SET
                    name = excluded.name,
                    description = excluded.description,
                    config_json = excluded.config_json,
                    updated_at = excluded.updated_at
                """,
                (workspace_id, name, description, json.dumps(config), now, now),
            )

    def list_workspaces(self) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            out = []
            for r in conn.execute("SELECT * FROM saved_workspaces ORDER BY updated_at DESC").fetchall():
                d = dict(r)
                d["config"] = json.loads(d.pop("config_json") or "{}")
                out.append(d)
            return out

    def insert_alert(self, alert: Dict[str, Any]) -> bool:
        with self.connection() as conn:
            cur = conn.execute(
                """
                INSERT OR IGNORE INTO live_alerts (
                    alert_id, session_key, alert_type, severity, driver_code,
                    title, message, evidence_json, acknowledged, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0, ?)
                """,
                (
                    alert["alert_id"],
                    alert["session_key"],
                    alert["alert_type"],
                    alert["severity"],
                    alert.get("driver_code"),
                    alert["title"],
                    alert["message"],
                    json.dumps(alert.get("evidence", {})),
                    utc_now_iso(),
                ),
            )
            return cur.rowcount > 0

    def list_alerts(self, session_key: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        query = "SELECT * FROM live_alerts WHERE 1=1"
        params: List[Any] = []
        if session_key:
            query += " AND session_key = ?"
            params.append(session_key)
        query += " ORDER BY created_at DESC LIMIT ?"
        params.append(limit)
        with self.connection() as conn:
            out = []
            for r in conn.execute(query, params).fetchall():
                d = dict(r)
                d["evidence"] = json.loads(d.pop("evidence_json") or "{}")
                d["acknowledged"] = bool(d["acknowledged"])
                out.append(d)
            return out
