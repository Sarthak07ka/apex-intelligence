# Historical Data Coverage & Missingness Report (2022–2026)

Generated from live unified stores (`data/apex_analytical.duckdb`, `data/apex_ops.db`, `data/parquet/telemetry/`).
Full per-race machine-readable matrix stored in [`registry/historical_coverage_report.json`](../registry/historical_coverage_report.json).

## 1. Season x Channel Coverage Matrix

| Season | Calendared GPs | Race Results | Laps + Tyres + Sectors | Race Control | Weather | Car + Location Telemetry (Parquet) | Total Laps | Telemetry Rows | Quarantined Holdout Races |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **2022** | 22 | **22 / 22 (`100%`)** | **22 / 22 (`100%`)** | 22 | 22 | **22 / 22 (`100%`)** | 23,577 | 18,497,818 | 0 |
| **2023** | 22 | **22 / 22 (`100%`)** | **22 / 22 (`100%`)** | 22 | 22 | **22 / 22 (`100%`)** | 24,479 | 8,081,247 | 0 |
| **2024** | 24 | **24 / 24 (`100%`)** | **24 / 24 (`100%`)** | 24 | 24 | **24 / 24 (`100%`)** | 26,629 | 8,267,184 | 0 |
| **2025** | 24 | **24 / 24 (`100%`)** | **24 / 24 (`100%`)** | 24 | 24 | 3 / 24 | 26,265 | 1,031,340 | 2 (`R23–R24`) |
| **2026** | 23 | **23 / 23 (`100%`)** | **23 / 23 (`100%`)** | 23 | 23 | 1 / 23 | 26,907 | 342,870 | 23 (`R01–R23`) |
| **Total** | **115** | **115 (`100%`)** | **115 (`100%`)** | **115** | **115** | **72 / 115** | **127,857** | **36,220,459** | **25** |

## 2. Analytical Corpus Summary

- **Competitive Encounters**: `13,737` discrete non-pit encounters (`<= 2.2s` entry threshold).
- **Position Swaps & Overtakes**: `19,595` swaps (`4,494 GENUINE_ON_TRACK`, `5 UNRESOLVED`).
- **Incidents**: `1,238` exposure-indexed race control/safety/off-track incidents.
- **Circuit Intelligence**: `73` circuit layout records and `1,181` corner-level speed/overtake metrics.
- **Driver Season Profiles**: `114` hierarchical profiles.

## 3. Data Quality & Telemetry Missingness Verification

Across all **72** telemetry-backed Parquet races (`36,220,459` rows):
- Missing telemetry is strictly preserved as `NaN` / nullable `Int16` / nullable `boolean` (never substituted with `0` speed, `False` brake, or `0` gear).
- Cumulative `distance_m` integration resets whenever sampling gaps exceed `3.0s`, and positional XY interpolation refuses to bridge telemetry outages exceeding `2.5s` (`120m` in lap comparison).
- Measured per-race missingness across all 72 Parquet sessions: mean `speed_nan_pct = 0.0%`, mean `brake_nan_pct = 0.0%`, and mean `xy_nan_pct = 0.003%`.
- **Pre-race scheduled distance**: `races.total_laps` strictly uses FIA 305km / Monaco 260km pre-race scheduled lap counts.
- **Remaining Telemetry Acquisition**: `21/24` 2025 races (`R04–R24`) and `22/23` 2026 races (`R02–R23`) currently hold complete laps/stints/RC/weather/results and are staged for deterministic OpenF1 telemetry download (`expand_all_remaining_telemetry.py --phase openf1_tel`).
