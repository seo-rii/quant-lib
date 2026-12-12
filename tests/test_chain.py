import math
import unittest
from copy import deepcopy

from apthq.options import option_chain_checks
from apthq.pricing import black_scholes


class ChainChecks(unittest.TestCase):
    def test_irregular_strikes_check_slopes_not_price_second_differences(self):
        rows = [
            dict(strike=k, call=c, put=c - 100 + k) for k, c in [(90, 18), (95, 13), (105, 7)]
        ]
        original = deepcopy(rows)
        d = option_chain_checks(100, 1, 0, rows)
        self.assertTrue(d["valid"])
        self.assertEqual(d["slopes"], [-1, -0.6])
        self.assertEqual(d["violations"], [])
        self.assertEqual(d["parity_residuals"], [0, 0, 0])
        self.assertEqual(rows, original)
        self.assertLess(rows[0]["call"] - 2 * rows[1]["call"] + rows[2]["call"], 0)

    def test_dividends_discount_and_multiplier(self):
        args = 100, 2, 0.04
        rows = [
            dict(
                strike=k,
                **{
                    kind: black_scholes(100, k, 2, 0.04, 0.25, kind, 0.01)["price"]
                    for kind in ["call", "put"]
                },
            )
            for k in [75, 90, 105, 120]
        ]
        self.assertTrue(option_chain_checks(*args, rows, 0.01)["valid"])
        rows[2]["put"] += 0.25
        d = option_chain_checks(*args, rows, 0.01, multiplier=100)
        self.assertFalse(d["valid"])
        self.assertEqual([v["type"] for v in d["violations"]], ["parity"])
        self.assertAlmostEqual(d["parity_residuals"][2], -25)
        self.assertAlmostEqual(d["discount"], math.exp(-0.08))
        self.assertTrue(
            option_chain_checks(*args, rows, 0.01, tolerance=0.26, multiplier=100)["valid"]
        )

    def test_local_conditions_report_original_rows(self):
        for calls, failure in [
            ([15, 13, 7], "convexity"),
            ([15, 16, 13], "increasing_call"),
            ([20, 13, 7], "vertical_bound"),
            ([8, 7, 6], "call_bounds"),
        ]:
            rows = [dict(strike=k, call=c) for k, c in zip([90, 95, 105], calls)]
            d = option_chain_checks(100, 1, 0, rows)
            self.assertIn(failure, {v["type"] for v in d["violations"]})
            self.assertEqual(d["parity_residuals"], [None] * 3)
        bad = [dict(strike=100, call=0, put=-1)]
        self.assertIn(
            "put_bounds", {v["type"] for v in option_chain_checks(100, 1, 0, bad)["violations"]}
        )

    def test_unsorted_duplicates_and_malformed_rejected(self):
        row = dict(strike=100, call=3)
        for quotes in [
            [],
            [row, row],
            [row, dict(row, strike=99)],
            [dict(row, call=None)],
            [dict(row, strike=0)],
            [dict(row, put=float("inf"))],
            [dict(row, expiry=1)],
        ]:
            with self.assertRaises(ValueError):
                option_chain_checks(100, 1, 0, quotes)
        for opts in [dict(multiplier=0), dict(tolerance=-1)]:
            with self.assertRaises(ValueError):
                option_chain_checks(100, 1, 0, [row], **opts)
