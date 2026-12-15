from __future__ import annotations
import unittest
import numpy as np
import pandas as pd
from apex.science_v5.autonomous_discovery import AutonomousScientificDiscoveryEngine, HypothesisSpec, compute_e_value_from_cohens_d


class TestV5ProgrammeDAutonomousDiscovery(unittest.TestCase):
    def test_01_adversarial_pure_null_100_hypotheses_prevents_manufactured_discoveries(self):
        """Adversarial anti-p-hacking test: feed 60 pure-noise hypotheses across Discovery & Confirmation splits.
        Naive p<0.05 produces spurious hits; the two-stage BH-FDR + Holm-FWER engine must reject them!"""
        rng = np.random.default_rng(101)
        rows = []
        for season in (2023, 2024, 2025, 2026):
            for r in range(1, 9):
                race_shock = float(rng.normal(0.0, 0.45))  # Race-level clustering!
                for i in range(16):
                    row = {"race_id": f"{season}_R{r:02d}", "season": season, "y": race_shock + float(rng.normal(0.0, 1.0))}
                    for k in range(60):
                        row[f"f_{k}"] = int(rng.random() < 0.5)
                    rows.append(row)
        df = pd.DataFrame(rows)
        disc_df = df[df["season"].isin([2023, 2024])]
        conf_df = df[df["season"].isin([2025, 2026])]
        hyps = [HypothesisSpec(f"NULL_{k:02d}", "OVERTAKE", f"Null test {k}", "y", f"f_{k}", 1, 0) for k in range(60)]

        eng = AutonomousScientificDiscoveryEngine(n_boot=150, seed=42)
        rep = eng.run_discovery_and_confirmation(disc_df, conf_df, hyps)
        self.assertEqual(rep["summary_counts"]["CONFIRMED_REPLICATED"], 0)
        self.assertEqual(len(rep["negative_and_inconclusive_ledger"]), 60)

    def test_02_recovers_true_replicated_effect_rejects_spurious_one_season_artifact_and_computes_e_value(self):
        rng = np.random.default_rng(202)
        rows = []
        for season in (2023, 2024, 2025, 2026):
            for r in range(1, 9):
                for i in range(20):
                    g_true = int(rng.random() < 0.5)
                    g_spurious = int(rng.random() < 0.5)
                    # True effect (+0.95) persists across ALL 4 seasons; spurious effect (+0.90) exists ONLY in Discovery!
                    eff_spur = 0.90 if season in (2023, 2024) else 0.0
                    y = 0.95 * g_true + eff_spur * g_spurious + float(rng.normal(0.0, 0.85))
                    rows.append({"race_id": f"{season}_R{r:02d}", "season": season, "y": y, "g_true": g_true, "g_spurious": g_spurious, "g_rare": int(i == 0 and r == 1)})
        df = pd.DataFrame(rows)
        disc_df, conf_df = df[df["season"].isin([2023, 2024])], df[df["season"].isin([2025, 2026])]
        hyps = [
            HypothesisSpec("H_TRUE", "TYRE", "Fresh tyre advantage", "y", "g_true", 1, 0, priority_score=2.0),
            HypothesisSpec("H_SPURIOUS", "STRATEGY", "Discovery-only artifact", "y", "g_spurious", 1, 0, priority_score=1.5),
            HypothesisSpec("H_LOW_EXP", "CIRCUIT", "Underexposed condition", "y", "g_rare", 1, 0, priority_score=1.0),
        ]
        rep = AutonomousScientificDiscoveryEngine(n_boot=200, seed=7).run_discovery_and_confirmation(disc_df, conf_df, hyps)
        confirmed_ids = [x["hypothesis_id"] for x in rep["confirmed_hypotheses"]]
        self.assertEqual(confirmed_ids, ["H_TRUE"])
        status_map = {x["hypothesis_id"]: x["status"] for x in rep["full_audit_ledger"]}
        self.assertEqual(status_map["H_SPURIOUS"], "FAILED_CONFIRMATION")
        self.assertEqual(status_map["H_LOW_EXP"], "INSUFFICIENT_EXPOSURE")
        # E-value for d=1.0 -> RR=exp(0.91)=2.484 -> E = 2.484 + sqrt(2.484*1.484) = 4.404
        self.assertAlmostEqual(compute_e_value_from_cohens_d(1.0), 4.404, places=2)
