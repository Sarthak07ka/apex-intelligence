# Historical Data Coverage & Provenance Methodology

## 1. Authoritative Data Sources
- **Jolpica F1 API** (`api.jolpi.ca/ergast/f1`): Official calendars, race results, qualifying classification (Q1/Q2/Q3), pit stops, and 2022 lap timings across all completed 2022–2026 Grands Prix.
- **OpenF1 API & Consistent Snapshots** (`api.openf1.org/v1`, read-only Codex snapshot archives, and Default Project 2024 read-only snapshot): 2023–2026+ sessions, drivers, lap/sector timings, tyre stints, pit durations, intervals, positions, FIA race control messages, weather, and 3.7 Hz `car_data` + `location` telemetry.
- **MultiViewer Circuit Geometry API** (`api.multiviewer.app/api/v1/circuits`): Track centerline coordinates `(x, y)`, track rotation, and numbered corner coordinates/angles.

## 2. Current Verified Corpus Scope
- **115 Grands Prix** (2022–2026) with classification results and session metadata (`230` sessions, `4,603` driver classification entries).
- **83 lap-processed races** (`91,243` indexed laps across `22/22` in 2022, `22/22` in 2023, `24/24` in 2024, `7` in 2025, `8` in 2026).
- **28 full high-frequency ZSTD Parquet telemetry races** (`97.22 MB`). Telemetry spans exceeding `2.5s` nearest-neighbor location distance preserve explicit `NaN` gaps (`provenance = "missing_loc_gap"`) instead of being interpolated across outages.

## 3. Readiness Tiers
- **`FULLY_SUPPORTED`**: Results, laps/stints/intervals, race control, weather, circuit geometry, and high-frequency car/location telemetry Parquet available.
- **`PARTIALLY_SUPPORTED`**: Results, laps, stints, and intervals available (telemetry Parquet not downloaded for this round).
- **`METADATA_ONLY`**: Calendar, qualifying, and official race classification available (e.g., 2025 R06–R22).

All endpoints and UI panels report exact readiness tiers and sample sizes; missing telemetry or timing channels remain explicit (`NaN` / indicator flags) rather than fabricated synthetic values.
