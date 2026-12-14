# Historical Data Coverage & Provenance Methodology

## 1. Authoritative Data Sources
- **Jolpica F1 API** (`api.jolpi.ca/ergast/f1`): Official calendars, race results, qualifying classification (Q1/Q2/Q3), pit stops, and 2022 lap timings across all completed 2022–2026 Grands Prix.
- **OpenF1 API** (`api.openf1.org/v1`): 2023–2026+ sessions, drivers, lap/sector timings, tyre stints, pit durations, live/historical intervals, positions, FIA race control messages, weather, and 3.7 Hz `car_data` + `location` telemetry.
- **MultiViewer Circuit Geometry API** (`api.multiviewer.app/api/v1/circuits`): Track centerline coordinates `(x, y)`, track rotation, and numbered corner coordinates/angles.
- **FastF1 (Optional)**: Supported automatically when `F1_USERNAME` & `F1_PASSWORD` credentials are configured in `.env`.

## 2. Readiness Tiers
- **`FULLY_SUPPORTED`**: Results, laps/stints/intervals, race control, weather, circuit geometry, and high-frequency car/location telemetry Parquet available.
- **`PARTIALLY_SUPPORTED`**: Results, laps, stints, and intervals available (telemetry Parquet not downloaded for this round).
- **`METADATA_ONLY`**: Calendar, qualifying, and official race classification available.

All endpoints and UI panels report exact readiness tiers and sample sizes; missing channels are never imputed with synthetic values.
