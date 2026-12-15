# Incomplete predictive intelligence checkpoint

The backend now builds and serves three reproducible, research-only forecast evaluations. In each, model fitting and model selection are separated from the chronological test races. The frontend application is unchanged.

| Task | Chronological holdout | Comparator and outcome |
| --- | --- | --- |
| Reported close-gap state in 10 seconds | Monaco 2024, 2,752 scores from 3,952 eligible forecasts | Persistence Brier 0.03951 versus logistic 0.05007. Logistic ranked better by average precision, 0.98147 versus 0.90251 |
| Next recorded lap duration | Monaco 2024, 1,201 scored from 1,217 decisions | Last-lap MAE 1.689 s versus development-selected rolling median 2.066 s and ridge 22.371 s |
| Conditional pit-window cost proxy | Four chronological races, 141 scored stops | Historical median race-weighted MAE 13.59 s versus circuit and lap-window shrinkage 13.62 s. Simultaneous 80%-nominal interval radius 120.04 s |

The close-gap model uses past timing only, and keeps unavailable future observations out of the outcome denominator. Monaco's scoreable forecasts include 937 positives and one scored neutralized decision. This leaves little evidence on performance under neutralisation. Pace uses completed lap durations and observed closeout rather than car telemetry or final classification. Pit-cost predicts an observed stop-window proxy, not the effect of a different stop. Its cohort is conditional on the outcome being observable without an immediately following second stop.

Persistence and the historical median remain benchmarks. The pit interval is too wide for race decisions, and the next-lap rolling median did not beat persistence on the frozen holdout. A genuinely untouched external race corpus remains necessary before publication of operational reliability.

## Reproduction and API

```sh
.venv/bin/python -m research.predict_gap
.venv/bin/python -m research.predict_pace
.venv/bin/python -m research.predict_strategy --races $(printf '2022-%s ' {1..17}) 2023-1 2024-1
.venv/bin/python -W error::ResourceWarning -m unittest discover -s backend
.venv/bin/python -W error::ResourceWarning -m unittest discover -s research/tests
```

The first two commands require the documented indexed races. The third requires the locally acquired Jolpica lap and pit records for its pinned races. Report discovery and inspection use `GET /api/v1/prediction/reports` and `GET /api/v1/prediction/reports/{report_id}`. The ZIP contains compact aggregate results rather than raw data or trained model binaries.

## Release gates

Each target needs a timestamped availability contract, missing-data policy and meaningful naive baseline. Reserve multiple future races and tracks before tuning. Report race-grouped error and calibration and specify tolerance for operational use. Build an independently adjudicated and representative positive/negative opportunity corpus before forecasting successful passes, defences or rare incidents. Realized interval readings do not supply those labels. Do not promote a decision model if lift, uncertainty, or evidence coverage fails its declared use case. See the [quality registry](frontend_contracts/quality_registry.json) for objective gates across the remaining backend and [completion registry](frontend_contracts/completion_registry.json) for scope.

Documented experiments: [close gap](research/PREDICT_GAP.md), [next lap](research/PREDICTIVE_PACE.md), [pit cost](research/PIT_COST_BACKTEST.md).

## Additional no-refit replication

Monaco 2023 was excluded from the original split, and its index became available after the previous checkpoint. The replication loaded the saved model without refitting, checked chronology and archived its input SHA-256. On 2,881 scored forecasts from 4,224 issued, persistence achieved Brier 0.03071 versus 0.04293 for logistic and 0.04339 for the intercept-calibrated variant. The result reinforces the earlier probability comparison, with limited geographic transfer because both tests are at Monaco. Reproduce with `.venv/bin/python -m research.replicate_gap 2023-6`. Read it at `/api/v1/prediction/reports/close-gap-replication`.

A separate [blinded adjudication protocol](research/ADJUDICATION_PROTOCOL.md) now samples windows both with and without a provider candidate. Unreviewed controls remain unlabelled. The initial packet is awaiting independent historical review, so no pass detector precision, recall or probability estimate is released.
