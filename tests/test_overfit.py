import math
import random
import unittest
from itertools import combinations
from statistics import median

from apthq.overfit import pbo


class PboTests(unittest.TestCase):
    def test_regime_flip_and_no_trade(self):
        report = pbo([[0.1, -0.1, 0], [-0.1, 0.1, 0]], blocks=2)
        self.assertEqual(report["pbo"], 1)
        self.assertEqual(report["constant_columns"], [2])
        self.assertEqual(report["selection_counts"], [1, 1, 0])
        self.assertAlmostEqual(report["mean_oos_percentile"], 0.25)
        self.assertAlmostEqual(report["median_logit"], math.log(1 / 3))
        self.assertAlmostEqual(report["mean_oos_score"], -0.2)
        self.assertEqual(report["loss_probability"], 1)

    def test_zero_is_eligible_and_bankruptcy_allowed(self):
        report = pbo([[-1, 0], [-0.2, 0]], 2)
        self.assertEqual(report["selection_counts"], [0, 2])
        self.assertEqual(report["loss_probability"], 0)
        self.assertEqual(report["pbo"], 0)
        self.assertEqual(report["constant_columns"], [1])

    def test_all_tied(self):
        report = pbo([[0] * 3] * 8)
        self.assertEqual(report["splits"], 70)
        self.assertEqual(report["pbo"], 0.5)
        self.assertEqual(report["mean_oos_percentile"], 0.5)
        self.assertEqual(report["selection_counts"], [70 / 3] * 3)
        self.assertEqual(report["median_logit"], 0)
        self.assertEqual(report["constant_columns"], [0, 1, 2])

    def test_partial_ties_permutation_and_weighted_median(self):
        changes = [[0.1, 0.1, 0], [0.2, -0.1, 0]]
        report = pbo(changes, 2)
        self.assertEqual(report["selection_counts"], [1.5, 0.5, 0])
        self.assertEqual(report["pbo"], 0.25)
        self.assertAlmostEqual(report["mean_oos_percentile"], 0.5625)
        self.assertAlmostEqual(report["median_logit"], math.log(5 / 3))
        flipped = pbo([row[::-1] for row in changes], 2)
        for key in ("pbo", "median_logit", "mean_oos_percentile", "mean_oos_score"):
            self.assertEqual(report[key], flipped[key])

    def test_rank_and_loss_are_different(self):
        report = pbo([[-0.1, -0.3]] * 4, 4)
        self.assertEqual(report["pbo"], 0)
        self.assertEqual(report["loss_probability"], 1)

    def test_block_merging_matches_full_replay(self):
        rng = random.Random(11)
        changes = [[rng.uniform(-0.2, 0.2) for _ in range(4)] for _ in range(24)]
        for objective in ("utility", "total_return"):

            def replay(selected, objective=objective):
                scores = []
                for column in zip(*changes):
                    wealth = peak = 1.0
                    depth = 0.0
                    for t, ret in enumerate(column):
                        if t // 4 in selected:
                            wealth *= 1 + ret
                            peak = max(peak, wealth)
                            depth = max(depth, 1 - wealth / peak)
                    scores.append(wealth - 1 - (depth if objective == "utility" else 0))
                return scores

            counts = [0] * 4
            percentiles, scores = [], []
            for train in combinations(range(6), 3):
                fit = replay(train)
                test = replay(set(range(6)) - set(train))
                winner = fit.index(max(fit))
                counts[winner] += 1
                scores.append(test[winner])
                percentiles.append((sorted(test).index(test[winner]) + 1) / 5)
            report = pbo(changes, 6, objective)
            self.assertEqual(report["selection_counts"], counts)
            self.assertAlmostEqual(report["mean_oos_score"], sum(scores) / 20)
            self.assertAlmostEqual(report["mean_oos_percentile"], sum(percentiles) / 20)
            self.assertAlmostEqual(report["pbo"], sum(p < 0.5 for p in percentiles) / 20)
            self.assertAlmostEqual(
                report["median_logit"], median(math.log(p / (1 - p)) for p in percentiles)
            )

    def test_default_workload(self):
        report = pbo([[0, 0.001, -0.001, 0.002, 0.003, -0.003]] * 1000)
        self.assertEqual(report["selection_counts"], [0, 0, 0, 0, 70, 0])

    def test_bad_inputs(self):
        for data in (
            None,
            [],
            [0, 0],
            [[0, 1]],
            [[0]] * 2,
            [[0] * 33] * 2,
            [[0, 1], [1]],
            [[0, 1]] * 100002,
            *([[0, x]] * 2 for x in (False, "1", None, -1.1, math.inf, math.nan)),
        ):
            with self.assertRaises(ValueError):
                pbo(data, 2)
        for blocks in (0, 1, 3, 14, 2.0, False):
            with self.assertRaises(ValueError):
                pbo([[0, 0]] * 14, blocks)
        with self.assertRaises(ValueError):
            pbo([[0, 0]] * 2, 2, "sharpe")
        for blocks in (2, 4):
            with self.assertRaises(ValueError):
                pbo([[1e308, 0]] * 4, blocks)
