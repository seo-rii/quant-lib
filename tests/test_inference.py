import math
import unittest

from apthq.alpha import factor_experiment
from apthq.factors import factor_report
from apthq.inference import hac_mean, neutralize
from examples.factor_trade import factor_trade


class InferenceTests(unittest.TestCase):
    def test_mean(self):
        self.assertAlmostEqual(hac_mean([1, 2, 3, 4])["se"], math.sqrt(5) / 4)
        self.assertAlmostEqual(hac_mean([1, 2, 3, 4], 1)["se"], math.sqrt(6.25) / 4)
        self.assertEqual(
            hac_mean([1, 2, 3, 4], 1, benchmark=[0, 1, 2, 3])["status"], "constant"
        )
        self.assertIsNone(hac_mean([1])["interval"])
        self.assertEqual(hac_mean([1, 2], 2)["status"], "insufficient")
        sticky = ([1] * 12 + [-1] * 12) * 10
        self.assertGreater(hac_mean(sticky, 3)["se"], hac_mean(sticky, 0)["se"])

    def test_missing(self):
        out = hac_mean([1, None, 3], 1)
        self.assertEqual(out["excluded"], 1)
        self.assertAlmostEqual(out["se"], math.sqrt(2) / 2)
        self.assertEqual(hac_mean([1, None, 3], benchmark=[None, 1, 1])["nobs"], 1)

    def test_date_series(self):
        p = [[1, 1], [2, 1], [2, 2], [2, 3]]
        s = [[1, 2], [None, None], [1, 2], [2, 1]]
        d = factor_report(p, s, [1], 2, 0, dates=list("abcd"), details=True, hac_lags=1)[
            "horizons"
        ]["1"]
        self.assertEqual([i["ic"] for i in d["observations"]], [-1, None, 1])
        self.assertEqual(d["observations"][0]["date"], "a")
        self.assertEqual(d["observations"][1]["bucket_mass"], 0)
        self.assertEqual(d["hac"]["excluded"], 1)

    def test_neutral(self):
        r = neutralize(
            [1, 3, 5, 4, 12, None],
            ["a", "a", "b", "b", "b", "a"],
            [[1], [2], [1], [2], [3], [7]],
        )
        self.assertIsNone(r[-1])
        self.assertAlmostEqual(sum(r[:2]), 0)
        self.assertAlmostEqual(sum(r[2:5]), 0)
        self.assertAlmostEqual(sum(x * y for x, y in zip(r, [1, 2, 1, 2, 3])), 0)
        with self.assertRaises(ValueError):
            neutralize([1, 2, 3], styles=[[1], [1], [1]])

    def test_exposure(self):
        r = factor_experiment(
            [[1, 1]] * 7,
            [[1, 2]] * 7,
            2,
            0.25,
            betas=[[1, 2]] * 7,
            options={"lag": 0, "fee_bps": 5},
        )
        self.assertEqual(r["mean_rank_change"], 0)
        self.assertAlmostEqual(r["mean_gross"], 0.5)
        self.assertAlmostEqual(r["mean_beta"], 0.25)
        self.assertGreater(r["stats"]["turnover"], 0)
        self.assertLess(r["stats"]["total_return"], 0)
        self.assertAlmostEqual(factor_trade()["net_pnl"], 8.697)
