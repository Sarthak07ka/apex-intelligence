from __future__ import annotations

SCHEMA_VERSION = 2

SQLITE_DDL = """
PRAGMA journal_mode = WAL;
PRAGMA synchronous = NORMAL;
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_migrations (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS acquisition_manifest (
    task_key TEXT PRIMARY KEY,
    source TEXT NOT NULL,
    season INTEGER NOT NULL,
    round_number INTEGER NOT NULL DEFAULT 0,
    session_code TEXT NOT NULL DEFAULT '',
    channel TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    failure_class TEXT,
    last_error TEXT,
    checksum TEXT,
    record_count INTEGER NOT NULL DEFAULT 0,
    bytes_size INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_manifest_status ON acquisition_manifest(status, season);

CREATE TABLE IF NOT EXISTS worker_heartbeats (
    worker_id TEXT PRIMARY KEY,
    worker_type TEXT NOT NULL,
    status TEXT NOT NULL,
    current_task TEXT,
    last_heartbeat TEXT NOT NULL,
    metrics_json TEXT NOT NULL DEFAULT '{}'
);

CREATE TABLE IF NOT EXISTS data_coverage (
    coverage_key TEXT PRIMARY KEY,
    season INTEGER NOT NULL,
    round_number INTEGER NOT NULL,
    race_name TEXT NOT NULL,
    circuit_id TEXT NOT NULL,
    session_code TEXT NOT NULL,
    channel TEXT NOT NULL,
    status TEXT NOT NULL,
    record_count INTEGER NOT NULL DEFAULT 0,
    expected_drivers INTEGER NOT NULL DEFAULT 20,
    covered_drivers INTEGER NOT NULL DEFAULT 0,
    sampling_hz REAL,
    readiness_tier TEXT NOT NULL,
    provenance TEXT NOT NULL,
    notes TEXT,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_coverage_season_round ON data_coverage(season, round_number, session_code);

CREATE TABLE IF NOT EXISTS circuits_registry (
    circuit_key TEXT PRIMARY KEY,
    circuit_id TEXT NOT NULL,
    layout_version TEXT NOT NULL,
    season_from INTEGER NOT NULL,
    season_to INTEGER NOT NULL,
    circuit_name TEXT NOT NULL,
    country TEXT NOT NULL,
    locality TEXT NOT NULL,
    length_m REAL,
    rotation_deg REAL DEFAULT 0.0,
    source TEXT NOT NULL,
    registration_uncertainty_m REAL,
    overtaking_assistance_type TEXT NOT NULL DEFAULT 'DRS',
    geometry_json TEXT NOT NULL DEFAULT '[]',
    corners_json TEXT NOT NULL DEFAULT '[]',
    sectors_json TEXT NOT NULL DEFAULT '[]',
    pit_lane_json TEXT NOT NULL DEFAULT '[]',
    drs_zones_json TEXT NOT NULL DEFAULT '[]',
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_registry (
    model_id TEXT PRIMARY KEY,
    model_family TEXT NOT NULL,
    target TEXT NOT NULL,
    version TEXT NOT NULL,
    stage TEXT NOT NULL,
    metrics_json TEXT NOT NULL,
    release_gate_passed INTEGER NOT NULL DEFAULT 0,
    leakage_audit_passed INTEGER NOT NULL DEFAULT 0,
    artifact_path TEXT,
    feature_schema_json TEXT NOT NULL DEFAULT '[]',
    notes TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS prospective_forecasts (
    forecast_id TEXT PRIMARY KEY,
    mode TEXT NOT NULL,
    model_id TEXT NOT NULL,
    season INTEGER NOT NULL,
    round_number INTEGER NOT NULL,
    session_code TEXT NOT NULL,
    prediction_ts TEXT NOT NULL,
    lap_number INTEGER,
    horizon TEXT NOT NULL,
    subject_key TEXT NOT NULL,
    predicted_prob REAL,
    predicted_value REAL,
    ci_low REAL,
    ci_high REAL,
    features_json TEXT NOT NULL DEFAULT '{}',
    outcome_observed INTEGER NOT NULL DEFAULT 0,
    outcome_value REAL,
    brier_score REAL,
    abs_error REAL,
    scored_at TEXT,
    prev_hash TEXT,
    record_hash TEXT,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_forecasts_race ON prospective_forecasts(season, round_number, model_id);

CREATE TABLE IF NOT EXISTS research_findings (
    finding_id TEXT PRIMARY KEY,
    title TEXT NOT NULL,
    category TEXT NOT NULL,
    question TEXT NOT NULL,
    executive_summary TEXT NOT NULL,
    methodology TEXT NOT NULL,
    dataset_scope TEXT NOT NULL,
    sample_size INTEGER NOT NULL,
    statistical_assumptions TEXT NOT NULL,
    results_json TEXT NOT NULL,
    uncertainty_json TEXT NOT NULL,
    supporting_evidence_json TEXT NOT NULL,
    alternative_explanations TEXT NOT NULL,
    limitations TEXT NOT NULL,
    practical_implications TEXT NOT NULL,
    validation_status TEXT NOT NULL,
    repro_command TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS adjudicated_overtakes (
    case_id TEXT PRIMARY KEY,
    season INTEGER NOT NULL,
    round_number INTEGER NOT NULL,
    lap INTEGER NOT NULL,
    attacker TEXT NOT NULL,
    defender TEXT NOT NULL,
    ground_truth_label TEXT NOT NULL,
    split TEXT NOT NULL,
    notes TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS saved_workspaces (
    workspace_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    config_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS live_alerts (
    alert_id TEXT PRIMARY KEY,
    session_key TEXT NOT NULL,
    alert_type TEXT NOT NULL,
    severity TEXT NOT NULL,
    driver_code TEXT,
    title TEXT NOT NULL,
    message TEXT NOT NULL,
    evidence_json TEXT NOT NULL DEFAULT '{}',
    acknowledged INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
"""
