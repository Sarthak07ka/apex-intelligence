# Historical Data Coverage & Missingness Report (2022–2026)

Generated from live unified stores (`data/apex_analytical.duckdb`, `data/apex_ops.db`, `data/parquet/telemetry/`).
Full per-race machine-readable matrix stored in [`registry/historical_coverage_report.json`](../registry/historical_coverage_report.json).

## 1. Season x Channel Coverage Matrix

| Season | Calendared GPs | Race Results | Laps + Tyres + Sectors | Race Control | Weather | Car + Location Telemetry (Parquet) | Total Laps | Telemetry Rows | Codex Holdout Races |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **2022** | 22 | 22 | 22 / 22 (`100%`) | 22 | 22 | 0 / 22 (`LAP_SUPPORTED`) | 23,577 | 0 | 0 |
| **2023** | 22 | 22 | 22 / 22 (`100%`) | 22 | 22 | **22 / 22 (`100%`)** | 24,479 | 8,081,247 | 0 |
| **2024** | 24 | 24 | 24 / 24 (`100%`) | 24 | 24 | **24 / 24 (`100%`)** | 26,629 | 8,267,184 | 0 |
| **2025** | 24 | 23 | 24 / 24 (`100%`) | 24 | 24 | 3 / 24 | 26,265 | 1,031,340 | 2 (`R23–R24`) |
| **2026** | 23 | 23 | 8 / 23 (completed) | 8 | 8 | 1 / 8 | 9,329 | 342,870 | 23 (8 with laps) |
| **Total** | **115** | **114** | **100** | **100** | **100** | **50** (`173.42 MB`) | **110,279** | **17,722,641** | — |

## 2. Analytical Corpus Summary

- **Competitive Encounters**: `11,851` discrete non-pit encounters (`<= 2.2s` entry threshold).
- **Position Swaps & Overtakes**: `16,963` swaps classified into `3,780 GENUINE_ON_TRACK`, `11,683 PIT_CYCLE`, `815 OPENING_LAP`, `472 SC_VSC_EXCHANGE`, `92 RETIREMENT`, `69 TEMPORARY_EXCHANGE`, `47 POSITION_RETURNED`, and `5 UNRESOLVED`.
- **Incidents**: `1,065` exposure-indexed race control/safety/off-track incidents.
- **Circuit Intelligence**: `51` circuit layout versions and `829` corner-level speed/overtake metrics across all telemetry-backed rounds.
- **Driver Season Profiles**: `114` hierarchical profiles.

## 3. Data Quality & Telemetry Missingness Verification

Across all **50** telemetry-backed Parquet races (`17,722,641` rows):
- Missing telemetry is strictly preserved as `NaN` / nullable `Int16` / nullable `boolean` (never substituted with `0` speed, `False` brake, or `0` gear).
- Cumulative `distance_m` integration resets whenever sampling gaps exceed `3.0s`, and positional XY interpolation refuses to bridge telemetry outages exceeding `2.5s`.
- Measured per-race missingness across all 50 Parquet sessions: mean `speed_nan_pct = 0.0%`, mean `brake_nan_pct = 0.0%`, and mean `xy_nan_pct = 0.005%` (non-zero preserved outages observed up to `0.07%` in `2024 R24`, `0.05%` in `2024 R23`, `0.03%` in `2024 R11/R21`, and `0.01%` in 7 additional rounds).
- **Pre-race scheduled distance**: `races.total_laps` strictly uses FIA 305km / Monaco 260km pre-race scheduled lap counts (e.g. `2022 R18` Suzuka preserves `scheduled_total_laps = 53` despite `actual_completed_laps = 29`; `2025 R11` preserves `71` vs `70`).
- **Known Coverage Gaps**:
  1. `2022` season lacks public 3.7 Hz telemetry streams (`0/22` telemetry Parquet; `22/22` have FastF1 timing/sectors/tyres/weather/RC).
  2. `2025 R07` (Emilia Romagna GP) has `1,207` laps/RC/weather rows via OpenF1 while `session_results` has `0` rows.
  3. `21/24` 2025 rounds and `7/8` processed 2026 rounds currently lack full telemetry Parquet (can be expanded deterministically in batches via `backend/scripts/expand_historical_coverage.py`).
