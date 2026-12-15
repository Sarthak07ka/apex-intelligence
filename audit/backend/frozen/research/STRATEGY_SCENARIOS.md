# Paired strategy scenario engine

`research.strategy_scenarios.evaluate_scenarios` compares staying out with a set of proposed single-stop windows. It accepts the same seven positional inputs as the existing deterministic strategy model. With zero uncertainty, unit phase multipliers and zero traffic penalties, it reproduces its time deltas. The baseline and each stop plan use the same simulated race draw, so differences reflect changes in tyre state, traffic exposure and pit timing within the stated model.

The old and new tyre pace residuals are two stationary Gaussian AR(1) paths indexed by race lap. The innovation coupling gives the caller-selected contemporaneous correlation between states. By construction, identical tyre-state assumptions and perfect coupling cancel in every time delta. A deterministic neutralisation schedule scales relative pace differences and stop cost independently. `neutralisation_laps` is one-based within the forecast horizon. For a stop after `k` completed laps, the pit phase is assigned from lap `k+1`. This convention describes the scenario and may differ from a source's official pit-lap convention.

One nonnegative Gaussian stop-loss draw is reused across potential stop windows. One scenario-level traffic severity draw offsets every positive option-specific traffic penalty before clipping. Traffic penalties are entered by the caller rather than inferred from track position. A zero penalty remains zero. Clipping means the input values with nonzero uncertainty are pre-clipping Gaussian locations rather than realized means.

For each option the engine returns mean, 5th, 50th and 95th percentile time delta relative to staying out, the fraction of simulations faster than staying out, fraction tied for fastest, and mean regret relative to the fastest option in the same draw. Negative deltas mean the option was faster in the simulated scenario. Ties count toward every option involved and the tied-or-best fractions may sum above 1. These metrics are conditional on scenario assumptions. There are no calibrated race probabilities.

## Reproduction

```sh
.venv/bin/python -W error::ResourceWarning -m unittest discover -s research/tests -p test_strategy_scenarios.py
.venv/bin/python - <<'PY'
from research.strategy_scenarios import evaluate_scenarios
result = evaluate_scenarios(
    18, 14, [0, 2, 5], .11, .07, -.45, 22,
    neutralisation_laps=[3, 4], neutralisation_pace_fraction=.15,
    neutralisation_pit_cost_fraction=.6, traffic_s_by_option={"0": 3, "2": 1, "5": 4},
    pace_sd_s=.35, pit_cost_sd_s=1.3, traffic_sd_s=.75, draws=2000, seed=18,
)
print(result["options"])
PY
```

These are invented scenario inputs, not a historical replay. In this seeded example, pitting after two completed laps is fastest in all 2,000 draws with a mean 22.01 s gain relative to staying out. Removing the neutralisation and traffic assumptions instead favours an immediate stop by a mean 19.75 s. The reversal demonstrates sensitivity to the specified phase and traffic, not support for either real strategy.

Six targeted tests exercise pair arithmetic, equivalence to the original deterministic contract, clipping guards and invalid inputs, neutralisation and traffic timing, paired correlation cancellation and measured AR(1) dependence, and seeded reproducibility. One local reported wall-time measurement for 5,000 draws, 100 laps and 100 stop options was approximately 0.09 s. It is not a steady-state performance guarantee.

## Limits and release work

The scenario has no competing-car model, weather transitions, future neutralisation probabilities, rules enforcement or multi-stop optimization. Traffic effects and tyre-state residuals can be very different in real races. Monte Carlo sampling quantifies the specified input model; it does not correct input bias. Before any operational use, fit parameters on complete historical races, reserve separate circuits for backtests, and evaluate whether realized decision regret improves on explicit baselines.
