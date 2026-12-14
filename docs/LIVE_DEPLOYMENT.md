# Live Telemetry & 2027-Season Deployment Guide

## 1. Provider-Agnostic Streaming Architecture
`LiveStreamProvider` decouples real-time ingestion from downstream state reduction (`LiveStreamProcessor`):
- **`OpenF1LiveProvider`**: Incremental `date>` cursor polling across `/position`, `/intervals`, `/race_control`, `/weather`, supporting optional `OPENF1_API_KEY` Bearer authentication via `.env`.
- **`HistoricalStreamEmulator`**: Replays genuine historical sessions at `0.5x–120x` speed with fault injection (`outage_active`, `duplicate_rate`, `out_of_order_rate`, `drop_rate`) to validate resilience prior to live race weekends.

## 2. Season-Aware Regulations (`2022–2027+`)
`WeekendDetector` adapts overtaking-assistance semantics by regulation era (`DRS` for 2022–2025 vs `MANUAL_OVERRIDE_MODE_AND_ACTIVE_AERO` for 2026+) without hardcoded calendars or driver rosters.

## 3. Verification Boundaries
- **Verified without live F1 weekend**: Deduplication, out-of-order rejection, provider outage `DISCONNECTED` -> recovery transitions, prospective forecast logging, WebSocket/SSE streaming, and end-to-end UI updates via `HistoricalStreamEmulator`.
- **Requires live F1 session**: Real-world external provider jitter/latency SLA and authenticated `OPENF1_API_KEY` WebSocket/MQTT throughput during an active Grand Prix.
