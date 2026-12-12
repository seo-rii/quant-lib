import math
import random
import statistics
import unittest

from apthq.nulls import _null_path, null_search
from apthq.research import compare


class NullSearchTests(unittest.TestCase):
    prices = [100, 102, 105, 104, 108, 109, 107, 112, 111, 114, 116, 115]
    candidates = [
        {"name": "momentum", "window": 1},
        {"name": "reversion", "window": 3, "entry": 1},
    ]

    def test_search_maximum_not_fixed_winner(self):
        # Each candidate run alone sees the identical sequence of paths.
        opts = {"samples": 15, "fee_bps": 2, "slippage_bps": 1, "seed": 42}
        both = null_search(self.prices, self.candidates, **opts)
        separate = [null_search(self.prices, [spec], **opts) for spec in self.candidates]
        first, second = [trial["null_maxima"] for trial in separate]
        self.assertTrue(any(a > b for a, b in zip(first, second)))
        self.assertTrue(any(a < b for a, b in zip(first, second)))
        self.assertEqual(both["null_maxima"], [max(a, b) for a, b in zip(first, second)])
        winner = compare(self.prices, self.candidates, fee_bps=2, slippage_bps=1)[0]
        self.assertEqual(both["candidate"], winner["candidate"])
        self.assertEqual(both["observed_max"], winner["score"])

    def test_whole_replay_options_and_pvalue(self):
        opts = {"lag": 0, "borrow_bps": 2, "band": 0.1, "liquidate": False, "long_only": True}
        result = null_search(self.prices, self.candidates, "total_return", 19, 101, **opts)
        rng = random.Random(101)
        expected = []
        for _ in range(19):
            path = [self.prices[0]]
            for start, end in zip(self.prices, self.prices[1:]):
                direction = 1 if rng.random() < 0.5 else -1
                path.append(path[-1] * (1 + direction * abs(end / start - 1)))
            expected.append(compare(path, self.candidates, "total_return", **opts)[0]["score"])
        self.assertEqual(result["null_maxima"], expected)
        self.assertAlmostEqual(result["null_mean"], statistics.mean(expected))
        self.assertEqual(result["null_median"], sorted(expected)[9])
        self.assertEqual(result["null_p95"], max(expected))
        count = sum(x >= result["observed_max"] - 1e-14 for x in expected)
        self.assertEqual(result["pvalue"], (count + 1) / 20)

    def test_constant_market_all_tie(self):
        result = null_search([100] * 10, self.candidates, samples=4)
        self.assertEqual(result["exceedances"], 4)
        self.assertEqual(result["pvalue"], 1)
        self.assertEqual(result["candidate"], self.candidates[0])

    def test_resolution_and_rng(self):
        before = random.getstate()
        p = [100 + i for i in range(30)]
        score = null_search(p, self.candidates, samples=9)
        self.assertEqual(score["exceedances"], 0)
        self.assertEqual(score["pvalue"], 0.1)
        self.assertEqual(score, null_search(p, self.candidates, samples=9))
        self.assertNotEqual(
            score["null_maxima"],
            null_search(p, self.candidates, samples=9, seed=1)["null_maxima"],
        )
        self.assertEqual(before, random.getstate())

    def test_return_magnitudes_and_signs(self):
        size = [0.01, 0.2, 0.03, 0, 0.85, 0.99]
        path = _null_path(100, size, random.Random(42))
        self.assertEqual(len(path), len(size) + 1)
        self.assertEqual(path[0], 100)
        for a, b, m in zip(path, path[1:], size):
            self.assertGreater(b, 0)
            self.assertAlmostEqual(abs(b / a - 1), m)

    def test_no_discard_of_underflow_paths(self):
        # Seed 2 starts with two negative signs, each reducing magnitude by 99%.
        with self.assertRaises(ValueError):
            _null_path(1e-321, [0.99, 0.99], random.Random(2))

    def test_invalid_inputs_and_limits(self):
        for p in ([1, 2], [1, 3], [100, 0], [1], [1, math.nan]):
            with self.assertRaises(ValueError):
                null_search(p, self.candidates)
        for options in (
            {"samples": 1000},
            {"samples": 0},
            {"samples": True},
            {"seed": False},
            {"objective": "sharpe"},
            {"lag": -1},
        ):
            with self.assertRaises(ValueError):
                null_search(self.prices, self.candidates, **options)
        for candidates in ([], self.candidates * 33):
            with self.assertRaises(ValueError):
                null_search(self.prices, candidates)
        with self.assertRaises(ValueError):
            null_search([10] * 501, self.candidates, samples=999)
