import math
import unittest

from apthq.alpha import factor_weights, formula

P = [[10, 20, 20], [11, 19, 21], [13, 17, 19], [12, 20, 22], [13, 22, 23]]


class AlphaTests(unittest.TestCase):
    def test_causal(self):
        for expr in (
            "-rank(ret(close,1)) + 3*zscore(ts_mean(close,2))",
            "abs(delta(log(close),2)) / (ts_std(close,2)+1)",
            "lag(close,1) - volume",
        ):
            self.assertEqual(formula(P, expr, P)[:4], formula(P[:4], expr, P[:4]))

    def test_math(self):
        self.assertEqual(formula(P, "rank(close)")[0], [0.5 / 3, 2 / 3, 2 / 3])
        self.assertEqual(formula(P, "delta(close,1)")[1], [1, -1, 1])
        self.assertEqual(formula(P, "ts_std(close,2)")[1], [0.5, 0.5, 0.5])
        self.assertEqual(formula(P, "zscore(0.1)")[0], [0] * 3)
        self.assertAlmostEqual(formula(P, "log(close)")[0][0], math.log(10))
        self.assertEqual(formula(P, "lag(close,12)"), [[None] * 3] * len(P))

    def test_missing(self):
        self.assertEqual(
            formula([[1], [2], [3], [4], [5]], "ts_mean(1/(close-3),2)"),
            [[None], [-0.75], [None], [None], [0.75]],
        )
        self.assertEqual(formula(P, "log(-1)")[0], [None] * 3)
        self.assertEqual(factor_weights([[1, None, 2], [3, 3, 3]]), [[-0.5, 0, 0.5], [0, 0, 0]])
        self.assertEqual(factor_weights([[1, None, 2]], 0.6, True), [[0, 0, 0.6]])

    def test_blocked(self):
        for expr in (
            "close[1]",
            "close.real",
            "a",
            "True",
            "volume",
            "ret(close,-1)",
            "ts_std(close,0)",
            "rank(x=close)",
            "open('x')",
            "2**3",
            "(close",
            "9e999",
            "abs(" * 19 + "close" + ")" * 19,
        ):
            with self.subTest(expr=expr), self.assertRaises(ValueError):
                formula(P, expr)
        with self.assertRaises(ValueError):
            formula(P, "volume", [[0, 1]])
