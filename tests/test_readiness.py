import json
import random
import unittest
from pathlib import Path

from apthq import audit, multiple, signals
from apthq.backtest import backtest
from apthq.metrics import returns
from apthq.nulls import _null_path, null_search
from apthq.research import compare, experiment, grid, walk_forward
from apthq.tools import read_csv


class ReadinessTests(unittest.TestCase):
    def test_unready_candidate_wins_default_but_common_is_incomparable(self):
        p = [100, 101, 102, 100, 99, 98, 97, 96, 95]
        specs = grid("momentum", window=[1, 4])
        legacy = audit.audit(p, 4, specs, samples=1)
        self.assertEqual(legacy["winner"], 1)
        first, last = legacy["trials"]
        self.assertAlmostEqual(first["score"], -0.0588235294117647)
        self.assertEqual(last["score"], 0)
        self.assertEqual(first["eligible_intervals"], 2)
        self.assertEqual(last["eligible_intervals"], 0)
        self.assertEqual(last["first_valid_decision"], 4)
        self.assertEqual(last["first_fill_opportunity"], 5)
        self.assertIsNone(last["first_fill_index"])
        self.assertEqual(first["first_fill_index"], 2)
        for r in compare(p[:5], specs, eligibility="common_ready"):
            self.assertEqual(r["status"], "incomparable")
            self.assertIsNone(r["score"])
        aligned = audit.audit(p, 4, specs, samples=1, eligibility="common_ready")
        self.assertIsNone(aligned["winner"])
        self.assertIsNone(aligned["holdout"])
        self.assertEqual(aligned["status"], "incomparable")
        self.assertEqual(aligned["null"]["status"], "incomparable")
        self.assertIsNone(aligned["null"]["pvalue"])
        self.assertEqual(aligned["null"]["samples"], 0)
        for run in (walk_forward, experiment):
            with self.assertRaisesRegex(ValueError, "no common eligible intervals"):
                run(p, 4, 4, specs, eligibility="common_ready")

    def test_intentional_cash_and_quiet_signal(self):
        specs = [{"name": "cash"}, {"name": "momentum", "window": 2, "threshold": 10}]
        ranked = compare([100] * 10, specs, eligibility="common_ready")
        for row in ranked:
            self.assertIsNone(row["first_fill_index"])
            self.assertEqual(row["status"], "ok")
            self.assertEqual(row["scored_intervals"], 6)
            self.assertEqual(row["stats"]["bars"], 6)
        self.assertEqual(ranked[0]["first_valid_decision"], 0)
        self.assertEqual(ranked[1]["first_valid_decision"], 2)
        self.assertEqual(ranked[0]["candidate"], {"name": "cash"})

    def test_first_ready_per_strategy(self):
        for name, expected in {
            "momentum": 20,
            "breakout": 20,
            "trend": 29,
            "reversion": 19,
            "rsi_reversion": 14,
            "macd": 33,
            "vol_momentum": 20,
            "regression_trend": 19,
            "adaptive_trend": 10,
            "ensemble": 20,
            "cash": 0,
        }.items():
            self.assertEqual(signals.first_valid_decision(name), expected)
        self.assertEqual(
            signals.first_valid_decision("vol_momentum", window=2, risk_window=10), 10
        )
        self.assertEqual(signals.first_valid_decision("macd", slow=22, smooth=7), 27)

    def test_unfilled_signal_and_effective_partition(self):
        p = list(range(100, 116))
        specs = grid("momentum", window=[1, 3])
        row = compare(p, specs, band=1)[0]
        self.assertEqual(row["first_nonzero_decision"], 1)
        self.assertIsNone(row["first_fill_index"])
        # Ten training returns minus four warm-up intervals gives six, not ten.
        opts = dict(train=10, candidates=specs, eligibility="common_ready")
        with self.assertRaisesRegex(ValueError, "6 scored intervals"):
            audit.audit(p, blocks=4, samples=1, **opts)
        valid = audit.audit(p, blocks=6, samples=1, **opts)
        self.assertEqual(valid["selection"]["block_size"], 1)
        table = audit.training_sensitivity(p, blocks=[4, 6], sample_counts=[1, 3], **opts)
        self.assertEqual(table["pbo"][0]["status"], "incompatible_blocks")
        self.assertEqual(table["pbo"][1], valid["selection"])
        self.assertEqual(table["null"][0]["pvalue"], valid["null"]["pvalue"])

    def test_common_ready_flat_replay_and_same_random_search(self):
        p = [100, 108, 93, 104, 95, 92, 94, 87, 102, 106, 108, 104, 120]
        specs = grid("momentum", window=[1, 3])
        options = {"eligibility": "common_ready", "lag": 1, "fee_bps": 30}
        rows = compare(p, specs, **options)
        for row in rows:
            path = signals.signal(prices=p, **row["candidate"])
            direct = backtest(p[4:], path[3:-1], lag=0, fee_bps=30)
            self.assertEqual(row["stats"], direct["stats"])
            self.assertEqual(row["scored_intervals"], 8)
        result = audit.audit(p, 8, specs, samples=5, blocks=2, seed=3, **options)
        self.assertEqual(result["selection"]["observations"], 4)
        self.assertEqual(
            result["trials"][result["winner"]]["score"], result["null"]["observed_max"]
        )
        rng = random.Random(3)
        magnitudes = list(map(abs, returns(p[:9])))
        expected = [
            compare(_null_path(p[0], magnitudes, rng), specs, **options)[0]["score"]
            for _ in range(5)
        ]
        self.assertEqual(result["null"]["null_maxima"], expected)
        with self.assertRaises(ValueError):
            null_search(p, specs, samples=1, eligibility="typo")

    def test_reference_timing_and_fold_boundary(self):
        prices = list(range(100, 120))
        choices = [{"name": "momentum", "window": 3}, {"name": "breakout", "window": 5}]
        for gap in (0, 2):
            run = experiment(prices, 12, 7 - gap, choices, gap=gap, lag=2)
            held = audit.audit(prices, 12, choices, gap=gap, lag=2, samples=1)["holdout"]
            self.assertEqual(run["reference_timing"], "precommitted")
            self.assertEqual(held["reference_timing"], "selection_lag")
            self.assertEqual(run["fold_boundary"], "flat_to_flat")
            self.assertEqual(run["folds"][0]["first_fill_index"], 14)
            for label, index in (("precommitted", 12 + gap), ("selection_lag", 14)):
                self.assertAlmostEqual(
                    run["references"][label]["total_return"], 119 / (100 + index) - 1
                )
                self.assertAlmostEqual(
                    held["references"][label]["total_return"], 119 / (100 + index) - 1
                )
                self.assertEqual(held["reference_first_fill_index"][label], index)
            self.assertEqual(held["reference"], held["references"]["selection_lag"])
            self.assertEqual(run["reference"], run["references"]["precommitted"])
        with self.assertRaises(ValueError):
            experiment(prices, 12, 7, choices, reference_timing="bad")
        with self.assertRaises(ValueError):
            walk_forward(prices, 3, 3, choices, eligibility="common_ready")

    def test_training_sensitivity_uses_training_only(self):
        cfg = json.loads(Path("examples/audit.json").read_text())
        prices = read_csv("examples/market.csv")["close"]
        settings = dict(
            train=120, candidates=cfg["candidates"], sample_counts=[39], **cfg["options"]
        )
        a = audit.training_sensitivity(prices, **settings)
        b = audit.training_sensitivity(prices[:121] + [float("nan")] * 10, **settings)
        self.assertEqual(a, b)
        self.assertEqual(a["candidate"], {"name": "momentum", "window": 8})
        self.assertEqual(
            [round(row["pbo"], 4) for row in a["pbo"]],
            [0.5, 0.3333, 0.05, 0.35, 0.3571, 0.1163],
        )
        self.assertAlmostEqual(a["null"][0]["pvalue"], 0.10)


class BudgetTests(unittest.TestCase):
    def test_holm_resolution(self):
        for n, m, b in (
            (5, 10, 199),
            (6, 15, 299),
            (14, 91, 1819),
            (15, 105, 2099),
            (20, 190, 3799),
        ):
            row = multiple.test_budget(n)
            self.assertEqual(row["family_size"], m)
            self.assertEqual(row["min_simulations"], b)
            self.assertEqual(row["resolution_sufficient"], n == 5)
            self.assertEqual(row["feasible"], n <= 14)
        both = multiple.test_budget(5, directions=2, windows=3)
        self.assertEqual(both["family_size"], 60)
        self.assertEqual(both["min_simulations"], 1199)
        self.assertFalse(multiple.test_budget(14, observations=2000)["feasible"])
        self.assertFalse(multiple.test_budget(5, simulations=2000)["requested_feasible"])
        for params in (
            {"windows": 0},
            {"directions": True},
            {"observations": 15},
            {"alpha": 1},
        ):
            with self.assertRaises(ValueError):
                multiple.test_budget(5, **params)
