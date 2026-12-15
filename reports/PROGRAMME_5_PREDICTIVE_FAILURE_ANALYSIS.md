# Programme 5 — Predictive Failure Analysis & Signal-to-Noise Bounds

**Strict Anti-Exposure Policy:** To eliminate repeated test-set peeking, this audit relies **exclusively on previously archived evaluation outputs** ([v4_1_v5_real_validation.json](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/registry/v4_1_v5_real_validation.json), [audit_diagnostics_report.json](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/registry/audit_diagnostics_report.json), and [backend_release_candidate.json](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/registry/backend_release_candidate.json)) paired with structural/spectral diagnostics conducted strictly inside the **`2022–2024` training partition** (`57,574` consecutive within-stint clean lap diffs). Reproducible module: [`p5_predictive_failure_analysis.py`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/research_programmes/p5_predictive_failure_analysis.py).

![Kalman Innovation Tails & Model Skill Comparison](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/reports/figures/fig_p5_predictive_failure_diagnostics.png)

## 1. Failure vs Success Matrix Across APEX Predictive Models

| Model / Module | Primary Metric | Baseline Metric | Relative Skill | Reconciled Validation State | Primary Root Cause |
|---|---|---|---:|---|---|
| **V4.1 M5 `StateSpaceTyreCliffForecaster`** | MAE `0.5131 s` (`PI90 = 89.29%`) | Persistence `0.4510 s` | **`-13.77%`** | `REMAINS_RESEARCH_ONLY` | Heavy-tailed regime steps (`kurt = 15.34`) + fixed `R = 0.045`. |
| **V5 `DriverConstructorSeparationModel`** | MSE `4.692` (`RMSE = 2.1661 s`) | Raw Driver MSE `4.365` | **`-7.48%`** | `FAILED_VALIDATION` | Unseen `car@2025` zero-reset + `hungaroring/vegas/monaco` noise. |
| **V5 `VehiclePhysicsEngine` (`aero_ggv`)** | Envelope RMSE `2.626 m/s^2` (`k_down=0.0`) | Const Grip `2.626 m/s^2` | **`0.00%`** | `PROXY_ONLY` | `1.92 Hz` OpenF1 Nyquist blur + tyre/ERS masking. |
| **V4.1 M9 `RegulationTransferLearner`** | Brier `0.0671` | Target-Only `0.0673` | **`+0.30%`** | `NOT_STAT_SIG` | Negligible linear prior shift (`p_wilcoxon = 0.966`). |
| **`ovt-hgb-v1` (`overtake_3laps`)** | **Brier `0.0583` (`AUC 0.896`)** | Base Rate `0.0830` | **`+29.73%`** | **`RESEARCH_ONLY` (`NOT_GRANTED`)** | Direct state gaps boost AUC/Brier, but reconciled `backend_release_candidate.json` shows `independent_approval: "NOT_GRANTED"` and `ece_model = 0.03211 > ece_baseline = 0.02679` (only pre-reconciliation sqlite `model_registry` staged `OPERATIONAL`). |

## 2. Diagnosis 1 — Why Kalman State-Space Lost to Persistence (`0.5131s` vs `0.4510s`)

Evaluating `n = 57,574` consecutive clean-lap fuel-corrected first differences $\Delta y_t = y_t - y_{t-1}$ **strictly within identical `(race_id, driver_code, stint)` groups** using true per-race `scheduled_total_laps` in `2022–2024`:
1. **Heavy-Tailed Step Shocks Dominate Fixed Kalman Noise:** Empirical lap differences exhibit lag-1 autocorrelation $\rho_1 = -0.1803$ ($\rho_2 = -0.0079$), empirical variance $\sigma^2_{\Delta y} = 0.5828\text{ s}^2$ (`~13x` larger than V4.1's fixed `obs_var R = 0.045 s^2`!), and **excess kurtosis = `15.34`**. On the train partition itself, default Kalman already loses to 1-step persistence (`0.4406 s` vs `0.4039 s`).
2. **Steady-State Kalman Lag (`K_level = 0.5082`, `K_slope = 0.1145`):** When a driver hits sudden dirty air (`+0.36 s/lap` from Programme 4) or exits a traffic train, Kalman's `K_level = 0.508` absorbs the jump slowly over multiple laps whereas Persistence (`K = 1.0`) snaps cleanly on the very next lap.
3. **Conformal PI90 Rescued Interval Calibration Only:** Split-conformal scaling (`q = 3.8342` vs Gaussian `1.645`) widened intervals empirically to cover `89.29%` on 2025 stints without repairing point-forecast lag.

## 3. Diagnosis 2 — V5 Cross-Season Panel & `1.92 Hz` Aero GGV Collapses

- **V5 Panel (`2.1661s` RMSE):** Failed `ADV-12A` primarily because `constructor@2025` is unseen prior to the 2025 season (resetting team pace to `0.0` while carrying noisy `2022–2024` `car@circuit` offsets on `hungaroring`, `vegas`, and `monaco`). Notice `ADV-06` actually identified `silverstone` (`excess MSE = -7.87`) and `BOR` (`-4.46`) as groups where V5 *outperformed* the baseline.
- **V5 `aero_ggv` (`k_down = 0.0`):** Measuring Parquet timestamps confirms **`1.92 Hz` median sampling on OpenF1 (`2024–2025`)** vs `7.69 Hz` on FastF1 `2022`. At `1.92 Hz`, an apex at `250 km/h` spans `~36 m` between consecutive GPS samples, attenuating lateral acceleration peaks ($a_y = v^2 \kappa$) while tyre grip saturation and lift-and-coast erase quadratic $v^2$ curvature separation.

## 4. Governance Clarification (`ovt-hgb-v1`) & Core Predictive Insight

Earlier documentation (`bdac65d`) listed `ovt-hgb-v1` as `OPERATIONAL` based solely on the local pre-reconciliation `model_registry` SQLite row. Per reconciled [`backend_release_candidate.json`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/registry/backend_release_candidate.json), `independent_approval` remains **`NOT_GRANTED`** and `overtake_3laps.recommended_state` is **`RESEARCH_ONLY`** (with `ece_model = 0.03211` slightly worse than `ece_baseline = 0.02679`). While directly observed causal state gaps (`interval_s`, `pace_delta`, `tyre_age_delta`) deliver genuine ranking discrimination (`AUC = 0.896`), **no APEX model currently holds independent operational approval**.
