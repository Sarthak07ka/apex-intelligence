# Programme 1 — Autonomous Discovery & Forensic Audit of Candidate Corner Anomalies

**Partition & Provenance:** Strictly read-only 90-race development partition (`2022-01` through `2025-22`, sealed 25-race Codex holdout `2025-23..2026-23` excluded). Reproducible module: [`p1_autonomous_discovery.py`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/research_programmes/p1_autonomous_discovery.py).

![Forensic Audit of M7 BY-FDR Candidate Anomalies](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/reports/figures/fig_p1_anomaly_taxonomy.png)

## 1. Abstract & Critical Conclusion

Reproducing V4.1 M7 (`AutomatedAnomalyDiscoveryEngine`, Hardin–Rocke affine-equivariant Fast-MCD F-test with Benjamini–Yekutieli FDR $\alpha = 0.05$ and within-race demeaning) on the **892** complete 4-feature corner-race records in our 90-race dev partition yields **55 candidate anomalies**. Forensic telemetry audit shows **none of the 55 M7 flags represent a validated standalone racing discovery as formulated**: **39 / 55 (`70.9%`)** are caused by an ungrouped-median data-quality defect in corner exit-speed calculation, **12 / 55 (`21.8%`)** reflect adjacent-corner braking-window collisions (`< 145 m` spacing), **3 / 55 (`5.5%`)** are within-race centering artifacts on static corner extremes, and **1 / 55 (`1.8%`)** reflects verified GP rainfall (`2022-18 suzuka_T10`). Moreover, **`611` of `1,503` dev corners (`40.7%`)**—predominantly fast corners (`median 220.0 km/h` vs `117.0 km/h` evaluated)—were silently skipped due to null `braking_peak_g`.

When evaluated with a statistically proper **leave-one-race-out Student-$t_{n-2}$ corner test** (`4.0 km/h` noise floor + BY-FDR across `n = 3..4` years per corner), **`0` of `892` corners reach BY-FDR `<= 0.05`** (reflecting genuine small-$df$ multiplicity power limits rather than true homogeneity—confirmed by wet-race speed drops in telemetry that must be pre-registered rather than post-hoc fished).

## 2. Exact Taxonomy of the 55 M7 Candidate Anomalies

| Forensic Category | Count | Share | Dominant Mechanism & Representative Cases |
|---|---:|---:|---|
| `DATA_QUALITY_ZERO_EXIT_GRID_POLLUTION` | **39** | **70.9%** | `exit_speed_p50 = 0.0 km/h` while `entry` is `83–253 km/h`: e.g. `2024-08_monaco_T2` (`d^2=136.42`), `2023-13_zandvoort_T8` (`105.73`), `2024-13/14_hungaroring_T14`, `2024-14_spa_T19`, `2024-24_yas_marina_T16`. |
| `STRUCTURAL_SEQUENTIAL_CORNER_OVERLAP` | **12** | **21.8%** | Corner spacing `< 145 m` causes `[d_c + 25, d_c + 130] m` exit zone to capture braking for Turn $c+1$: e.g. `bahrain_T9` (`2022–2025`, `exit = 85–89 km/h`), `yas_marina_T11` (`2022–2024`, `exit = 149–154 km/h`), `imola_T11`, `jeddah_T15`, `monaco_T11`, `catalunya_T1`. |
| `BASELINE_NORM_ARTIFACT_STATIC_CORNER_EXTREME` | **3** | **5.5%** | Extreme corners (`2025-03_suzuka_T15` 130R at `304 km/h`, `2024-04_suzuka_T1`, `2022-12_ricard_T3`) deviating $< 12\text{ km/h}$ from their own multi-year corner median. |
| `CONTEXTUAL_WET_WEATHER_SHIFT` | **1** | **1.8%** | `2022-18_suzuka_T10` during verified GP rainfall (`exit = 84 km/h`). |

### Root-Cause Telemetry Proof for the `0.0 km/h` Exit Bug

Unlike `min_speed_p50` (grouped per `(driver_code, lap_number)` first), `exit_speed_p50` took the **ungrouped sample median** over all rows in `[cdist+25, cdist+130] m`, letting thousands of stationary `lap_number = 1` pre-race grid / red-flag `0 km/h` samples dominate flying laps (`speed_kmh >= 20`, `lap_number >= 2`):

| Record ID | Exit Window Samples | Zero-Speed Sample Share | Stored Ungrouped `exit_p50` | Repaired Flying Driver-Lap `exit_p50` |
|---|---:|---:|---:|---:|
| `2024-13_hungaroring_T14` | 25,465 | `72.65%` | `0.0 km/h` | **`158.5 km/h`** |
| `2024-14_spa_T19` | 38,303 | `84.78%` | `0.0 km/h` | **`134.0 km/h`** |
| `2024-08_monaco_T2` | 53,896 | `91.05%` | `0.0 km/h` | **`191.5 km/h`** |
| `2024-24_yas_marina_T16` | 37,391 | `84.17%` | `0.0 km/h` | **`154.0 km/h`** |

## 3. Why Proper LOO Student-$t$ Multiplicity Yields `0` Discovery Hits

Evaluating each corner against its remaining `n - 1` seasons using a Student-$t_{df}$ LOO test (`df = 2..3`) with `BY-FDR` adjustment across all corners yields **`0` FDR-significant anomalies (`by_q <= 0.05`)** across both dry and wet subsets. Unlike an anti-conservative Normal CDF (`raw_p = 0`), a legitimate $t_{df=2}$ test has too few degrees of freedom per individual corner across 600+ tests under Benjamini–Yekutieli dependence weighting ($\sum 1/i \approx 7.0$). Meaningful motorsport anomaly screening therefore requires either **circuit-family pooling** or **pre-registered geometry audits** (e.g., testing 2022 vs 2023–2025 track registration at `catalunya`, `interlagos`, and `jeddah T22` directly via Procrustes RMSD $< 15\text{ m}$).

## 4. Falsifiable Pre-Registered Confirmation Tests

1. **H1-A (Telemetry Aggregation Fix):** Computing `entry/min/exit` exclusively over `(lap_number >= 2) & (speed_kmh >= 20)` grouped per `(driver_code, lap_number)` reduces zero-exit anomalies from `39/892` to `0`.
2. **H1-B (Dynamic Window Truncation):** Clipping corner exit windows at $\min(d_c + 130\text{ m}, d_c + 0.5(d_{c+1}-d_c))$ eliminates all `12` sequential-corner overlap false positives.
3. **H1-C (Procrustes Layout Gate):** Any multi-year corner shift between FastF1 2022 and MultiViewer 2023–2025 must pass `registration_RMSD < 15 m` before being attributed to tyre/aero physics rather than map registration offset.
