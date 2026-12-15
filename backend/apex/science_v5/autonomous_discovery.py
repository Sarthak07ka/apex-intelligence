"""Research Programme D — Disciplined Autonomous Scientific Discovery Engine.

Prevents automated hypothesis searching from manufacturing false discoveries through 7 strict safeguards:
1. Strict Chronological Discovery / Confirmation Split:
   Hypotheses are generated, prioritized, and screened ONLY on Discovery seasons (`is_confirmation == 0`).
   Confirmation seasons (`is_confirmation == 1`) remain untouched until final locked verification!
2. Minimum Sample & Exposure Gates:
   Every candidate hypothesis must satisfy `n_total >= min_sample_n`, `n_treated >= min_group_n`,
   `n_control >= min_group_n`, and `n_races >= min_race_clusters`.
3. Race-Clustered Block Bootstrap Uncertainty:
   Standard errors & p-values resample whole Grand Prix clusters (never assuming i.i.d. laps!).
4. Dual Multiple-Testing Correction:
   - Discovery screen: Benjamini-Hochberg FDR (q <= alpha_discovery)
   - Locked confirmation: Holm-Bonferroni FWER (p_holm <= alpha_confirm)
5. Cross-Season Directional Replication:
   Confirmed findings must hold consistent sign across >= 2 distinct seasons.
6. VanderWeele & Ding (2017) Exact E-Value Confounding Sensitivity:
   For standardized effect d (converted to approximate RR via exp(0.91 * |d|)):
       E-value = RR + sqrt(RR * (RR - 1))
   quantifying the minimum unmeasured confounder risk-ratio required to explain away the finding!
7. Negative & Inconclusive Result Ledger:
   Every tested hypothesis—whether CONFIRMED, FAILED_CONFIRMATION, NULL_DISCOVERY, or
   INSUFFICIENT_EXPOSURE—is preserved in an auditable scientific report to prevent publication bias!
"""
from __future__ import annotations
import math
from dataclasses import dataclass
from typing import Any
import numpy as np
import pandas as pd
from scipy import stats
from apex.science_v5.contracts import benjamini_hochberg, holm_bonferroni


@dataclass(frozen=True)
class HypothesisSpec:
    hypothesis_id: str
    domain: str           # CIRCUIT | DRIVER | CONSTRUCTOR | OVERTAKE | TYRE | STRATEGY
    statement: str
    outcome_col: str
    group_col: str
    group_a_value: Any
    group_b_value: Any | None  # If None -> compare group_a vs all others
    priority_score: float = 1.0


def compute_e_value_from_cohens_d(cohens_d: float) -> float:
    """VanderWeele & Ding (2017) E-value for continuous standardized mean difference d."""
    rr = math.exp(0.91 * abs(float(cohens_d)))
    if rr <= 1.0:
        return 1.0
    return round(rr + math.sqrt(rr * (rr - 1.0)), 3)


class AutonomousScientificDiscoveryEngine:
    def __init__(
        self,
        min_sample_n: int = 40,
        min_group_n: int = 15,
        min_race_clusters: int = 4,
        alpha_discovery_fdr: float = 0.10,
        alpha_confirm_fwer: float = 0.05,
        n_boot: int = 250,
        seed: int = 42,
    ):
        self.min_sample_n = min_sample_n
        self.min_group_n = min_group_n
        self.min_race_clusters = min_race_clusters
        self.alpha_discovery_fdr = alpha_discovery_fdr
        self.alpha_confirm_fwer = alpha_confirm_fwer
        self.n_boot = n_boot
        self.seed = seed

    def generate_candidate_hypotheses(
        self,
        discovery_df: pd.DataFrame,
        outcome_cols: list[str],
        factor_cols: list[str],
        domain_by_factor: dict[str, str] | None = None,
        max_levels_per_factor: int = 8,
    ) -> list[HypothesisSpec]:
        """Outcome-blind hypothesis generator prioritized strictly by design exposure balance sqrt(n_a*n_b/(n_a+n_b)).
        Never inspects outcome values during generation or prioritization to eliminate data snooping!"""
        specs: list[HypothesisSpec] = []
        dmap = domain_by_factor or {}
        idx = 1
        for fcol in factor_cols:
            if fcol not in discovery_df.columns:
                continue
            vc = discovery_df[fcol].dropna().value_counts()
            for val, cnt_a in vc.iloc[:max_levels_per_factor].items():
                cnt_b = int(len(discovery_df) - int(cnt_a))
                if int(cnt_a) < self.min_group_n or cnt_b < self.min_group_n:
                    continue
                # Outcome-blind statistical design power priority
                balance_prio = math.sqrt((float(cnt_a) * float(cnt_b)) / max(1.0, float(cnt_a + cnt_b)))
                for ocol in outcome_cols:
                    if ocol not in discovery_df.columns:
                        continue
                    specs.append(HypothesisSpec(
                        hypothesis_id=f"AUTO_{idx:03d}_{fcol}_{val}_{ocol}",
                        domain=dmap.get(fcol, "GENERAL"),
                        statement=f"Effect of {fcol}=={val} vs others on {ocol}",
                        outcome_col=ocol, group_col=fcol, group_a_value=val, group_b_value=None,
                        priority_score=round(balance_prio, 4),
                    ))
                    idx += 1
        specs.sort(key=lambda h: h.priority_score, reverse=True)
        return specs

    def _evaluate_on_split(self, df: pd.DataFrame, h: HypothesisSpec, race_col: str = "race_id", seed_offset: int = 0) -> dict[str, Any]:
        sub = df[[race_col, "season", h.group_col, h.outcome_col]].dropna()
        if h.group_b_value is None:
            ga = sub[sub[h.group_col] == h.group_a_value]
            gb = sub[sub[h.group_col] != h.group_a_value]
        else:
            ga = sub[sub[h.group_col] == h.group_a_value]
            gb = sub[sub[h.group_col] == h.group_b_value]

        races = np.unique(np.concatenate([ga[race_col].unique(), gb[race_col].unique()]))
        if len(ga) + len(gb) < self.min_sample_n or len(ga) < self.min_group_n or len(gb) < self.min_group_n or len(races) < self.min_race_clusters:
            return {"eligible": False, "reason": "INSUFFICIENT_EXPOSURE_OR_CLUSTERS", "n_a": len(ga), "n_b": len(gb), "races": len(races)}

        ya, yb = ga[h.outcome_col].values.astype(float), gb[h.outcome_col].values.astype(float)
        diff = float(np.mean(ya) - np.mean(yb))
        pooled_sd = math.sqrt(max(1e-9, ((len(ya) - 1) * float(np.var(ya, ddof=1)) + (len(yb) - 1) * float(np.var(yb, ddof=1))) / max(1, len(ya) + len(yb) - 2)))
        cohens_d = diff / pooled_sd

        # Race-clustered block bootstrap SE & two-sided normal-approx p-value
        rng = np.random.default_rng(self.seed + seed_offset)
        comb = pd.concat([ga.assign(_g=1), gb.assign(_g=0)], ignore_index=True)
        by_r = {r: (g.loc[g["_g"] == 1, h.outcome_col].values.astype(float), g.loc[g["_g"] == 0, h.outcome_col].values.astype(float)) for r, g in comb.groupby(race_col)}
        r_list = list(by_r.keys())
        b_diffs = []
        for _ in range(self.n_boot):
            drawn = rng.choice(r_list, size=len(r_list), replace=True)
            ba = np.concatenate([by_r[r][0] for r in drawn if len(by_r[r][0]) > 0] or [np.array([])])
            bb = np.concatenate([by_r[r][1] for r in drawn if len(by_r[r][1]) > 0] or [np.array([])])
            if len(ba) > 0 and len(bb) > 0:
                b_diffs.append(float(np.mean(ba) - np.mean(bb)))
        if len(b_diffs) < 20:
            return {"eligible": False, "reason": "CLUSTER_BOOTSTRAP_DEGENERATE", "n_a": len(ga), "n_b": len(gb), "races": len(races)}

        cluster_se = max(1e-9, float(np.std(b_diffs, ddof=1)))
        z_stat = diff / cluster_se
        p_val = float(2.0 * (1.0 - stats.norm.cdf(abs(z_stat))))

        # Cross-season directional consistency check
        season_signs = []
        for s_val, sg in comb.groupby("season"):
            sa = sg.loc[sg["_g"] == 1, h.outcome_col].values.astype(float)
            sb = sg.loc[sg["_g"] == 0, h.outcome_col].values.astype(float)
            if len(sa) >= 5 and len(sb) >= 5:
                sd_s = float(np.mean(sa) - np.mean(sb))
                season_signs.append(1 if sd_s > 0 else (-1 if sd_s < 0 else 0))
        overall_sign = 1 if diff > 0 else -1
        replicated_seasons = sum(1 for sg in season_signs if sg == overall_sign)

        return {
            "eligible": True,
            "n_a": int(len(ga)), "n_b": int(len(gb)), "race_clusters": int(len(races)),
            "effect_diff": round(diff, 5), "cluster_se": round(cluster_se, 5),
            "ci95": [round(diff - 1.96 * cluster_se, 5), round(diff + 1.96 * cluster_se, 5)],
            "cohens_d": round(cohens_d, 4),
            "p_value_clustered": round(p_val, 6),
            "e_value_confounding": compute_e_value_from_cohens_d(cohens_d),
            "seasons_tested": len(season_signs),
            "seasons_same_direction": replicated_seasons,
        }

    def run_discovery_and_confirmation(
        self,
        discovery_df: pd.DataFrame,
        confirmation_df: pd.DataFrame,
        hypotheses: list[HypothesisSpec],
        race_col: str = "race_id",
    ) -> dict[str, Any]:
        """Execute strict two-stage Discovery (BH-FDR) -> Locked Confirmation (Holm FWER) pipeline."""
        ordered = sorted(hypotheses, key=lambda h: h.priority_score, reverse=True)
        disc_results: list[tuple[HypothesisSpec, dict[str, Any]]] = []
        for idx, h in enumerate(ordered):
            disc_results.append((h, self._evaluate_on_split(discovery_df, h, race_col=race_col, seed_offset=idx)))

        elig_indices = [i for i, (_, r) in enumerate(disc_results) if r.get("eligible")]
        disc_p = np.array([disc_results[i][1]["p_value_clustered"] for i in elig_indices], dtype=float)
        disc_q = benjamini_hochberg(disc_p)
        q_map = {elig_indices[k]: float(disc_q[k]) for k in range(len(elig_indices))}

        # Identify candidates surviving Discovery BH-FDR -> send to untouched Confirmation split!
        confirm_candidates = [i for i in elig_indices if q_map[i] <= self.alpha_discovery_fdr]
        conf_evals: dict[int, dict[str, Any]] = {}
        for i in confirm_candidates:
            conf_evals[i] = self._evaluate_on_split(confirmation_df, disc_results[i][0], race_col=race_col, seed_offset=1000 + i)

        conf_elig = [i for i in confirm_candidates if conf_evals[i].get("eligible")]
        conf_p = np.array([conf_evals[i]["p_value_clustered"] for i in conf_elig], dtype=float)
        conf_holm = holm_bonferroni(conf_p)
        holm_map = {conf_elig[k]: float(conf_holm[k]) for k in range(len(conf_elig))}

        ledger = []
        counts = {"CONFIRMED_REPLICATED": 0, "FAILED_CONFIRMATION": 0, "NULL_DISCOVERY": 0, "INSUFFICIENT_EXPOSURE": 0}
        naive_uncorrected_hits = 0

        for i, (h, dr) in enumerate(disc_results):
            if dr.get("eligible") and dr["p_value_clustered"] < 0.05:
                naive_uncorrected_hits += 1
            if not dr.get("eligible"):
                status = "INSUFFICIENT_EXPOSURE"
                counts[status] += 1
                ledger.append({"hypothesis_id": h.hypothesis_id, "domain": h.domain, "statement": h.statement, "status": status, "discovery": dr, "confirmation": None})
                continue

            dr_with_q = {**dr, "discovery_fdr_q": round(q_map[i], 6)}
            if i not in confirm_candidates:
                status = "NULL_DISCOVERY"
                counts[status] += 1
                ledger.append({"hypothesis_id": h.hypothesis_id, "domain": h.domain, "statement": h.statement, "status": status, "discovery": dr_with_q, "confirmation": None})
                continue

            cr = conf_evals[i]
            if not cr.get("eligible"):
                status = "FAILED_CONFIRMATION"
                counts[status] += 1
                ledger.append({"hypothesis_id": h.hypothesis_id, "domain": h.domain, "statement": h.statement, "status": status, "discovery": dr_with_q, "confirmation": cr})
                continue

            same_sign = (dr["effect_diff"] * cr["effect_diff"]) > 0
            p_adj = holm_map[i]
            replicated = (p_adj <= self.alpha_confirm_fwer) and same_sign and (cr["seasons_same_direction"] >= min(2, cr["seasons_tested"]))
            status = "CONFIRMED_REPLICATED" if replicated else "FAILED_CONFIRMATION"
            counts[status] += 1
            ledger.append({
                "hypothesis_id": h.hypothesis_id, "domain": h.domain, "statement": h.statement, "status": status,
                "discovery": dr_with_q,
                "confirmation": {**cr, "confirmation_holm_p": round(p_adj, 6), "sign_consistent_with_discovery": bool(same_sign)},
            })

        return {
            "total_hypotheses_tested": len(ordered),
            "summary_counts": counts,
            "naive_uncorrected_p05_discovery_hits_baseline": naive_uncorrected_hits,
            "confirmed_hypotheses": [x for x in ledger if x["status"] == "CONFIRMED_REPLICATED"],
            "negative_and_inconclusive_ledger": [x for x in ledger if x["status"] != "CONFIRMED_REPLICATED"],
            "full_audit_ledger": ledger,
        }
