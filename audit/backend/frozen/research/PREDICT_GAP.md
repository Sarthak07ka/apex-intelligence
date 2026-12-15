# Ten-second close-gap backtest

The target is a numeric provider interval of at most 1.0 s at the future observation cut. It describes timing data, including any observed pit-cycle or neutralized situations. It neither identifies the leading car nor forecasts a successful overtake. [OpenF1 interval definitions](https://openf1.org/docs/#intervals)

From each race-control start timestamp, construct non-overlapping ten-second prediction snapshots per driver beginning 20 seconds after the start. At each snapshot, use only the latest numeric timing row at or before the cutoff and a strictly earlier row at or before the five-second lookback cutoff. Both have a 3 s freshness cap. The features are log1p current gap, recent change in log gap, and current packet age. Positive numeric gap-to-leader and interval fields are required. A separate future lookup at the prediction timestamp plus 10 s supplies a target only if a strictly post-prediction record is available inside the freshness window and contains the same numeric fields. Missing and lapped outcomes are unscored, not negatives. Race-control finish is an evaluation boundary and never a model feature. Provider timestamps are proxies for historical availability because no receipt-time log is retained.

The split is fixed in source by race start: 2023 Bahrain, Jeddah, Australia and Azerbaijan to train; Miami 2023 for intercept calibration; Monaco 2024 for the forecast holdout. Monaco has been used for other exploratory APEX work, so it is not a pristine project-wide holdout. This experiment does not use its observations during fitting. Standardization is learned from the development races only. Compare smoothed development prevalence, persistence conditioned on the current timing state, fixed L2 logistic regression and a separately fitted intercept adjustment.

| Monaco 2024 | Brier | Log loss | Average precision |
| --- | ---: | ---: | ---: |
| Development prevalence | 0.22577 | 0.64417 | 0.34048 |
| Persistence | 0.03951 | 0.17023 | 0.90251 |
| Logistic | 0.05007 | 0.19139 | 0.98147 |
| Intercept-calibrated logistic | 0.05013 | 0.19148 | 0.98147 |

The holdout had 17,140 scheduled decision times across drivers, 3,952 eligible forecasts, and 2,752 scored outcomes, including 937 positives. Logistic improved ranking but lost on the two probability-error measures. The experiment promotes no model and exposes no live inference. Outcome-dependent missingness and within-race dependence limit transfer claims. The development-fitted persistence baseline remains the comparator for future work. Obtain additional pre-registered independent race holdouts before treating probability estimates as deployable.

Run `.venv/bin/python -m research.predict_gap` after all six indexes are built. The local report includes versioned inputs, eligibility counts, coefficients, ten-bin calibration summaries and holdout metrics. The code tests that future observations cannot change cutoff features, held-out labels cannot change model fitting, and stale or lapped observations cannot produce a forecast.
