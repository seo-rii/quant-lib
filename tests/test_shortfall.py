import math
import unittest

from apthq.shortfall import cumulative_impact, implementation_shortfall


class ShortfallTests(unittest.TestCase):
    def test_opposite_orders_same_adverse_cost_and_reconciliation(self):
        for s in (-1, 1):
            d = implementation_shortfall(
                10 * s, 100, 100 + s, [dict(quantity=6, price=100 + 2 * s, fee=1)], 100 + 4 * s
            )
            self.assertEqual(
                [d[k] for k in ["delay", "execution", "missed", "fees"]], [6, 6, 16, 1]
            )
            self.assertEqual(d["total"], 29)
            self.assertEqual(d["bps"], 290)
            self.assertEqual(d["total"], d["paper_pnl"] - d["actual_pnl"])
            self.assertEqual(d["remaining"], 4 * s)
            self.assertEqual(d["filled"], 6 * s)

    def test_no_fill_and_perfect_execution(self):
        d = implementation_shortfall(10, 100, 101, [], 104)
        self.assertEqual(d["total"], 40)
        self.assertEqual(d["missed"], 40)
        self.assertIsNone(d["vwap"])
        same = implementation_shortfall(10, 100, 101, [dict(quantity=10, price=100)], 104)
        self.assertEqual(same["total"], 0)
        self.assertEqual(same["delay"], 10)
        self.assertEqual(same["execution"], -10)

    def test_partial_rebate_multiplier_and_negative_missed(self):
        fills = [dict(quantity=2, price=105, fee=-1), dict(quantity=3, price=100)]
        d = implementation_shortfall(8, 100, 101, fills, 98, multiplier=10)
        self.assertEqual(d["vwap"], 102)
        self.assertEqual(d["delay"], 50)
        self.assertEqual(d["execution"], 50)
        self.assertEqual(d["missed"], -60)
        self.assertEqual(d["fees"], -1)
        self.assertEqual(d["total"], 39)
        self.assertEqual(d["decision_notional"], 8000)
        self.assertEqual(d["bps"], 48.75)
        self.assertEqual(d["total"], d["paper_pnl"] - d["actual_pnl"])

    def test_invalid_orders(self):
        for row in [
            dict(quantity=2, price=1),
            dict(quantity=1, price=0),
            dict(quantity=True, price=1),
            dict(quantity=-1, price=1),
            dict(quantity=1, price=1, fee=math.inf),
            {},
        ]:
            with self.assertRaises(ValueError):
                implementation_shortfall(1, 1, 1, [row], 1)
        with self.assertRaises(ValueError):
            implementation_shortfall(0, 1, 1, [], 1)


class ImpactTests(unittest.TestCase):
    def test_same_side_bucket_split_invariance(self):
        for sign in (1, -1):
            for parts, independent in [(1, 20), (4, 10), (100, 2)]:
                d = cumulative_impact([sign * 10000 / parts] * parts, 10000, 20)
                self.assertAlmostEqual(d["independent_cost"], independent)
                self.assertAlmostEqual(d["cumulative_cost"], 20)
                self.assertAlmostEqual(math.fsum(d["increments"]), 20)
                self.assertEqual(len(d["increments"]), parts)
                self.assertEqual(d["increments"], sorted(d["increments"]))

    def test_zeros_and_small_increments(self):
        d = cumulative_impact([1e16, 0, 0.1], 1e16, 20)
        self.assertEqual(d["increments"][1], 0)
        self.assertAlmostEqual(d["increments"][2], 0.0003, places=12)
        self.assertEqual(cumulative_impact([1, 2], 100, 0)["cumulative_cost"], 0)

    def test_reject_crossing_or_bad_inputs(self):
        for args in [
            ([], 1, 1),
            ([1, -2], 1, 1),
            ([1], 0, 1),
            ([1], 1, -1),
            ([True], 1, 1),
            ([1] * 4097, 1, 1),
        ]:
            with self.assertRaises(ValueError):
                cumulative_impact(*args)
