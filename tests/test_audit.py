import unittest

from apthq.audit import audit
from apthq.tools import read_csv

CHOICES = [{"name": "momentum", "window": 3}, {"name": "breakout", "window": 5}]


class AuditTests(unittest.TestCase):
    def test_holdout_isolation(self):
        prices = read_csv("examples/market.csv")["close"]
        opts = dict(train=80, gap=3, samples=2, seed=73, fee_bps=2, candidates=CHOICES)
        a = audit(prices, **opts)
        b = audit(prices[:81] + [prices[80]] * 100, **opts)
        self.assertNotEqual(a.pop("holdout"), b.pop("holdout"))
        self.assertEqual(a, b)
        self.assertEqual(a["candidate"], a["null"]["candidate"])
        self.assertEqual(a["trials"][a["winner"]]["score"], a["null"]["observed_max"])

    def test_same_lag(self):
        trial = audit([100 + i for i in range(20)], 12, CHOICES, lag=2, samples=1)
        report = trial["holdout"]
        self.assertEqual(report["stress"]["base"], report["reference"])
        self.assertAlmostEqual(report["reference"]["total_return"], 119 / 114 - 1)
        self.assertAlmostEqual(report["stress"]["late"]["total_return"], 119 / 115 - 1)

    def test_reject_invalid(self):
        for kwargs in (
            {"lag": -1},
            {"gap": 7},
            {"blocks": 8},
            {"liquidate": False},
            {"candidates": []},
            {"objective": "sharpe"},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                audit([1] * 20, 12, samples=1, **kwargs)
