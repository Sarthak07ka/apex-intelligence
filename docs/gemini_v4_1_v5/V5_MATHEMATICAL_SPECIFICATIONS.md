# APEX Advanced Motorsport Science — V5 Mathematical Specifications

> **Explicit Epistemic & Provenance Notice:** All numerical verification outputs in this archive executed on explicitly labelled `SYNTHETIC_TEST_FIXTURE` datasets inside an offline sandbox. They prove mathematical, algebraic, causal, and statistical correctness—not real-world historical Formula 1 predictive accuracy. Execute `tests/v5_historical_evaluation_runner.py` against real 2022–2026 observed CSVs for historical validation.

## Programme A — Telemetry-Based Vehicle Physics (`vehicle_physics.py`)
- **Kinematic Smoother:** Savitzky–Golay polynomial filter ($p = 3$, odd window $W$) with exact linear variance propagation $\text{Var}(\hat{a}_x) = \sigma_v^2 \|w_1\|_2^2$ and signed differential-geometry curvature $\kappa = (x' y'' - y' x'') / (x'^2 + y'^2)^{3/2}$, $a_y = v^2 \kappa$.
- **Constrained Inverse Longitudinal Dynamics:** Bounded least squares on flat or elevation-grade-compensated full-throttle straights ($v \in [v_{\text{trac}}, v_{\text{derate}}]$):
  $$a_x(v) + g \sin\theta = \left(\frac{P_{\text{eff}}}{m}\right)\frac{1}{v} - \left(\frac{\frac{1}{2}\rho C_D A}{m}\right) v^2 - c_{rr} g$$
  **Identifiability Limit:** Only mass-normalized ratios $P_{\text{eff}}/m$ and $\frac{1}{2}\rho C_D A / m$ are identifiable; individual mass $m$, $C_D$, frontal area $A$, air density $\rho$, and battery SoC remain strictly unidentifiable from public telemetry.
- **Aero-Grip GGV Envelope & Corner Decomposition:** Upper-quantile fit $a_{y,\max}(v) = \mu_0 g + k_{\text{down}} v^2$ (`PROXY_ONLY_CONFOUNDED`) and exact additive corner time-loss decomposition $\Delta t_{\text{entry}} + \Delta t_{\text{apex}} + \Delta t_{\text{exit}} = \Delta t_{\text{total}}$ ($< 10^{-11}\,\text{s}$ error).
- **Energy Deployment / Derating Inference:** Piecewise hinge F-test on implied specific power $P_{\text{spec}}(v)$ across high-speed straights (grounded in 2026 FIA Technical Regulations where standard 350 kW MGU-K output begins tapering at 290 km/h down to 355 km/h vs. ~337 km/h under Overtake Mode). Tagged `PROXY_ONLY_CONFOUNDED`.

## Programme B — Counterfactual Race Intelligence (`counterfactual_scm.py`)
- **Pearl Abduction–Action–Prediction SCM + Common Random Numbers (CRN):** Updates posterior latent tyre degradation multiplier from factual early-stint evidence, shares exogenous Markov SC and noise draws across $\text{do}(a)$ and $\text{do}(a')$ to reduce paired contrast variance, and outputs full distributions + MCSEs.
- **Partial Identification Bounds:** Sweeps unidentifiable rival reaction probability $q \in [q_{\min}, q_{\max}]$ to report set-identified intervals $[E_{\min}(\Delta T), E_{\max}(\Delta T)]$.
- **Observational vs. Causal AIPW + Positivity Guard:** Doubly-robust Augmented Inverse Propensity Weighting estimator separating confounded observational associations from conditional causal ATEs, paired with $\Gamma$-sensitivity bounds and an automatic positivity guard (downgrading to `PARTIALLY_IDENTIFIED_BOUNDS` when $>25\%$ of propensities fall outside $[0.05, 0.95]$).

## Programme C — Driver & Constructor Performance Separation (`driver_constructor_separation.py`)
- **Two-Way Hierarchical Bipartite Panel:** Decomposes pace residual $y_{i,c,k,s} = \mu + \theta_i + \psi_{c,s} + \eta_{c,k} + \beta^\top X_{\text{ctx}} + \varepsilon$.
- **AKM Bipartite Graph Identifiability Audit:** Uses `networkx` to enumerate connected components, bridge transfer drivers, and exact unregularized fixed-effects nullspace dimension ($|V| - \text{rank} = n_{\text{components}}$). Explicitly warns when disconnected teams make cross-team driver-vs-car separation unidentifiable without prior assumptions, while preserving car-invariant within-team teammate contrasts and a prior-variance-ratio ($\rho = \sigma^2_d / \sigma^2_c$) sensitivity sweep.

## Programme D — Autonomous Scientific Discovery (`autonomous_discovery.py`)
- **Anti-P-Hacking Two-Stage Protocol:** Outcome-blind design-balance hypothesis generation $\to$ Discovery split (race-clustered block-bootstrap SE + Benjamini–Hochberg FDR) $\to$ Locked untouched Confirmation split (Holm–Bonferroni FWER + sign consistency + cross-season replication) $\to$ VanderWeele–Ding E-value confounding sensitivity $\to$ Full negative & inconclusive result ledger.

## Programme E — Constructor Development & Latent Track Evolution (`development_and_track_evolution.py`)
- **Exact Conjugate NIG BOCPD (Adams & MacKay 2007):** Causal online run-length posterior $P(r_t \mid x_{1:t})$ detecting mid-season upgrade steps without future look-ahead.
- **Kalman Development + Circuit-Archetype State Space:** Separates smooth seasonal development random walk $\mu_r$ from `HIGH_SPEED`, `HIGH_DOWNFORCE`, and `STREET` suitability loadings.
- **Latent Track Evolution Panel:** Smoothness-penalized two-way fixed effects extracting common-mode $\tau_t$ orthogonal to staggered-stint tyre degradation, explicitly disclosing and mathematically proving exact collinearity between constant linear fuel burn and linear track evolution.

## Programme F — Championship Intelligence (`championship_intelligence.py`)
- **Coherent Correlated Season Simulator:** Supports 2022–2025 (20 cars/10 teams) and 2026+ (22 cars/11 teams) FIA points (GP top-10 `101` pts, Sprint top-8 `36` pts, no fastest-lap point from 2025+, tiered shortened-race scales). Enforces exact session points conservation, WDC–WCC accounting identity $\sum_{i \in c} \text{WDC}_i = \text{WCC}_c$, and doubly-stochastic championship rank matrices under correlated teammate car-development shocks.
