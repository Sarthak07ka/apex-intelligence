# APEX Intelligence — System Architecture

## 1. Overview
APEX Intelligence is an integrated Formula 1 historical intelligence, predictive analytics, counterfactual strategy simulation, and real-time streaming decision-support platform.

## 2. Three Operating Modes (Shared Core)
1. **Historical Intelligence**: 2022–2026 completed Grands Prix (Jolpica F1 classifications & 2022 laps + OpenF1 2023–2026 laps, stints, intervals, race control, weather, and 3.7 Hz car/location telemetry + MultiViewer circuit geometry).
2. **Live Race Intelligence**: Provider-agnostic streaming engine (`OpenF1LiveProvider` + `HistoricalStreamEmulator` with fault injection), deduplication, out-of-order protection, freshness & connection health state machine, live overtake radar, deduplicated evidence alerts, and immutable prospective forecast logging.
3. **Simulation Laboratory**: Deterministic + seeded Monte Carlo F1 race strategy simulator (`StrategySimulator`) and `VirtualPitWallEngine` combining point-in-time race state, overtake threat models, pit rejoin traffic windows, and counterfactual strategy ranking.

## 3. Storage Architecture
- **DuckDB + Apache Parquet (ZSTD)**: Partitioned telemetry (`data/parquet/telemetry/season=YYYY/round=RR/R.parquet`) and relational analytical tables (`races`, `sessions`, `session_results`, `laps`, `race_control`, `weather`, `competitive_encounters`, `overtakes`, `incidents`, `corner_metrics`, `driver_profiles`).
- **SQLite (WAL Mode)**: Operational ACID state (`acquisition_manifest`, `worker_heartbeats`, `data_coverage`, `circuits_registry`, `model_registry`, `prospective_forecasts`, `research_findings`, `saved_workspaces`, `live_alerts`).
