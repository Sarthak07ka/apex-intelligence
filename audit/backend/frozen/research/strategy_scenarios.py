"""Paired counterfactual stint scenarios under explicit pace, traffic and phase assumptions."""
from collections.abc import Mapping
import math

import numpy as np


def _bounded(name, value, low, high):
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.number)):
        raise ValueError(f"{name} must be numeric")
    if not math.isfinite(value) or not low <= value <= high:
        raise ValueError(f"{name} must be between {low} and {high}")
    return float(value)


def _integer(name, value, low, high):
    if (isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, np.integer))
            or not low <= value <= high):
        raise ValueError(f"{name} must be an integer between {low} and {high}")
    return int(value)


def _ar1_pair(draws, laps, serial_correlation, state_correlation, rng):
    """Two standardized stationary AR(1) paths with contemporaneous correlation."""
    z = rng.standard_normal((draws, laps))
    independent = rng.standard_normal((draws, laps))
    coupled = state_correlation * z + math.sqrt(1 - state_correlation**2) * independent
    scale = math.sqrt(1 - serial_correlation**2)
    for lap in range(1, laps):
        z[:, lap] = serial_correlation * z[:, lap - 1] + scale * z[:, lap]
        coupled[:, lap] = serial_correlation * coupled[:, lap - 1] + scale * coupled[:, lap]
    return z, coupled


def evaluate_scenarios(
    laps_remaining, old_age, candidate_after, old_slope, new_slope, new_delta, pit_cost,
    *, neutralisation_laps=(), neutralisation_pace_fraction=1.0,
    neutralisation_pit_cost_fraction=1.0, traffic_s_by_option=None, pace_sd_s=0.0,
    serial_correlation=0.5, tyre_state_correlation=0.6, pit_cost_sd_s=0.0,
    traffic_sd_s=0.0, draws=1000, seed=2026,
):
    """Compare one-stop windows and staying out on shared simulated race paths.

    Offsets are relative to an arbitrary common baseline in seconds. Negative delta
    is faster than staying out. Neutralisation laps are one-based within the horizon;
    pitting after k completed laps uses the phase on lap k+1 for the fixed pit loss.
    Per-option traffic penalties are scenario inputs, keyed by 'stay_out' or a
    candidate's completed-lap count as a string.
    """
    laps = _integer("laps_remaining", laps_remaining, 1, 100)
    age = _integer("old_age", old_age, 0, 100)
    if (not isinstance(candidate_after, (list, tuple, range)) or not candidate_after
            or len(candidate_after) > 100):
        raise ValueError("candidate_after requires 1–100 integer pit windows")
    candidates = sorted({_integer("pit window", lap, 0, laps - 1) for lap in candidate_after})
    if not isinstance(neutralisation_laps, (list, tuple, range)) or len(neutralisation_laps) > 100:
        raise ValueError("neutralisation_laps must be a sequence of at most 100 lap numbers")
    neutral = sorted({_integer("neutralisation lap", lap, 1, laps) for lap in neutralisation_laps})
    old_rate = _bounded("old_slope", old_slope, -300, 300)
    new_rate = _bounded("new_slope", new_slope, -300, 300)
    offset = _bounded("new_delta", new_delta, -300, 300)
    stop_loss = _bounded("pit_cost", pit_cost, 0, 300)
    pace_fraction = _bounded("neutralisation_pace_fraction", neutralisation_pace_fraction, 0, 1)
    loss_fraction = _bounded("neutralisation_pit_cost_fraction", neutralisation_pit_cost_fraction, 0, 1)
    pace_sd = _bounded("pace_sd_s", pace_sd_s, 0, 30)
    serial = _bounded("serial_correlation", serial_correlation, -0.99, 0.99)
    tyre_corr = _bounded("tyre_state_correlation", tyre_state_correlation, -1, 1)
    stop_sd = _bounded("pit_cost_sd_s", pit_cost_sd_s, 0, 30)
    traffic_sd = _bounded("traffic_sd_s", traffic_sd_s, 0, 30)
    n = _integer("draws", draws, 1, 5000)
    random_seed = _integer("seed", seed, 0, 2**32 - 1)
    options = ["stay_out", *(str(value) for value in candidates)]
    traffic = dict.fromkeys(options, 0.0)
    if traffic_s_by_option is not None:
        if not isinstance(traffic_s_by_option, Mapping) or not set(traffic_s_by_option) <= set(options):
            raise ValueError("traffic_s_by_option keys must match stay_out or a selected pit window")
        traffic.update({key: _bounded("traffic penalty", value, 0, 300)
                        for key, value in traffic_s_by_option.items()})
        if traffic_sd and not any(traffic.values()):
            raise ValueError("traffic_sd_s requires at least one positive option traffic penalty")
    elif traffic_sd:
        raise ValueError("traffic_sd_s requires explicit option traffic penalties")

    rng = np.random.default_rng(random_seed)
    lap_number = np.arange(laps)
    pace_weight = np.ones(laps)
    cost_weight = np.ones(laps)
    if neutral:
        pace_weight[np.array(neutral) - 1] = pace_fraction
        cost_weight[np.array(neutral) - 1] = loss_fraction
    if pace_sd:
        old_noise, new_noise = _ar1_pair(n, laps, serial, tyre_corr, rng)
    else:
        old_noise = new_noise = np.zeros((n, laps))
    old_curves = (old_rate * (age + lap_number) + pace_sd * old_noise) * pace_weight
    old_prefix = np.pad(np.cumsum(old_curves, axis=1), ((0, 0), (1, 0)))
    # The hypothetical stop and traffic severity share respective shocks across options.
    stop_draw = np.maximum(0, stop_loss + stop_sd * rng.standard_normal(n))
    traffic_shock = traffic_sd * rng.standard_normal(n)
    traffic_draws = {key: np.maximum(0, penalty + traffic_shock) if penalty else np.zeros(n)
                     for key, penalty in traffic.items()}
    baseline = old_prefix[:, -1] + traffic_draws["stay_out"]
    deltas = [np.zeros(n)]
    for after in candidates:
        new_pace = (offset + new_rate * (lap_number[after:] - after)
                    + pace_sd * new_noise[:, after:]) * pace_weight[after:]
        total = (old_prefix[:, after] + new_pace.sum(axis=1)
                 + stop_draw * cost_weight[after] + traffic_draws[str(after)])
        deltas.append(total - baseline)

    outcomes = np.column_stack(deltas)
    draw_best = outcomes.min(axis=1)
    summaries = []
    for i, option in enumerate(options):
        sample = outcomes[:, i]
        p05, p50, p95 = np.quantile(sample, (0.05, 0.5, 0.95))
        summaries.append({
            "option": option,
            "pit_after_completed_laps": None if i == 0 else candidates[i - 1],
            "delta_vs_stay_out_s": {
                "mean": round(float(sample.mean()), 4),
                "p05": round(float(p05), 4), "p50": round(float(p50), 4), "p95": round(float(p95), 4),
            },
            "simulated_fraction_faster_than_stay_out": round(float(np.mean(sample < -1e-9)), 6),
            "simulated_fraction_tied_or_best": round(float(np.mean(sample <= draw_best + 1e-9)), 6),
            "mean_regret_s": round(float(np.mean(sample - draw_best)), 4),
        })
    return {
        "evidence": "simulation",
        "model_version": "paired-stint-scenarios-v1",
        "calibration_status": "illustrative_assumptions_not_historically_calibrated",
        "options": summaries,
        "inputs": {
            "laps_remaining": laps, "old_age": age, "candidate_after": candidates,
            "old_slope": old_rate, "new_slope": new_rate, "new_delta": offset, "pit_cost": stop_loss,
            "neutralisation_laps": neutral, "neutralisation_pace_fraction": pace_fraction,
            "neutralisation_pit_cost_fraction": loss_fraction, "traffic_s_by_option": traffic,
            "pace_sd_s": pace_sd, "serial_correlation": serial, "tyre_state_correlation": tyre_corr,
            "pit_cost_sd_s": stop_sd, "traffic_sd_s": traffic_sd, "draws": n, "seed": random_seed,
        },
        "assumptions": [
            "Linear tyre-age effects relative to a common omitted lap-time baseline.",
            "Paired stationary Gaussian AR(1) pace residuals correlated across tyre states.",
            "User-supplied neutralisation schedule discounts pace differences on those laps.",
            "Same draw of nonnegative pit loss across options; phase discount applied to the first lap after stopping.",
            "Declared traffic penalties share one Gaussian severity shock; nonnegative clipping and no dynamic track position.",
            "Stay-out reference and one-stop options only; tyre regulations, tyre failure and strategy feasibility are external inputs.",
        ],
        "interpretation": "The quantiles and fractions describe supplied scenarios. They are neither forecast confidence nor strategy recommendations.",
    }
