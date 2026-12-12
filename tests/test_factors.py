import math
import unittest
from itertools import permutations

from apthq.factors import factor_report, ranks


class FactorTests(unittest.TestCase):
    def test_ties_in_both_rank_vectors(self):
        self.assertEqual(ranks([3, -1, 2, 2, -1]), [5, 1.5, 3.5, 3.5, 1.5])
        scores = [[1, 1, 2, 3], [None] * 4]
        prices = [[10] * 4, [10, 11, 11, 12]]
        row = factor_report(prices, scores, [1], lag=0)["horizons"]["1"]
        # Centered midranks [-1,-1,.5,1.5] and [-1.5,0,0,1.5].
        self.assertAlmostEqual(row["rank_ic"], 3.75 / 4.5)
        self.assertIsNone(row["icir"])
        self.assertIsNone(row["ic_sd"])
        self.assertEqual(row["hit_rate"], 1.0)

    def test_balanced_quantiles_are_invariant_to_asset_order(self):
        scores = [1, 2, 2, 3]
        prices = [100, 110, 130, 140]
        for perm in permutations(range(4)):
            p = [[100] * 4, [prices[i] for i in perm]]
            s = [[scores[i] for i in perm], [None] * 4]
            row = factor_report(p, s, [1], quantiles=2, lag=0)["horizons"]["1"]
            self.assertAlmostEqual(row["spread"], 0.2)
            for a, b in zip(row["quantile_returns"], [0.1, 0.3]):
                self.assertAlmostEqual(a, b)

    def test_fractional_buckets_without_ties(self):
        prices = [[10] * 3, [10, 13, 19]]
        scores = [[1, 2, 3]] * 2
        out = factor_report(prices, scores, [1], 2, lag=0)["horizons"]["1"]
        self.assertAlmostEqual(out["quantile_returns"][0], 0.1)
        self.assertAlmostEqual(out["quantile_returns"][1], 0.7)
        self.assertAlmostEqual(out["spread"], 0.6)

    def test_first_executable_observation(self):
        prices = [[10, 10], [20, 10], [20, 20]]
        scores = [[1, 2], [None, None], [None, None]]
        now = factor_report(prices, scores, [1], 2, lag=0)
        later = factor_report(prices, scores, [1], 2)
        self.assertEqual(now["horizons"]["1"]["rank_ic"], -1)
        self.assertEqual(later["horizons"]["1"]["rank_ic"], 1)
        self.assertEqual(later["horizons"]["1"]["available_rows"], 1)
        self.assertEqual(later["missing_scores"], 4)

    def test_icir_and_stationary_ranking(self):
        prices = [[10, 10], [10, 20], [10, 40], [20, 40]]
        scores = [[1, 2]] * 4
        result = factor_report(prices, scores, [1, 2, 10], 2, lag=0)
        row = result["horizons"]["1"]
        self.assertEqual(row["ic_n"], 3)
        self.assertAlmostEqual(row["rank_ic"], 1 / 3)
        self.assertAlmostEqual(row["ic_sd"], math.sqrt(4 / 3))
        self.assertAlmostEqual(row["icir"], 1 / math.sqrt(12))
        self.assertAlmostEqual(row["hit_rate"], 2 / 3)
        self.assertEqual(row["signal_autocorrelation"], 1)
        self.assertIsNone(result["signal_half_life"])
        self.assertIsNone(result["horizons"]["10"]["spread"])

    def test_half_life_is_independent_of_future_returns(self):
        scores = [[1, 2, 3], [1, 3, 2], [1, 2, 3]]
        stable = factor_report([[10] * 3] * 3, scores, [1], lag=0)
        varying = factor_report([[10] * 3, [10, 11, 12], [10, 13, 14]], scores, [1])
        self.assertEqual(stable["signal_lag1"], 0.5)
        self.assertEqual(stable["signal_half_life"], 1)
        self.assertEqual(varying["signal_half_life"], 1)
        self.assertIsNone(stable["horizons"]["1"]["rank_ic"])
        self.assertEqual(stable["horizons"]["1"]["spread"], 0)
        rebound = factor_report([[10] * 3] * 3, scores, [1, 2])
        self.assertIsNone(rebound["signal_half_life"])

    def test_missing_data_and_constant_signals(self):
        prices = [[10] * 4, [10, 11, 12, 13], [11, 12, 13, 14]]
        scores = [[1, None, 3, None], [2, 2, 2, 2], [None] * 4]
        row = factor_report(prices, scores, [1], lag=0)["horizons"]["1"]
        self.assertEqual(row["ic_n"], 1)
        self.assertEqual(row["spread_n"], 0)
        self.assertIsNone(row["quantile_returns"])
        self.assertIsNone(row["signal_autocorrelation"])

    def test_validation(self):
        panel = [[1, 2], [3, 4]]
        for p, s in [
            (panel, [[1], [2]]),
            ([[1, 0], [1, 1]], panel),
            (panel, [[1, 2], [True, None]]),
            (panel, [[1, 2], [3, float("nan")]]),
            ([], []),
            ([[1], [2]], [[1], [2]]),
        ]:
            with self.assertRaises(ValueError):
                factor_report(p, s)
        for kwargs in (
            {"horizons": [1, 1]},
            {"lag": -1},
            {"horizons": []},
            {"quantiles": 1},
            {"horizons": [0]},
            {"horizons": [True]},
        ):
            with self.assertRaises(ValueError):
                factor_report(panel, panel, **kwargs)
