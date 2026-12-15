# Architecture
React/Vite frontend calls a local Python HTTP API. SQLite holds cached source envelopes, normalized Jolpica race records and durable job execution state. research/ provides independent reproducible public-source ingestion; JSON race artifacts are read by /api/research. This separation permits replacing the frontend without changing acquisition.

Layers: source adapters → persistent cache → normalized race data → derived analytics → HTTP JSON → presentation. SQLite is sufficient for the current small local archive; Parquet/DuckDB partitioned telemetry and a production background queue are future work. No trained predictive model is shipped.

Research schema: season, round, session_key, source_url, laps, stints, weather, race_control, drivers, pit, geometry, telemetry, degradation, missing. Geometry contains sampled source X/Y/Z and time; these are racing-line coordinates, not surveyed boundaries. Missing corners remain an empty list and must not be rendered as zero measured corners.
