# Next-lap duration backtest

A fixed-horizon forecast is made at the previous lap's approximate completion timestamp, derived from its OpenF1 start and observed duration. The target is the next numbered lap's eventual observed duration. The last lap and up to two consecutively numbered, already completed laps supply pace references. Features exclude target telemetry, next pit timing, final classification, finish status and post-event analysis. A later duplicate cannot retrospectively change a decision. Missing, overlapping or ambiguous outcomes are counted as unscored. Pit and race-neutralisation laps remain eligible when their timing is available. The model predicts recorded race lap duration, not clean-air or tyre-only pace.

- Development races are Bahrain, Jeddah, Melbourne and Baku 2023. Every validation race is later than all its fitting races. Model choice minimizes equally weighted, walk-forward race MAE.
- Calibration uses Miami 2023, with each model refit only on the four development races. The symmetric interval radius is the finite-sample 90% absolute-residual quantile.
- Monaco 2024 is a held-out race. Its timings are opened after model choice, training and calibration. It was not used to select features or estimate model weights for this run.
- The prediction timestamp is reconstructed within the historical archive. Actual provider publication delay is unknown. Laps and nearby drivers have correlated errors, and cross-race residuals are not exchangeable. The calibration band has no distribution-free guarantee for the next event.

| Model | Walk-forward mean race MAE | Monaco MAE | Monaco RMSE | 90% band empirical coverage |
| --- | ---: | ---: | ---: | ---: |
| Last recorded lap | 37.791 s | 1.689 s | 7.647 s | 85.60% |
| Median of up to three recent recorded laps | 28.401 s | 2.066 s | 8.532 s | 93.42% |
| Ridge on the rolling-median residual | 44.124 s | 22.371 s | 32.755 s | 65.28% |

The pre-holdout selector chose the rolling median, which underperformed last-lap persistence on Monaco MAE and RMSE. The ridge failed strongly on both partitions. Its features are the last-minus-rolling pace delta, the completed lap's pit-out indicator, and completed lap number. The output records standardization, weights, and intercept for reproduction, not as causal attributions. Absolute errors are dominated in part by very long timing records during interrupted or atypical laps. The experiment retained them and is intentionally conservative about what can be forecast in a general race context. Calibration coverage is reported alongside its width so a wide band cannot masquerade as precision.

Monaco had 1,217 decision rows, including 1,201 scored target durations. This is a single temporal holdout with no professional-quality or deployment claim. A later iteration must use newly frozen races, retain these results, report green-flag and neutralisation separately using *as-of* evidence, and compare robust models only after fixing the new validation protocol.

Reproduce locally after materializing the six race indexes with `.venv/bin/python -m research.session_index SEASON ROUND` or the incremental worker:

```sh
.venv/bin/python -m research.predict_pace
.venv/bin/python -m unittest discover -s research/tests -p 'test_predict_pace.py'
```

The generated local artifact `research/data/predictive_pace.json` is an evaluation report and is not committed. The report records race identities, source hashes, chronological folds, metrics and promotion status. No raw records or row-level telemetry are needed in the handover export.
