# Programme 4 — Interpretable Strategy Intelligence, Traffic-Aware Degradation & Undercut Analysis

**Partition & Scope:** Strictly within the physically isolated 90-race dev partition (`2022-01..2025-22`), analyzing **`61,658` clean dry stint laps across `68` dry races** and **`203` strictly all-intervening-lap verified green-flag pit battles** (`18` additional candidate battles failed the all-lap green check). Reproducible module: [`p4_strategy_intelligence.py`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/research_programmes/p4_strategy_intelligence.py).

![Strategy Degradation Curves and Undercut Outcomes](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/reports/figures/fig_p4_strategy_counterfactuals.png)

## 1. Interval Data Integrity & Within-Stint Compound Degradation

**Interval Integrity Fix:** Empirical auditing revealed two systematic confounders repaired in Phase 1:
1. **`3,497` clean P1 leader laps carried `interval_s == 0.0`** in source feeds, misclassifying clean-air race leaders into `< 1.5s` dirty air. All leader `position == 1` laps are now explicitly mapped out of dirty air (and replicated on a `58,078`-lap followers-only sensitivity excluding P1 entirely).
2. **`813` laps missing `interval_s` or `position`** were explicitly excluded rather than silently merged into the clean-air reference group, and slow-lap outlier screening uses strictly causal running prior medians rather than full-race medians.

Using within-`(race_id, driver_code, stint)` fixed-effects OLS (`stint_len >= 6`, `fuel_burn_proxy = 0.032 s/lap`, `CR1` cluster-robust SEs with `n - k - n_stints` DoF):

| Term | Estimate ($\hat{\beta}$) | Absorbed-DoF Cluster `SE` | $t$-stat $p$-value | Engineering Interpretation |
|---|---:|---:|---:|---|
| `age_soft` (linear, `s/lap`) | `+0.1125` | `0.0245` | `2e-5` | Rapid early thermal/mechanical wear on `SOFT`. |
| `age_sq_soft` (`s / 100 laps^2`) | `-0.1485` | `0.0671` | `0.0304` | Attenuating slope driven by track evolution & surviving stints. |
| `age_med` (linear, `s/lap`) | `+0.0492` | `0.0173` | `0.0058` | ~44% of `SOFT` initial linear degradation slope. |
| `age_sq_med` (`s / 100 laps^2`) | `-0.0763` | `0.0303` | `0.0143` | Flattening caused by unmodeled track grip & survivorship. |
| `age_hard` (linear, `s/lap`) | `+0.0297` | `0.0093` | `0.0021` | Lowest linear wear (~26% of `SOFT`). |
| `age_sq_hard` (`s / 100 laps^2`) | `-0.0415` | `0.0168` | `0.0161` | Low structural wear rate across long stints. |
| **`close_dirty_15` (`pos > 1 & 0 < gap < 1.5s`)** | **`+0.3574`** | **`0.0379`** | **`< 1e-6`** | **Clean-air vs close-following penalty (`~0.36 s/lap`).** |
| **`mid_dirty_15_25` (`1.5 <= gap < 2.5s`)** | **`+0.1168`** | **`0.0211`** | **`1e-6`** | Moderate wake disturbance (~1/3 of close dirty air). |

- **Followers-Only Sensitivity (`position > 1`, `n = 58,078` laps):** `close_dirty_15 = +0.3588 s/lap` (`SE = 0.0380`), `mid_dirty_15_25 = +0.1177 s/lap` (`SE = 0.0210`) — essentially identical, proving P1 leader separation cleans the specification without distortion.
- **Why Quadratic Fits Cannot Predict Tyre Cliffs:** Within-stint fixed-effects absorb stint baseline pace while track grip improves chronologically across laps (`negative age_sq`). Descriptive quadratic fits must not be extrapolated to simulate cliff immunity.

## 2. Strictly All-Green Undercut Outcomes & Gap Threshold Sensitivity (`n = 203`)

Requiring green-flag `track_status == '1'` for **both cars on every intervening lap** from attacker pit-in through defender pit-out+1 rejected `18` prior candidate battles, leaving **`n = 203` verified green-flag battles**:
- **Overall Undercut Track-Position Success:** `42.36%` (`86 / 203`).
- **`1.8s` Boundary & Multi-Threshold Sensitivity:**

| Pre-Pit Gap Cutoff | $\le$ Cutoff Win Rate (`n`) | $>$ Cutoff Win Rate (`n`) |
|---|---:|---:|
| **`<= 1.2 s`** | **`71.21%`** (`66`) | `28.47%` (`137`) |
| **`<= 1.5 s`** | **`63.10%`** (`84`) | `27.73%` (`119`) |
| **`<= 1.8 s`** | **`60.40%`** (`101`) | **`24.51%`** (`102`) |
| **`<= 2.2 s`** | `54.96%` (`131`) | `19.44%` (`72`) |
| **`<= 2.5 s`** | `50.68%` (`148`) | `20.00%` (`55`) |

- **Collider Confounding in Observational Re-Entry Traffic:** Clean re-entry (`> 2.2s`, `n = 144`) wins `40.28%` vs traffic re-entry (`0 < gap < 2.2s`, `n = 59`) winning `47.46%` because close-gap (`<= 1.8s`) aggressors sit nearer dense midfield packs while still jumping their immediate rival.

## 3. Causal Limitations

All pit-window outcomes reflect **observational team selection bias** (engineers pit early selectively when anticipating clean-air exit windows or managing thermal graining) alongside unobserved lift-and-coast and Safety Car hazard expectations.
