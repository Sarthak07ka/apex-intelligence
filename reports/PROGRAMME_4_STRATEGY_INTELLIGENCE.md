# Programme 4 — Interpretable Strategy Intelligence, Traffic-Aware Degradation & Undercut Analysis

**Partition & Scope:** Strictly 90 dev races (`2022-01..2025-22`), analyzing clean dry racing stints and matched green-flag pit battles (`n = 204` verified green-exit battles). Reproducible module: [`p4_strategy_intelligence.py`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/research_programmes/p4_strategy_intelligence.py).

![Strategy Degradation Curves and Undercut Outcomes](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/reports/figures/fig_p4_strategy_counterfactuals.png)

## 1. Within-Stint Compound Degradation & Dirty-Air Decomposition

Using within-`(race_id, driver_code, stint)` fixed-effects OLS on dry, green-flag laps (`stint_len >= 6`, `fuel_burn_proxy = 0.032 s/lap`, `CR1` cluster-robust standard errors adjusted for absorbed stint fixed effects `n - k - n_stints` and Student-$t_{G-1}$ inference), we separate tyre aging from dirty-air proximity (`interval_s` bands):

| Term | Estimate ($\hat{\beta}$) | Absorbed-DoF Cluster `SE` | $t$-stat $p$-value | Engineering Interpretation |
|---|---:|---:|---:|---|
| `age_soft` (linear, `s/lap`) | `+0.1155` | `0.0240` | `9e-6` | Rapid early thermal/mechanical wear on `SOFT`. |
| `age_sq_soft` (`s / 100 laps^2`) | `-0.1592` | `0.0665` | `0.0194` | Attenuating curve driven by unmodeled track grip & survivorship. |
| `age_med` (linear, `s/lap`) | `+0.0653` | `0.0094` | `< 1e-6` | ~56% of `SOFT` linear wear slope. |
| `age_sq_med` (`s / 100 laps^2`) | `-0.1021` | `0.0145` | `< 1e-6` | Late-stint flattening due to track evolution & surviving-stint selection. |
| `age_hard` (linear, `s/lap`) | `+0.0382` | `0.0076` | `4e-6` | Lowest linear wear rate (~33% of `SOFT`). |
| `age_sq_hard` (`s / 100 laps^2`) | `-0.0544` | `0.0134` | `0.00014` | Structurally consistent low degradation. |
| **`close_dirty_15` (`interval_s < 1.5s`)** | **`+0.3563`** | **`0.0283`** | **`< 1e-6`** | **Clean-air vs following penalty (`~0.36 s/lap`).** |
| **`mid_dirty_15_25` (`1.5 <= gap < 2.5s`)** | **`+0.1173`** | **`0.0177`** | **`< 1e-6`** | Moderate wake disturbance (~1/3 of close dirty air). |

**Why Uncontrolled Quadratic Curves Flatten:** Because within-stint regressions absorb fixed driver-stint intercepts (`stint_key`) while omitting unobserved **session-wide track rubbering-in** (correlated positively with `tyre_life` inside each stint) and **healthy-stint survivorship bias**, quadratic age coefficients are systematically negative (`-0.05` to `-0.16`). Therefore, descriptive quadratic fits **cannot be extrapolated causally to claim immunity from late-stint tyre cliffs**, and counterfactual strategy frontiers built directly from those fitted slopes reflect observational boundary shifts rather than physical optimal-control optima.

## 2. Empirical Green-Flag Undercut Outcomes (`n = 204` Verified Battles)

Restricting strictly to consecutive dry green-flag battles (`0.2 <= interval_s <= 3.5s`) where trailing car $A$ pits on lap $t+1$ while leading car $B$ pits on $t+2..t+5$ and both remain under green at $B$'s pit-out (`def_pit_lap + 2`):
- **Overall Undercut Track-Position Success:** `42.16%` (`86 / 204`).
- **Pre-Pit Gap Cliff (`1.8s` boundary):**
  - When **`pre_gap_s <= 1.8 s` (`n = 101`)**: Undercut succeeds **`60.40%`**.
  - When **`pre_gap_s > 1.8 s` (`1.8–3.5 s`, `n = 103`)**: Undercut succeeds only **`24.27%`** (`-36.1 pp`).
- **Collider Bias in Observational Re-Entry Traffic:** Raw stratification shows clean re-entry (`> 2.2 s`, `n = 145`) winning `40.00%` vs traffic re-entry (`n = 59`) winning `47.46%`. This illustrates **pack-position confounding**: aggressive close-gap (`<= 1.8 s`) undercuts naturally exit near midfield trains while still leaping their immediate target car. Evaluating true re-entry traffic penalty requires holding pre-pit gap constant and predicting midfield pack gaps deterministically.

## 3. Causal Limitations & Counterfactual Guardrails

- **Observational Selection:** Teams pit early selectively when experiencing thermal graining OR targeting clean-air windows unavailable in public lap feeds.
- **Boundary Frontier Caution:** On `58`-lap `MEDIUM -> HARD` counterfactuals using observational fresh offsets (`+0.174 s` observational baseline difference because faster teams disproportionately start or extend `HARD`), linear/negative-quadratic costs monotonically favor early switches unless explicit late-stint cliff hazards and SC neutralization distributions are modeled separately.
