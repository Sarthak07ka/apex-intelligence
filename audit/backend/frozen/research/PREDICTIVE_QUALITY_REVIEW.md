# Predictive release assessment

The [quality registry](../frontend_contracts/quality_registry.json) states the 22 backend quality gates at baseline commit 3f379ff. This review evaluates the three research backtests added after that baseline. None qualifies for live use. The reviewer reproduced their evaluation functions on the local race indexes and catalog without changing their splits or fitting code. Eleven targeted predictive tests passed. This is an independent implementation review within the project, with no external certification.

| Research target | Reproduced finding | Release implication |
| --- | --- | --- |
| Next recorded lap duration | On Monaco, the preselected rolling median returned 2.066 s MAE. Last lap returned 1.689 s and ridge 22.371 s. | Keep last lap as the primary comparator. One circuit cannot establish interval transfer. |
| Reported gap ≤1 s at ten seconds | Persistence Brier 0.03951, logistic 0.05007, calibrated logistic 0.05013. Logistic average precision was 0.98147 versus 0.90251 for persistence. | A ranking improvement does not establish useful probability calibration. This target has no defending-driver identity or pass outcome. |
| Conditional observed pit-window excess | Across four held-out races, historical median MAE 13.585 s versus 13.616 s for the circuit comparator. Each 80% simultaneous calibration radius was 120.043 s. | Neither model supports choosing between nearby pit windows. Observed conditional costs do not identify causal effects of alternate decisions. |

## Timestamp and split review

**Pace.** Feature construction uses completed records at or before the cutoff and freezes the earliest observed completion when duplicate records differ. Future durations supply labels only. Walk-forward tuning and separate calibration come before Monaco evaluation. The reconstructed cutoff assumes a provider lap observation would be available at the reconstructed completion time. Current tests do not establish actual historical publication latency. A target lap may already have started by the reconstructed cutoff where source times overlap. Define which overlap cases constitute a valid real-time product prediction before deployment.

**Gap.** Lookback features use bounded prior samples. Targets are later observations between the cutoff and the future horizon, subject to freshness. A row can be eligible at prediction time and unscored when its future observation is unavailable, lapped or missing. Holdout metrics are conditional on those future numeric rows, which can change across venue or phase. The fitting path receives only development and calibration rows. A subsequent experiment should freeze separate evaluation jobs and explicit input digests so that loading the holdout becomes an auditable event, even if code access to holdout rows does not currently send them into fitting.

**Pit-window excess.** The known lap and circuit are features and the assumed stop decision defines the cohort. A subsequent stop and missing lap timings are used exclusively to decide whether the realised target can be scored. The pre-stop reference contains only previous lap durations. The chronological holdout is auditable using the pinned race IDs. The release experiment should hash pinned inputs too, because a repaired catalog can otherwise change the results while retaining race IDs.

## Promotion criteria

Before deployment, freeze additional races that have never influenced this target's design and replicate baseline comparisons by race, circuit and phase. Report coverage, interval width and decision-time eligibility together. Predeclare a meaningful error or calibration improvement and assess its uncertainty using race-grouped evidence. Audit feature availability with receipt-time data if accessible. For a decision-support release, the interval must also discriminate between the relevant action costs. For pass and defensive prediction, independently adjudicated pair-level successful and unsuccessful episodes are a separate prerequisite. Compare the target's observed event rate to its review coverage before training.

Reproduction on the audited checkpoint:

```sh
.venv/bin/python -W error::ResourceWarning -m unittest discover -s research/tests -p 'test_predict*.py'
.venv/bin/python -m research.predict_pace
.venv/bin/python -m research.predict_gap
.venv/bin/python -m research.predict_strategy --races $(printf '2022-%s ' {1..17}) 2023-1 2024-1
```

Read each model's target and availability definition before pooling metrics. [Pace](PREDICTIVE_PACE.md) · [Gap](PREDICT_GAP.md) · [Pit-window study](PIT_COST_BACKTEST.md)
