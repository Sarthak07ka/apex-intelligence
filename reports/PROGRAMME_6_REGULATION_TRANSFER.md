# Programme 6 — Practical Significance & Extrapolation Limits of Laplace–Fisher Regulation Transfer

**Partition & Scope:** Strictly 90 dev races (`2022-01..2025-22`): Source `2022–2023` (`n = 22,568`) $\to$ Target `2024–2025 R22` (`12,500` train, `6,484` disjoint cal, `6,250` test across `11` test races). The 25-race sealed Codex holdout (`2025-23..2026-23`) remains strictly untouched. Reproducible module: [`p6_regulation_transfer.py`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/research_programmes/p6_regulation_transfer.py).

![Paired Race-Level Transfer Gain & Intra-Era PSI](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/reports/figures/fig_p6_regulation_transfer_audit.png)

## 1. Exact Paired Statistical & Practical Audit Across All `11` Test Races

Exact reproduction matching M9's `l2 = 1.5` (`Target-Only`, scaled strictly on `X_tgt_train`) and `l2 = 1.0` (`Source-Only`, scaled strictly on `X_src`) confirms that Laplace–Fisher transfer's advantage over `Target-Only` is statistically null and practically negligible across `2025-12..2025-22`:

| Comparator | Effect Size Metric | Value | Inference / 80%-Power Sample Requirement |
|---|---|---:|---|
| **Observation-Weighted Brier Reduction** | `mean(b_tgt - b_trans)` across `6,250` rows | **`+0.000207`** (`0.0673` $\to$ `0.0671`) | `~256` Grands Prix required (`> 10` full F1 seasons!). |
| **Unweighted Race-Level Mean Gain** | Mean across `11` races (`race SE = 0.000356`) | **`+0.000023`** | **95% Boot CI `[-0.000676, +0.000658]`**; `t = 0.065 (p = 0.9494)`, **Wilcoxon $p = 0.9658$**, wins **`6 / 11`** races; **`20,397` races** for 80% power! |
| **Transfer vs Source-Only** | Unweighted race mean vs `2022–23` frozen model | `+0.002390` | `p_t = 0.167`, `p_wilcoxon = 0.2783` (`n = 11` races). |

The discrepancy between `+0.000207` pooled and `+0.000023` race-averaged stems from event-count weighting: high-encounter rounds `2025-14` (`n=785`, `+0.00174`) and `2025-15` (`n=838`, `+0.00092`) happened to favor Transfer slightly, whereas wet/lower-count `2025-12` (`n=307`, `-0.00202`) favored `Target-Only`. Neither metric passes statistical significance (`p > 0.94`) nor offers practical pit-wall decision leverage (`~0.14%` RMSE probability shift).

## 2. Why `2022–2025` Provides Zero Proof of `2026` Regulation Transfer

1. **Same Technical Era:** Every season from `2022` through `2025` raced under identical venturi Ground-Effect + rear-wing DRS regulations (`PSI <= 0.0273` across all five covariates between consecutive seasons).
2. **Covariate Stability $\neq$ Conditional Mechanism Stability:** In `2026`, DRS disappears in favor of **Active Aerodynamics (`X/Z-mode`) + Manual Override Mode (`MOM` electric boost)** on shorter, lighter chassis. A small intra-era shrinkage gain gives **zero evidence** that Laplace curvature priors from `2022–2025` generalize across $P_{2026}(Y \mid X)$.

## 3. Pre-Registered 2026 Confirmation Criteria (Post-Audit)

When Codex independently evaluates `2026-01..2026-23`, Laplace–Fisher transfer should be considered useful **only if**:
- In cold-start **early `2026` (`R01–R08`)**, it beats `Target-Only` by $\Delta \text{Brier} \le -0.0020$ and $\Delta \text{LogLoss} \le -0.008$ with race-clustered 95% CI strictly excluding zero.
