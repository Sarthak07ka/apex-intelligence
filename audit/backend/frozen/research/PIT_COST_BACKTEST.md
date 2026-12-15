# Conditional pit-window cost backtest

The model asks how much time the stop lap and the next lap add relative to the same driver's pre-stop pace. The decision timestamp is immediately after completed lap n-1, when a stop on lap n is assumed. The result becomes observable after lap n+1. The input reference uses the median of available timing records in the preceding eight laps, at least four, excluding the opening lap and nearby laps around previous known stops. An immediately subsequent pit stop invalidates the outcome window. Missingness and exclusion counts are reported because this study estimates a proxy among measurable historical stops.

The comparator uses only the planned lap bucket and race circuit, which are known at decision time. Its offsets shrink to the baseline when only a few past races support a circuit and lap bucket. Races have equal weight in forming training centers and in evaluation. No future lap, final result, subsequent stop or event label contributes to a predictor. Historical race dates determine the split. The physical stop loss is not isolated from weather, tyres, traffic, fuel, safety cars or lap-record conventions.

## Documented evaluation checkpoint

The first look used 19 races, including the first 17 rounds of 2022 and Bahrain in 2023 and 2024. Eleven chronologically earliest races were used for training and four following races for interval calibration. The final four races (2022 rounds 16 and 17, Bahrain 2023 and Bahrain 2024) supplied 141 stop observations. These races were held outside fitting and interval calibration. No tuning was performed against their results. Subsequent experiments should reserve newer races separately because the results of these four races are now known.

| Comparator | Race-weighted MAE | Race-weighted RMSE | Held-out races enclosed |
| --- | ---: | ---: | ---: |
| Historical median | 13.59 s | 23.99 s | 4/4 |
| Shrunken circuit and stop window | 13.62 s | 24.01 s | 4/4 |

The nominal 80% simultaneous prediction interval ranked the maximum absolute residual from each calibration race. This avoids treating repeat stops as independent. With only four calibration races it takes their largest residual. The resulting radius was 120.04 s for both models. This interval is too wide to support a practical choice between nearby pit windows. Coverage on four heterogeneous held-out races also gives weak evidence about generalisation. The circuit comparator did not improve the historical median overall. The simple baseline's per-race MAE ranged from 4.04 s to 27.95 s; the two 2022 races were harder than the Bahrain cases, but this design cannot attribute the differences to circuit, race phase or year.

The model remains research-only. For a credible strategy decision kernel, join sanctioned phase and pit-lane timing information at the decision timestamp, define separate neutralised and green-flag targets, and reserve more chronological races. The observed projection cannot establish what would have happened under a different strategy.

## Reproduce

```sh
.venv/bin/python -m research.predict_strategy --races $(printf '2022-%s ' {1..17}) 2023-1 2024-1
.venv/bin/python -W error::ResourceWarning -m unittest discover -s research/tests -p 'test_predict_strategy.py'
```

The report stays at `research/data/predict_strategy.json`. The command without pinned races reads the latest eligible paired lap and pit data and may use a different split as backfill advances. There is no live inference endpoint that treats this backtest as an approved model.
