# APEX Independent Scientific Validation Framework — Mathematical Methodology

> **Epistemic Scope:** All numerical demonstrations packaged in `example_reports/` executed strictly on `SYNTHETIC_TEST_FIXTURE` and `SYNTHETIC_DEFECT_INJECTION` datasets. They establish validator mathematical correctness and defect-detection capability—not real-world Formula 1 predictive accuracy.

## 1. Proper Scoring Rules & Calibration Diagnostics (`metrics_and_stats.py`)
- **Binary & Competing-Risk Proper Scores:** Brier score $\text{BS} = \frac{1}{\sum w_i} \sum w_i (p_i - y_i)^2$, Brier Skill Score $\text{BSS} = 1 - \text{BS}_{\text{model}} / \text{BS}_{\text{baseline}}$, binary Log Loss, and IPCW-weighted Expected Calibration Error (ECE) over 8 bins.
- **Cox Logistic Recalibration Diagnostic:** Fits $\text{logit}\,P(Y=1) = a + b\,\text{logit}(p_{\text{pred}})$ via BFGS; flags severe distortion whenever $b < 0.60$ (overconfidence) or $b > 1.55$ (underconfidence).
- **Ordinal Race Outcomes:** Ranked Probability Score $\text{RPS} = \frac{1}{N(K-1)} \sum_{i=1}^N \sum_{k=0}^{K-2} \left(\text{CDF}_{\text{pred}}(i, k) - \mathbb{I}(y_i \le k)\right)^2$.
- **Discrete-Time IPCW Under Right-Censoring:** Estimates Kaplan–Meier censoring survival $G(t) = P(C > t)$ under the discrete-time convention that competing events at step $t$ precede right-censoring at step $t$, assigning weight $0$ to encounters censored before horizon $T$ and weight $1 / G(t - 1)$ to observed events or full-horizon survivors.

## 2. Race-Clustered Uncertainty & Paired Baseline Comparisons
Because laps and encounters within a Grand Prix share track temperature, compound wear, safety cars, and race-specific shocks, i.i.d. standard errors understate uncertainty:
- **Paired Race-Clustered Bootstrap:** Resamples whole `race_id` clusters ($B = 400$) to estimate the 95% confidence interval and one-sided bootstrap p-value of $\Delta L = L_{\text{baseline}} - L_{\text{model}}$, supplemented by a race-level Wilcoxon signed-rank test. Refuses degenerate zero-width intervals when fewer than `min_clusters = 3` races exist.
- **Sample-Size & Cluster-Aware PI90 Coverage (`ADV-07C`):** Computes the wider envelope of the race-clustered bootstrap 95% CI and exact Wilson binomial 95% CI over interval hit indicators $h_i = \mathbb{I}(\text{lo}_i \le y_i \le \text{hi}_i)$:
  - CI overlaps `[0.84, 0.95]` $\to$ statistically consistent (no defect).
  - CI strictly outside `[0.84, 0.95]` $\to$ `HIGH`.
  - CI strictly outside severe bounds `[0.78, 0.97]` with $n \ge 50$ and $\ge 3$ race clusters $\to$ `CRITICAL`.
- **Race-Clustered Regulation-Era Deterioration (`ADV-10A`):** Independently resamples pre-era and post-era race clusters ($B = 500$, requiring $\ge 3$ races and $\ge 30$ rows per era) to compute the 95% CI and one-sided p-value of $\Delta S = S_{\text{pre}} - S_{\text{post}}$. Raises `HIGH` only when BOTH practical deterioration ($\Delta S > \text{max\_skill\_drop}$ or $S_{\text{post}} \le 0$) AND statistical significance ($\text{CI}_{95,\text{low}} > 0$ and $p < 0.05$) hold.

## 3. Historical Splitting, Persistent Holdout Protection & Tamper-Resistant Provenance
- **Zero Hardcoded Calendars (`historical_splits.py`):** All race, circuit, season, driver, and constructor counts are derived directly from the supplied historical dataset via `derive_dataset_metadata(df)`. Supports chronological expanding rolling-origin splits, leave-one-circuit-out (LOCO) splits, and 4-way regulation-era transfer splits (`source_train | target_train | target_cal | target_holdout`).
- **Subset-Aware Persistent Holdout Ledger (`HoldoutIsolationLedger`):** Computes order-invariant, filename-invariant canonical race-set hashes and records every evaluated `race_id` in SQLite (`holdout_touch_races`), blocking repeated holdout evaluations across process restarts, shuffled rows, renamed CSVs, and $\ge 50\%$ overlapping race subsets.
- **Provenance Authenticity & Frozen Criteria (`schemas.py`):** Acceptance criteria are pre-registered and SHA-256-locked (`1.0.0-frozen`). Claiming `provenance="OBSERVED"` fails closed (`PROV-001..006`) if embedded synthetic tokens or fixture ID patterns exist, or if a canonical dataset SHA-256 `observed_data_attestation` from an approved real F1 provider is missing or mismatched.
