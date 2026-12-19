# APEX Intelligence — Flagship Scientific Research & Methodology Report

**Research Branch**: `research/flagship-scientific-programmes`  
**Isolated Data Corpus**: `ReadOnlyDevSandbox` — strictly **90 development Grands Prix (`2022-01..2025-22`)** with `90/90` full parquet telemetry races (`R.parquet`) and verified `DB_RACES_TOTAL_LAPS` pre-race distances (`44–78` laps; zero `58`-lap fallbacks). All **25 sealed Codex holdout races (`2025-23..2026-23`)** remain physically excluded.  
**Readiness Governance**: All four flagship modules remain strictly `RESEARCH_ONLY`.

---

## Programme 1 — Counterfactual Corner Performance (`research_flagship/p1_counterfactual_corner.py`)

### Scientific Question & Recovered Baseline
Can conditional counterfactual cornering trajectories (modifying entry speed, apex minimum speed, braking point, or exit traction) be simulated plausibly from public F1 telemetry without fabricating private car mass, aero $C_L/C_D$, tyre grip $\mu$, or ERS state-of-charge?

### Methodology
1. **SI Unit Normalization & 5 Hz Kinematics**: Converts FIA/FastF1/OpenF1 coordinates from raw decimetres ($0.1\text{ m}$) to SI metres (`x_m`, `y_m`), anchors cumulative OpenF1 race distances onto circuit centerline arc length $[0, L]$, and resamples onto a uniform $\Delta t = 0.20\text{ s}$ grid before order-3 Savitzky-Golay differentiation for $a_x(s)$ and path curvature $\kappa(s)$.
2. **Observable Envelope Identification (`DriverEnvelope`)**: Uses bounded `lsq_linear` with 40 bootstrap draws on clean session flying laps to identify mass-normalized straight power/drag $(P_{\text{eff}}/m, k_{\text{drag}}, c_{rr})$ and speed-dependent lateral/braking friction envelopes $a_{y,\max}(v) = \mu_0 g + k_{\text{down}} v^2$ and $a_{\text{brake},\max}(v)$. Unidentifiable parameters (`vehicle_mass_kg`, `C_L`, `C_D`, `mu_tyre`, `battery_SoC_MJ`, `brake_bias_pct`) are explicitly tagged unidentifiable.
3. **Reference-Anchored Constrained $g\text{-}g\text{-}v$ Solver**: Propagates counterfactual interventions on a 5 m spatial grid using exact discrete kinetic-energy increments ($\Delta v^2_{\text{obs}}$) anchored to the realized lap trace (`zero intervention => exact 0.0000 s identity`), enforcing combined braking-lateral friction ellipse saturation $(|a_x|/a_{x,\lim})^2 + (|a_y|/a_{y,\max})^2 \le 1$, apex overshoot compromise penalties, and downstream straight aerodynamic drag decay.

### Empirical Validation & Stress Results
- **Held-Out Clean Dry Corner+Straight Validation ($n=6$ passages across 5 dry races: Bahrain T1/T4, Silverstone T9, Spa T1, Monza T1, Albert Park T1)**:
  - **Constrained $g\text{-}g\text{-}v$ Solver MAE**: **`0.3254 s`** (`exit_speed_delta MAE = 12.65 km/h`) vs **Naive Constant-Speed Shift MAE**: `0.5998 s` (**`+45.76%` MAE skill improvement**).
- **Bahrain 2024 T1 Entry-Speed Stress Test (`VER Lap 20`)**:
  - $-5\text{ km/h}$: Feasible ($1.0$), $\Delta t_{\text{total}} = +0.0417\text{ s}$, zero overshoot.
  - $0\text{ km/h}$: Exact identity $\Delta t_{\text{total}} = 0.0000\text{ s}$, exit $\Delta v = 0.00\text{ km/h}$.
  - $+5\text{ km/h}$: Feasible ($1.0$) using braking headroom, $\Delta t_{\text{total}} = -0.1432\text{ s}$.
  - $+12\text{ km/h}$ & $+22\text{ km/h}$: **Physically Infeasible (`BRAKING_SATURATION_APEX_OVERSHOOT`, feasibility $= 0.0$)** — braking saturation forces $6.383\text{ m/s}$ to $13.506\text{ m/s}$ apex overshoot, costing **$-15.43\text{ km/h}$ to $-16.31\text{ km/h}$** corner exit speed and losing $+0.3656\text{ s}$ to $+0.4648\text{ s}$ across exit + straight.
- **Representative Counterfactual Scenarios**: Silverstone `2023-10` Copse T9 (`HAM Lap 15`, $+3\text{ km/h}$ apex) $\to -0.0338\text{ s}$ (`[-0.0351, -0.0329]`, exit $+1.82\text{ km/h}$); Bahrain T1 ($+10\text{ m}$ later braking) $\to$ **infeasible overshoot (`-9.96 km/h` exit)**; Bahrain T4 ($+5\%$ exit traction) $\to -0.0310\text{ s}$ (`exit +1.99 km/h`).

---

## Programme 2 — Historical Corner Intelligence (`research_flagship/p2_historical_corner_registry.py`)

### Reconciliation, Coverage & Hierarchical Estimation
- Audited **`1,577,437`** car corner passages across **`90`** dev races, reconciling **`15,481`** raw position changes down to **`3,360` genuine on-track overtakes** (`78.30%` non-passing pit/lap-1 swaps removed).
- Caught overlapping window artifacts in **`587 / 1,503` (`39.06%`)** legacy DuckDB `corner_metrics` rows where `entry_speed_p50 < min_speed_p50` due to tight multi-corner spacing; replaced boundaries with non-overlapping Voronoi windows `[s_entry, s_apex, s_exit]` resolved cleanly to season-matched `circuits_registry` versions.
- **Explicit True-Zero vs Unobservable Separation**: **`434`** `OBSERVABLE_WITH_EVENTS`, **`231`** **`OBSERVABLE_TRUE_ZERO`** ($\ge 500$ passages with $0$ passes, e.g., Monaco T10 `5,356` passages / `0` passes, Catalunya T9 `5,028` passages / `71` encounters / `0` passes), **`8`** `UNOBSERVABLE_NO_COVERAGE` (geometry-absent venues such as Shanghai), and **`1`** provisional low-exposure corner.
- **Benjamini-Yekutieli FDR-Corrected Findings ($\alpha = 0.05$)**:
  - Low-speed corners ($< 115\text{ km/h}$) yield **3.9x** more overtakes per 1k passages (`1.432` vs `0.367 / 1k`, $p_{\text{BY}} < 10^{-10}$) and **9.8x** higher incident exposure (`0.406` vs `0.0415 / 1k`, $p_{\text{BY}} < 10^{-15}$) than high-speed corners ($\ge 185\text{ km/h}$).
  - Cross-season corner passing rates remain stable between `2022–23` and `2024–25` ($n=385$ corners, Spearman $\rho = +0.6107$, $p_{\text{BY}} < 10^{-38}$).
  - Attacker $\ge 5$-lap fresher tyre advantage elevates encounter conversion from `15.91%` ($n=5,444$) to **`72.76%`** ($n=1,674$, Fisher $p_{\text{BY}} < 10^{-16}$).
  - **Negative Finding**: Wet vs dry encounter conversion shows no statistically reliable difference after BY-FDR correction (`27.93%` wet vs `30.19%` dry, $p_{\text{BY}} = 0.147$).
- **Exported Artifact**: [corner_intelligence_registry.json](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/research_flagship/results/corner_intelligence_registry.json).

---

## Programme 3 — Overtake Origin & Competitive Advantage (`research_flagship/p3_overtake_origin.py`)

### 1.6 km Sequence Reconstruction & Negative-Control Falsification
- Reconstructed **`582`** complete unwrapped `1,600 m` telemetry pair sequences across `24` dry `2022–2025` races: **`257` genuine on-track overtakes** vs **`325` matched unsuccessful defences** (`SUCCESSFUL_DEFENCE`, same race, lap $\ge 3$, entry gap $\le 2.0\text{ s}$).
- Applied BIC-regularized piecewise-linear slope-break detection (`delta_BIC >= 4.0`) on exact physical time-gap trajectories $g(u) = t_{\text{att}}(u) - t_{\text{def}}(u)$ over $u \in [-1600\text{ m}, 0\text{ m}]$ across lap wrap-arounds:
  - **Completed Passes**: `60.31%` `UPSTREAM_ADVANTAGE_ORIGIN`, `18.29%` `GRADUAL_MULTI_SEGMENT_CLOSING`, `14.79%` `DIRECT_BRAKING_LATE_LUNGE`, `6.61%` stalled/no inflection (`77.43%` exhibit upstream corner lag $\ge 1$, whereas raw reported origin equalled completion corner on only `16.34%`).
  - **Critical Negative-Control Finding**: Among **`325` unsuccessful defences**, **`39.08%`** STILL show a significant upstream BIC gap-closing inflection and **`95.69%`** reach peak upstream speed gain $\ge 4\text{ km/h}$ (`median +18.55 km/h` vs `+24.32 km/h` for passes)! Simply finding an upstream exit speed gain or closing slope-break is insufficient for causal attribution.
- **Chronological 2025 Attribution Validation (`2022–2024` train $n=437$ $\to$ `2025` $n=145$)**:
  - Full `1.6 km` multi-feature sequence (`early_gap_s`, `gap_closed_upstream_s`, `peak_upstream_dv_kmh`, `closing_slope_jump`, `tyre_age_delta`) achieves **ROC-AUC `0.9253`**, **Brier `0.0907`**, vs upstream-speed-only baseline (`0.6917` AUC, `0.2302` Brier — **`+60.59%` Brier skill**).

---

## Programme 4 — Future Predictive Intelligence (`research_flagship/p4_predictive_intelligence.py`)

### Strict Causal Discipline & Horizon Honesty
- Eliminated future-outcome leakage found in DuckDB `competitive_encounters.closing_rate_sps` (`corr = 0.7529` with future `(entry_gap_s - min_gap_s) / duration_s`); replaced all inputs with strictly $\le t_{\text{cutoff}}$ features plus `2022–2024`-only EB corner priors and `DB_RACES_TOTAL_LAPS`.
- Documented data-resolution boundary: `competitive_encounters` records lap-resolution boundaries (`lap_start`, `lap_end`), so sub-lap `next_corner` / `next_sector` encounter targets contain zero resolved outcomes at `<= 0.25` laps; multi-horizon survival therefore evaluates exact coherent horizons **`within_1_lap`, `within_2_laps`, `within_3_laps`, `within_5_laps`** (while sub-lap spatial progression is modeled in Programme 3).

### Chronological Out-of-Sample Benchmarks (`2022–2024` Train $\to$ `2025` Full $n=2,622$, 22 Races)
- **Monotonicity Coherence**: Independent 3-feature logistic models commit **`58` probability monotonicity violations** across `2025` (`27` in `R1–11`), whereas **Coherent `HistGradientBoostingClassifier` + Chronological (`2024 R13–24`) Isotonic Calibration** guarantees **`0` violations**:
  - `within_1_lap`: Brier **`0.0489`** (`+36.71%` BSS vs `0.0773` climatology), **AUC `0.9090`**, **ECE `0.0161`**.
  - `within_2_laps`: Brier **`0.0721`** (`+36.74%` BSS vs `0.1140` climatology), **AUC `0.8933`**, **ECE `0.0239`**.
  - `within_3_laps`: Brier **`0.0846`** (`+36.42%` BSS vs `0.1331` climatology), **AUC `0.8891`**, **ECE `0.0329`**.
  - `within_5_laps`: Brier **`0.1007`** (`+33.61%` BSS vs `0.1517` climatology), **AUC `0.8691`**, **ECE `0.0379`** (far exceeding linear Coherent Survival Logit `0.1207` Brier / `0.1186` ECE).
- **Sibling Predictive Models (`2025` Validation)**:
  - **Opponent 3-Lap Pit Hazard (`n=16,849`)**: `causal_hgbc` achieves **AUC `0.8080`, Brier `0.0670`, ECE `0.0176`**, outperforming `causal_logit` (`0.7678`, `0.0696`) and empirical `compound_age_baseline` (`0.7101`, `0.0732`).
  - **Tyre-Cliff Sudden Pace Drop $> +0.75\text{ s}$ (`n=14,646`, Negative Finding)**: `causal_hgbc` reaches only **AUC `0.5711`** vs `age_bin_baseline` (`0.5509`) — proving empirically that sudden 2-lap tyre cliffs remain largely unidentifiable ex-ante without private carcass temperature and setup telemetry.
- **Timestamped Historical Replay (`2025-01`)**: Verified strict runtime `cutoff_lap` monotonicity with `EVALUATION_MODE = HISTORICAL_REPLAY_ONLY` (`prospective_live_status = PENDING_AUTHORIZED_2027_LIVE_PROVIDER`).

---

## Test Suite Verification Summary
Executed `PYTHONPATH=research_v4_4:. ./.venv/bin/pytest -v research_flagship/tests/ research_v4_4/tests_foundation/ research_v4_4/tests_empirical/ research_programmes/tests/`:
**`38 / 38` PASSED** (`6` flagship P1–P4 invariant tests + `21` V4.4 foundation tests + `7` V4.4 empirical firewall tests + `4` Phase-1 firewall tests).
