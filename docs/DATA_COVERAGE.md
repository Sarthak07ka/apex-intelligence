# Historical Data Coverage & Missingness Report (2022–2026)

Generated from live unified stores (`data/apex_analytical.duckdb`, `data/apex_ops.db`, `data/parquet/telemetry/`).
Full per-race machine-readable matrix stored in [`registry/historical_coverage_report.json`](../registry/historical_coverage_report.json).

## 1. Season x Channel Coverage Matrix

| Season | Calendared GPs | Race Results | Laps + Tyres + Sectors | Race Control | Weather | Car + Location Telemetry (Parquet) | Total Laps | Telemetry Rows | Quarantined Holdout Races |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **2022** | 22 | **22 / 22 (`100%`)** | **22 / 22 (`100%`)** | 22 | 22 | **22 / 22 (`100%`)** | 23,577 | 18,497,818 | 0 |
| **2023** | 22 | **22 / 22 (`100%`)** | **22 / 22 (`100%`)** | 22 | 22 | **22 / 22 (`100%`)** | 24,479 | 8,081,247 | 0 |
| **2024** | 24 | **24 / 24 (`100%`)** | **24 / 24 (`100%`)** | 24 | 24 | **24 / 24 (`100%`)** | 26,629 | 8,267,184 | 0 |
| **2025** | 24 | **24 / 24 (`100%`)** | **24 / 24 (`100%`)** | 24 | 24 | **24 / 24 (`100%`)** | 26,265 | 8,188,978 | 2 (`R23–R24`) |
| **2026** | 23 | **23 / 23 (`100%`)** | **23 / 23 (`100%`)** | 23 | 23 | **23 / 23 (`100%`)** | 26,907 | 9,190,992 | 23 (`R01–R23`) |
| **Total** | **115** | **115 (`100%`)** | **115 (`100%`)** | **115** | **115** | **115 (`100%`)** | **127,857** | **52,226,219** | **25** |

## 2. Analytical Corpus Summary

- **Competitive Encounters**: `13,737` discrete non-pit encounters (`<= 2.2s` entry threshold).
- **Position Swaps & Overtakes**: `19,595` swaps (`4,499 GENUINE_ON_TRACK`, `13,205 PIT_CYCLE`, `978 OPENING_LAP`, `650 SC_VSC_EXCHANGE`, `96 RETIREMENT`, `95 TEMPORARY_EXCHANGE`, `72 POSITION_RETURNED`).
- **Incidents**: `1,238` exposure-indexed race control/safety/off-track incidents.
- **Circuit Intelligence**: `75` circuit layout records across `27` unique circuits (`0` missing corner geometry circuits; includes telemetry-sampled racing lines for `madring:2026.tel` and `sepang:2026.tel` with `15.0m` uncertainty) and `1,893` corner-level speed/overtake metrics spanning all `115/115` Grands Prix.
- **Driver Season Profiles**: `114` hierarchical profiles.

## 3. Data Quality & Telemetry Missingness Verification

Across all **115** telemetry-backed Parquet races (`52,226,219` rows):
- Missing telemetry is strictly preserved as `NaN` / nullable `Int16` / nullable `boolean` (never substituted with `0` speed, `False` brake, or `0` gear).
- Cumulative `distance_m` integration resets whenever sampling gaps exceed `3.0s`, and positional XY interpolation refuses to bridge telemetry outages exceeding `2.5s` (`120m` in lap comparison).
- Measured per-race missingness across all 115 Parquet sessions: mean `speed_nan_pct = 0.0000%`, mean `brake_nan_pct = 0.0000%`, and mean `xy_nan_pct = 0.7339%`.
- **Pre-race scheduled distance**: `races.total_laps` strictly uses FIA 305km / Monaco 260km pre-race scheduled lap counts.
