from __future__ import annotations

"""
Audited Tamper-Evident Append-Only Prospective Forecast Ledger with Merkle Inclusion Proofs
(Fixes Gemini V3 Audit Defect #19):

- Wraps every sqlite3 connection in `contextlib.closing(...)` so zero connections ever leak
  (`0` ResourceWarning).
- Guards write sequences (`_latest_hash + INSERT`) with both a threading.RLock and SQLite
  `BEGIN IMMEDIATE` transactions so concurrent writers maintain strict SHA-256 chain integrity.
- Preserves causal outcome timestamp check (`outcome_ts_s >= forecast_timestamp_s`), triggers,
  and O(log N) Merkle inclusion proof verification.
"""

import hashlib
import json
import sqlite3
import threading
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import numpy as np

GENESIS_HASH = "0" * 64

LEDGER_DDL = """
CREATE TABLE IF NOT EXISTS forecasts_append_only (
    seq_no INTEGER PRIMARY KEY AUTOINCREMENT,
    forecast_id TEXT NOT NULL UNIQUE,
    prev_entry_hash TEXT NOT NULL,
    entry_hash TEXT NOT NULL UNIQUE,
    feature_snapshot_hash TEXT NOT NULL,
    mode TEXT NOT NULL,
    session_id TEXT NOT NULL,
    model_version_id TEXT NOT NULL,
    deployment_role TEXT NOT NULL DEFAULT 'CHAMPION',
    task_name TEXT NOT NULL,
    dataset_provenance TEXT NOT NULL,
    forecast_timestamp_s REAL NOT NULL,
    horizon_description TEXT NOT NULL,
    target_entity_json TEXT NOT NULL,
    prediction_json TEXT NOT NULL,
    uncertainty_json TEXT NOT NULL,
    abstained INTEGER NOT NULL DEFAULT 0,
    abstention_reason TEXT,
    recorded_at_utc TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS forecast_outcomes_append_only (
    outcome_seq_no INTEGER PRIMARY KEY AUTOINCREMENT,
    forecast_id TEXT NOT NULL UNIQUE REFERENCES forecasts_append_only(forecast_id),
    prev_outcome_hash TEXT NOT NULL,
    outcome_hash TEXT NOT NULL UNIQUE,
    outcome_timestamp_s REAL,
    observed_outcome_json TEXT NOT NULL,
    scored_metrics_json TEXT NOT NULL,
    reconciled_at_utc TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS trg_forecasts_no_update BEFORE UPDATE ON forecasts_append_only
BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY_VIOLATION: forecasts_append_only cannot be updated'); END;
CREATE TRIGGER IF NOT EXISTS trg_forecasts_no_delete BEFORE DELETE ON forecasts_append_only
BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY_VIOLATION: forecasts_append_only cannot be deleted'); END;
CREATE TRIGGER IF NOT EXISTS trg_outcomes_no_update BEFORE UPDATE ON forecast_outcomes_append_only
BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY_VIOLATION: forecast_outcomes_append_only cannot be updated'); END;
CREATE TRIGGER IF NOT EXISTS trg_outcomes_no_delete BEFORE DELETE ON forecast_outcomes_append_only
BEGIN SELECT RAISE(ABORT, 'APPEND_ONLY_VIOLATION: forecast_outcomes_append_only cannot be deleted'); END;
"""


def _sha256_json(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def compute_merkle_root(hashes: List[str]) -> str:
    if not hashes:
        return GENESIS_HASH
    layer = list(hashes)
    while len(layer) > 1:
        if len(layer) % 2 == 1:
            layer.append(layer[-1])
        layer = [hashlib.sha256((layer[i] + layer[i + 1]).encode("utf-8")).hexdigest() for i in range(0, len(layer), 2)]
    return layer[0]


def generate_merkle_proof(hashes: List[str], index: int) -> List[Dict[str, str]]:
    if not (0 <= index < len(hashes)):
        raise IndexError("Index out of range for Merkle proof")
    proof: List[Dict[str, str]] = []
    layer = list(hashes)
    idx = index
    while len(layer) > 1:
        if len(layer) % 2 == 1:
            layer.append(layer[-1])
        if idx % 2 == 0:
            proof.append({"position": "right", "hash": layer[idx + 1]})
        else:
            proof.append({"position": "left", "hash": layer[idx - 1]})
        layer = [hashlib.sha256((layer[i] + layer[i + 1]).encode("utf-8")).hexdigest() for i in range(0, len(layer), 2)]
        idx //= 2
    return proof


def verify_merkle_proof(leaf_hash: str, proof: List[Dict[str, str]], expected_root: str) -> bool:
    cur = leaf_hash
    for step in proof:
        if step["position"] == "right":
            cur = hashlib.sha256((cur + step["hash"]).encode("utf-8")).hexdigest()
        else:
            cur = hashlib.sha256((step["hash"] + cur).encode("utf-8")).hexdigest()
    return cur == expected_root


class StandaloneSQLiteAdapter:
    """Thread-safe, leak-free SQLite adapter (explicit close on every connection)."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.write_lock = threading.RLock()
        with closing(self._open()) as c:
            c.execute("PRAGMA journal_mode = WAL;")
            c.execute("PRAGMA synchronous = NORMAL;")
            c.execute("PRAGMA busy_timeout = 30000;")
            c.executescript(LEDGER_DDL)
            c.commit()

    def _open(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA foreign_keys = ON;")
        return c

    def query_all(self, sql: str, params: tuple[Any, ...] = ()) -> List[Dict[str, Any]]:
        with closing(self._open()) as c:
            return [dict(r) for r in c.execute(sql, params).fetchall()]

    def query_one(self, sql: str, params: tuple[Any, ...] = ()) -> Optional[Dict[str, Any]]:
        with closing(self._open()) as c:
            r = c.execute(sql, params).fetchone()
            return dict(r) if r is not None else None

    def execute(self, sql: str, params: tuple[Any, ...] = ()) -> int:
        with self.write_lock, closing(self._open()) as c:
            cur = c.execute(sql, params)
            c.commit()
            return cur.rowcount


class ProspectiveForecastLedger:
    THREAT_MODEL = {
        "protects_against": [
            "Programmatic UPDATE/DELETE via SQLite BEFORE UPDATE/DELETE triggers.",
            "Direct row payload tampering via per-entry SHA-256 chain + Merkle root.",
            "Mid-chain insertion, deletion, or reordering.",
            "Post-hoc backdating of outcomes before forecast timestamp.",
        ],
        "does_not_protect_alone_against": [
            "Privileged root attacker dropping triggers and recomputing full chain without an external witness anchor.",
        ],
    }

    def __init__(self, db: StandaloneSQLiteAdapter | Any) -> None:
        self.db = db
        self._lock = getattr(db, "write_lock", threading.RLock())

    def _latest_f_hash_conn(self, conn: sqlite3.Connection) -> str:
        r = conn.execute("SELECT entry_hash FROM forecasts_append_only ORDER BY seq_no DESC LIMIT 1").fetchone()
        return str(r["entry_hash"]) if r else GENESIS_HASH

    def _latest_o_hash_conn(self, conn: sqlite3.Connection) -> str:
        r = conn.execute("SELECT outcome_hash FROM forecast_outcomes_append_only ORDER BY outcome_seq_no DESC LIMIT 1").fetchone()
        return str(r["outcome_hash"]) if r else GENESIS_HASH

    def record_forecast(
        self,
        forecast_id: str,
        mode: str,
        session_id: str,
        model_version_id: str,
        task_name: str,
        forecast_ts_s: float,
        horizon_description: str,
        target_entity: Dict[str, Any],
        feature_snapshot: Dict[str, Any],
        prediction: Dict[str, Any],
        uncertainty: Dict[str, Any],
        dataset_provenance: str = "OBSERVED",
        deployment_role: str = "CHAMPION",
        abstained: bool = False,
        abstention_reason: Optional[str] = None,
    ) -> Dict[str, str]:
        feat_h = _sha256_json(feature_snapshot)
        rec_at = datetime.now(timezone.utc).isoformat()
        with self._lock, closing(self.db._open()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                prev_h = self._latest_f_hash_conn(conn)
                body = {
                    "prev_entry_hash": prev_h,
                    "forecast_id": forecast_id,
                    "feature_snapshot_hash": feat_h,
                    "mode": mode,
                    "session_id": session_id,
                    "model_version_id": model_version_id,
                    "deployment_role": deployment_role,
                    "task_name": task_name,
                    "dataset_provenance": dataset_provenance,
                    "forecast_timestamp_s": round(float(forecast_ts_s), 4),
                    "horizon_description": horizon_description,
                    "target_entity": target_entity,
                    "prediction": prediction,
                    "uncertainty": uncertainty,
                    "abstained": int(abstained),
                    "abstention_reason": abstention_reason,
                    "recorded_at_utc": rec_at,
                }
                eh = _sha256_json(body)
                conn.execute(
                    "INSERT INTO forecasts_append_only(forecast_id, prev_entry_hash, entry_hash, feature_snapshot_hash, mode, session_id, model_version_id, deployment_role, task_name, dataset_provenance, forecast_timestamp_s, horizon_description, target_entity_json, prediction_json, uncertainty_json, abstained, abstention_reason, recorded_at_utc) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                    (
                        forecast_id, prev_h, eh, feat_h, mode, session_id, model_version_id, deployment_role,
                        task_name, dataset_provenance, round(float(forecast_ts_s), 4), horizon_description,
                        json.dumps(target_entity, sort_keys=True), json.dumps(prediction, sort_keys=True),
                        json.dumps(uncertainty, sort_keys=True), int(abstained), abstention_reason, rec_at,
                    ),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return {"forecast_id": forecast_id, "entry_hash": eh, "prev_entry_hash": prev_h, "feature_snapshot_hash": feat_h}

    def record_outcome(
        self, forecast_id: str, observed_outcome: Dict[str, Any], outcome_ts_s: Optional[float] = None
    ) -> Dict[str, Any]:
        with self._lock, closing(self.db._open()) as conn:
            conn.execute("BEGIN IMMEDIATE")
            try:
                row = conn.execute("SELECT * FROM forecasts_append_only WHERE forecast_id = ?", (forecast_id,)).fetchone()
                if not row:
                    raise KeyError(f"Forecast {forecast_id} not found")
                if outcome_ts_s is not None and float(outcome_ts_s) < float(row["forecast_timestamp_s"]):
                    raise ValueError(f"Causal ledger violation: outcome_ts_s ({outcome_ts_s}) precedes forecast_timestamp_s ({row['forecast_timestamp_s']}).")
                pred = json.loads(row["prediction_json"])
                metrics: Dict[str, Any] = {}
                if not row["abstained"] and "probability" in pred and pred["probability"] is not None and "converted" in observed_outcome:
                    p, y = float(pred["probability"]), int(observed_outcome["converted"])
                    pc = max(1e-6, min(1.0 - 1e-6, p))
                    metrics = {"brier_score": round((p - y) ** 2, 4), "log_loss": round(-(y * float(np.log(pc)) + (1 - y) * float(np.log(1 - pc))), 4)}
                prev_h = self._latest_o_hash_conn(conn)
                rec_at = datetime.now(timezone.utc).isoformat()
                oh = _sha256_json(
                    {
                        "prev_outcome_hash": prev_h,
                        "forecast_id": forecast_id,
                        "outcome_timestamp_s": outcome_ts_s,
                        "observed_outcome": observed_outcome,
                        "scored_metrics": metrics,
                        "reconciled_at_utc": rec_at,
                    }
                )
                conn.execute(
                    "INSERT INTO forecast_outcomes_append_only(forecast_id, prev_outcome_hash, outcome_hash, outcome_timestamp_s, observed_outcome_json, scored_metrics_json, reconciled_at_utc) VALUES (?,?,?,?,?,?,?)",
                    (forecast_id, prev_h, oh, outcome_ts_s, json.dumps(observed_outcome, sort_keys=True), json.dumps(metrics, sort_keys=True), rec_at),
                )
                conn.commit()
            except Exception:
                conn.rollback()
                raise
        return {"forecast_id": forecast_id, "outcome_hash": oh, "scored_metrics": metrics}

    def get_merkle_proof_for_forecast(self, forecast_id: str) -> Dict[str, Any]:
        rows = self.db.query_all("SELECT forecast_id, entry_hash FROM forecasts_append_only ORDER BY seq_no ASC")
        hashes = [r["entry_hash"] for r in rows]
        idx = next((i for i, r in enumerate(rows) if r["forecast_id"] == forecast_id), None)
        if idx is None:
            raise KeyError(f"Forecast {forecast_id} not found")
        root = compute_merkle_root(hashes)
        proof = generate_merkle_proof(hashes, idx)
        return {"forecast_id": forecast_id, "leaf_hash": hashes[idx], "merkle_root": root, "proof": proof, "verified": verify_merkle_proof(hashes[idx], proof, root)}

    def verify_chain_integrity(self) -> Dict[str, Any]:
        f_rows = self.db.query_all("SELECT * FROM forecasts_append_only ORDER BY seq_no ASC")
        o_rows = self.db.query_all("SELECT * FROM forecast_outcomes_append_only ORDER BY outcome_seq_no ASC")
        anomalies, exp_p, f_hashes = [], GENESIS_HASH, []
        for r in f_rows:
            if r["prev_entry_hash"] != exp_p:
                anomalies.append(f"Forecast link break at seq_no={r['seq_no']} ({r['forecast_id']})")
            body = {
                "prev_entry_hash": r["prev_entry_hash"],
                "forecast_id": r["forecast_id"],
                "feature_snapshot_hash": r["feature_snapshot_hash"],
                "mode": r["mode"],
                "session_id": r["session_id"],
                "model_version_id": r["model_version_id"],
                "deployment_role": r["deployment_role"],
                "task_name": r["task_name"],
                "dataset_provenance": r["dataset_provenance"],
                "forecast_timestamp_s": round(float(r["forecast_timestamp_s"]), 4),
                "horizon_description": r["horizon_description"],
                "target_entity": json.loads(r["target_entity_json"]),
                "prediction": json.loads(r["prediction_json"]),
                "uncertainty": json.loads(r["uncertainty_json"]),
                "abstained": int(r["abstained"]),
                "abstention_reason": r["abstention_reason"],
                "recorded_at_utc": r["recorded_at_utc"],
            }
            if _sha256_json(body) != r["entry_hash"]:
                anomalies.append(f"Forecast payload tampered at seq_no={r['seq_no']} ({r['forecast_id']})")
            exp_p = r["entry_hash"]
            f_hashes.append(r["entry_hash"])
        exp_op, o_hashes = GENESIS_HASH, []
        for r in o_rows:
            if r["prev_outcome_hash"] != exp_op:
                anomalies.append(f"Outcome link break at outcome_seq_no={r['outcome_seq_no']}")
            body = {
                "prev_outcome_hash": r["prev_outcome_hash"],
                "forecast_id": r["forecast_id"],
                "outcome_timestamp_s": r["outcome_timestamp_s"],
                "observed_outcome": json.loads(r["observed_outcome_json"]),
                "scored_metrics": json.loads(r["scored_metrics_json"]),
                "reconciled_at_utc": r["reconciled_at_utc"],
            }
            if _sha256_json(body) != r["outcome_hash"]:
                anomalies.append(f"Outcome payload tampered at outcome_seq_no={r['outcome_seq_no']}")
            exp_op = r["outcome_hash"]
            o_hashes.append(r["outcome_hash"])
        return {
            "chain_valid": len(anomalies) == 0,
            "forecasts_checked": len(f_rows),
            "outcomes_checked": len(o_rows),
            "forecast_merkle_root": compute_merkle_root(f_hashes),
            "outcome_merkle_root": compute_merkle_root(o_hashes),
            "anomalies": anomalies,
            "threat_model": self.THREAT_MODEL,
        }
