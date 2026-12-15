# Programme 2 — Scientific Overtaking & Competitive Encounter Intelligence

**Partition & Corpus Accounting:** Evaluated inside the physically isolated 90-race dev partition (`2022-01..2025-22`, **`10,632` competitive encounters**: `2,486` converted = `23.38%`, `6,361` defended = `59.83%`, `1,785` `INTERRUPTED_PIT` = `16.79%`; resolved-only defence rate excluding pit interruptions = **`71.90%`**) and **`15,481` total position changes**, of which **`3,360` (`21.70%`)** are classified genuine on-track overtakes (`10,795` `PIT_CYCLE`, `712` `OPENING_LAP`, `442` `SC_VSC_EXCHANGE`, `89` `RETIREMENT`, `52` `TEMPORARY_EXCHANGE`, `31` `POSITION_RETURNED`). Corpus-wide totals in the frozen registry (`13,737` encounters; `4,499` genuine passes) include `3,105` encounters and `1,139` passes in the sealed 25-race Codex holdout, which are physically absent from the isolated research DBs. Reproducible module: [`p2_overtaking_science.py`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/research_programmes/p2_overtaking_science.py).

![Encounter Conversion & Defence Credible Bounds](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/reports/figures/fig_p2_overtaking_science.png)

## 1. Multivariate Conversion Decomposition (`CR1` Race-Clustered SEs, Strictly Pre-Encounter Controls)

To eliminate same-race future-lap leakage, the primary specification replaces full-race constructor median pace with **strictly pre-encounter machinery pace differentials** (`pre_race_pace_adv_s`: Qualifying constructor median differential `n = 4,572`, falling back to prior-round rolling clean pace `n = 5,847`; `213` missing, yielding **`n = 10,342` complete encounters across `90` races**, pseudo-$R^2 = 0.3557$):

| Covariate | Log-Odds $\hat{\beta}$ | Odds Ratio | Race-Clustered `SE` | $z$-stat | $p$-value |
|---|---:|---:|---:|---:|---:|
| **Entry Gap** (per `+0.5 s`) | `-1.0971` | **0.3338** | `0.0545` | `-20.13` | `< 1e-6` |
| **Closing Rate** (per `+0.1 s/s`) | `+0.8555` | **2.3526** | `0.0433` | `+19.75` | `< 1e-6` |
| **Attacker Tyre Freshness** (per `+5` laps) | `+0.4033` | **1.4967** | `0.0360` | `+11.19` | `< 1e-6` |
| **Pre-Race Car Pace Advantage** (Qualifying/prior `def - att`, `+1.0 s/lap`) | `+0.2583` | **1.2948** | `0.0775` | `+3.33` | `0.00086` |
| **Circuit LORO Conversion Rate** (per `+0.10`) | `+0.4041` | **1.4980** | `0.1550` | `+2.61` | `0.00913` |
| **Compound Softness Advantage** (`+1` step) | `+0.0663` | **1.0685** | `0.0779` | `+0.85` | `0.3947` |

**Causal Control Sensitivity:** Using the legacy retrospective full-race constructor median (`beta = +1.0112`, pseudo-$R^2 = 0.3854$) inflated apparent machinery effect nearly `4x` relative to pre-race Qualifying/prior-round pace (`beta = +0.2583`) by absorbing in-race clean-air/ERS/strategy outcomes into the machinery proxy.

## 2. Exposure-Normalized Corner Conversion, Race-Versioned Propagation & Sensitivity

Across `2,709` genuine passes with both telemetry origin and completion corners mapped, using **race-versioned `(circuit_id, season)` corner counts** from `circuits_registry`:
- **`83.87%` (`2,272 / 2,709`)** originate at least one corner **upstream** of completion (`lag 1`: `845`, `lag 2`: `382`, `lag 3`: `553`, `lag 4`: `283`, `lag 5`: `118`, `lag 6`: `54`, `lag 7`: `10`), while **`52.68%`** originate $\ge 2$ corners upstream and **`16.13%` (`437`)** occur at `lag 0`. *(Reconciliation note: prior prose in `bdac65d` erroneously carried forward a pre-remediation `86.27%` / `372 lag-0` figure; `83.87%` / `437` was always the live JSON value and is invariant under race-versioned corner counts.)*
- **Seasonal Corner-Mapping Coverage Sensitivity:** Both origin & completion corners map in `92.38%` (`691/748`) of `2022` passes vs `78.89%` (`785/995`) in `2023`, `77.97%` (`722/926`) in `2024`, and `73.95%` (`511/691`) in `2025` (mirroring lower OpenF1 positional sampling vs FastF1 `2022`). Note `71` passes mapped against `unavailable_default_1` corner-count fallbacks where `circuits_registry` lacked versioned corner lists.
- **Repeated Attacks & Sustained Pressure (`7,220` distinct `(race_id, attacker, defender)` pairs):** `5,021` single-bout pairs convert at **`32.94%`** vs `2,199` multi-bout (`>= 2`) pairs converting eventually at `31.97%` (`29.50%` for `773` pairs with `>= 3` bouts); defended bouts last longer in median elapsed time (`188.8 s` vs `168.9 s` for converted encounters), reflecting defensive stalling until DRS drops or pit windows open.
- **Exposure-Normalized Hubs (`passages >= 2,000`):** Top completions (`passes/1k`): `spa_T5` (`16.65`, `93.22%` enc. conv.), `yas_marina_T6` (`15.12`), `rodriguez_T1` (`14.79`), `catalunya_T1` (`14.66`). Top origins (`creations/1k`): `vegas_T13` (`61.81`), `red_bull_ring_T2` (`48.73`), `shanghai_T14` (`47.76`). Highest circuit conversions: `jeddah` (`29.40%`), `catalunya` (`27.82%`), `yas_marina` (`27.77%`); lowest: `monaco` (`10.06%`), `marina_bay` (`17.63%`), `zandvoort` (`19.53%`).

## 3. Kleinman Empirical-Bayes Ratings & Year-over-Year Persistence

Using Kleinman-weighted Beta-Binomial shrinkage with 95% Beta credible intervals:
- **Attacking Shrinkage ($\alpha_0 = 7.55, \beta_0 = 24.75$):** `VER` `41.72%` (`[36.53%, 47.00%], n=307`), `PER` `38.16%` (`n=336`), `HAM` `34.27%` (`n=515`), `LEC` `30.55%` (`n=395`), `SAI` `29.91%` (`n=461`).
- **Disadvantaged Defence (`>= 2` laps older tyres OR `>= 0.15 s/lap` slower pre-race car; $\alpha_0 = 19.70, \beta_0 = 23.57$):** `BEA` `62.27%` (`[54.32%, 69.90%], n=104`), `ANT` `59.24%` (`[48.82%, 69.26%], n=44`), `VER` `58.48%` (`[50.47%, 66.26%], n=105`), `RUS` `56.92%` (`n=225`), `LEC` `53.68%` (`n=176`).
- **Year-over-Year Residual Persistence (`t` vs `t+1`):**
  - **Disadvantaged defence (`n = 55` pairs):** **$r = -0.0939$ ($p = 0.4954$)**, Spearman $\rho = -0.1369$ ($p = 0.3190$) — **no repeatable invariant defensive skill** survives covariate control.
  - **Attacking residuals (`n = 56` pairs):** $r = 0.4333$ ($p = 0.0009$), $\rho = 0.4688$ ($p = 0.0003$) under strictly pre-encounter Qualifying controls — reflecting either persistent attacking execution OR unmeasured Sunday race-pace machinery advantage relative to Saturday Qualifying.

## 4. Human Event Annotation Protocol (`APEX-OVT-ANNO-v1.0`)

A stratified `n = 300` double-blind human annotation protocol (`100` genuine passes, `80` defended bouts, `45` pit-cycle/interrupted, `45` SC/VSC/lap-1, `30` temporary swaps; Cohen's $\kappa \ge 0.85$, pipeline promotion target precision $\ge 0.90$, recall $\ge 0.85$) is encoded in [`research_results.json`](file:///Users/sarthakkanodia/.gemini/antigravity/scratch/apex-intelligence/reports/research_results.json) for external validation without touching sealed holdout races.
