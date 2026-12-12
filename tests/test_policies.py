import itertools
import math
import unittest

from apthq.allocation import (
    allocation_report,
    compare_allocations,
    cvar_check,
    hrp,
    hrp_sensitivity,
    optimize_portfolio,
)
from apthq.metrics import tail_risk
from apthq.portfolio import rebalance
from apthq.probability import probability_validation
from examples.allocation_lab import synthetic_prices


class PolicyTests(unittest.TestCase):
    def test_hrp_midpoint_order_and_tree_children(self):
        a = [[1, 0.8, 0.1], [0.8, 1, 0.2], [0.1, 0.2, 1]]
        orig = hrp(a)
        self.assertAlmostEqual(orig["weights"][0], 0.375)
        base = hrp(a, split="tree")["weights"]
        self.assertAlmostEqual(base[2], 0.9 / 1.9)
        for perm in itertools.permutations(range(3)):
            moved = [[a[i][j] for j in perm] for i in perm]
            tree = hrp(moved, split="tree")["weights"]
            for i, x in enumerate(base):
                self.assertAlmostEqual(x, tree[perm.index(i)])
        out = hrp_sensitivity(a)
        self.assertEqual(out["permutations"], 6)
        self.assertGreater(out["midpoint"]["max_l1"], 0.3)
        self.assertLess(out["tree"]["max_l1"], 1e-12)
        self.assertEqual(out["equal"]["max_l1"], 0)
        self.assertGreater(out["midpoint"]["max_risk"], out["midpoint"]["min_risk"])
        self.assertGreater(out["midpoint"]["max_turnover"], out["midpoint"]["min_turnover"])

    def test_custom_permutations_and_tied_tree(self):
        tied = [[1, 0.5, 0.5], [0.5, 1, 0.5], [0.5, 0.5, 1]]
        self.assertGreater(hrp_sensitivity(tied)["tree"]["max_l1"], 0)
        out = hrp_sensitivity(tied, current=[1, 0, 0], permutations=[[1, 2, 0]])
        self.assertEqual(out["permutations"], 2)
        self.assertAlmostEqual(out["equal"]["max_turnover"], 4 / 3)
        with self.assertRaises(ValueError):
            hrp_sensitivity(tied, permutations=[[2, 2, 1]])
        with self.assertRaises(ValueError):
            hrp(tied, split="unknown")

    def test_combined_rule_no_view_zero_cost_and_no_trade(self):
        prices = synthetic_prices()[:81]
        current = [0.3, 0.2, 0.3, 0.2]
        views = {"p": [[1, -1, 0, 0]], "q": [0.0003]}
        a = allocation_report(prices, "black_litterman", views=views, current=current)
        b = allocation_report(prices, "bl_cost_aware", views=views, current=current)
        self.assertEqual(a["weights"], b["weights"])
        plain = allocation_report(prices, "bl_cost_aware")
        self.assertEqual(plain["views"]["posterior"], plain["views"]["prior"])
        for weight in plain["weights"]:
            self.assertAlmostEqual(weight, 0.25)
        hold = allocation_report(
            prices, "bl_cost_aware", current=current, views=views, cost_bps=500
        )
        for x, y in zip(current, hold["weights"]):
            self.assertAlmostEqual(x, y)
        self.assertAlmostEqual(hold["estimated_cost"], 0)

    def test_asymmetric_cost_and_nonlinear_impact_grid(self):
        a = [[0.02, 0.001], [0.001, 0.04]]
        current = [0.25, 0.75]
        result = optimize_portfolio(
            a,
            [0.002, 0.001],
            current,
            cap=0.85,
            buy_cost_bps=[4, 20],
            sell_cost_bps=[30, 8],
            impact_bps=[55, 30],
        )

        def manual(x):
            d = x - 0.25
            linear = abs(d) * (0.0012 if d >= 0 else 0.005)
            return (
                0.5 * (0.02 * x * x + 0.04 * (1 - x) ** 2 + 0.002 * x * (1 - x))
                - 0.002 * x
                - 0.001 * (1 - x)
                + linear
                + 0.0085 * abs(d) ** 1.5
            )

        self.assertTrue(result["converged"])
        x = result["weights"][0]
        self.assertAlmostEqual(result["objective"], manual(x), places=12)
        grid = min((manual(i / 20000), i / 20000) for i in range(3000, 17001))
        self.assertLessEqual(result["objective"], grid[0] + 1e-12)
        self.assertLess(abs(x - grid[1]), 0.00005)
        self.assertAlmostEqual(result["impact_cost"], 0.0085 * abs(x - 0.25) ** 1.5)
        for kwargs in ({"buy_cost_bps": [1]}, {"sell_cost_bps": -1}, {"impact_bps": math.nan}):
            with self.assertRaises(ValueError):
                optimize_portfolio(a, **kwargs)

    def test_partial_fill_heuristic_and_no_double_counting(self):
        current = [0.2, 0.8]
        full = optimize_portfolio([[1, 0], [0, 4]], current=current)
        partial = rebalance(current, full["weights"], turnover_limit=full["turnover"] / 2)
        for weight in partial:
            self.assertAlmostEqual(weight, 0.5)
        self.assertAlmostEqual(math.fsum(partial), 1)
        self.assertAlmostEqual(full["estimated_cost"], 0)

    def test_shared_oos_with_combined_method(self):
        prices = synthetic_prices()
        params = dict(
            train=80,
            test=20,
            methods=["hrp", "hrp_tree", "equal", "bl_cost_aware"],
            cost_bps=2,
            risk_aversion=10,
            optimizer_costs={"impact_bps": 2},
            views={"p": [[1, -1, 0, 0]], "q": [0.0003]},
            options={"lag": 1, "fee_bps": 3},
        )
        baseline = compare_allocations(prices, **params)
        alt = compare_allocations(
            prices[:101] + [[2 * x for x in row] for row in prices[101:]], **params
        )
        for name, result in baseline["methods"].items():
            self.assertEqual(result["stats"]["bars"], 100)
            self.assertGreater(result["stats"]["trading_cost"], 0)
            self.assertEqual(
                result["folds"][1]["weights"], alt["methods"][name]["folds"][1]["weights"]
            )
        self.assertGreater(baseline["methods"]["bl_cost_aware"]["folds"][1]["current"][0], 0)

    def test_cvar_exact_tail_mass_ties_and_eta(self):
        changes = [-0.3, -0.2, -0.2, -0.1] + [0.01] * 76
        out = cvar_check(changes)
        self.assertEqual(out["tail_mass"], 4)
        self.assertAlmostEqual(out["minimum"], 0.2)
        self.assertTrue(out["short_tail"])
        for alpha in (0.95, 0.9375, 0.97, 0.999):
            for sample in (changes, [0.1] * 7, [-0.1, -0.1, -0.3, 0.2]):
                with self.subTest(alpha=alpha, n=len(sample)):
                    check = cvar_check(sample, alpha, eta=1)
                    self.assertAlmostEqual(check["minimum"], tail_risk(sample, alpha)["cvar"])
                    self.assertGreaterEqual(check["objective"], check["minimum"] - 1e-12)
        with self.assertRaises(ValueError):
            cvar_check([], 1)


class CapitalTests(unittest.TestCase):
    def test_cash_reserved_until_label_and_pending_included(self):
        dates = [1, 2, 3, 4, 10, 10, 10, 10, 10, 10]

        def simulate(end, labels):
            return probability_validation(
                [0.99] * 10, labels, 2, 2, available_at=dates, as_of=end
            )["test"]["capital"]["raw_kelly"]

        pending = simulate(9, [1] * 10)
        self.assertEqual(pending["reserved"], 1)
        self.assertEqual(pending["free_cash"], 0)
        self.assertEqual(pending["open"], 4)
        self.assertEqual(pending, simulate(9, [1] * 4 + [0] * 6))
        settled = simulate(10, [1] * 10)
        self.assertEqual(settled["reserved"], 0)
        self.assertEqual(settled["free_cash"], 2)
        self.assertEqual(settled["rejected"], 2)

    def test_overlap_scale_reject_fees_and_same_time_release(self):
        for mode in ("scale", "reject"):
            report = probability_validation(
                [1] * 7,
                [1] * 7,
                2,
                2,
                available_at=[1, 2, 3, 4, 6, 8, 9],
                cap=0.6,
                cost_bps=100,
                reservation=mode,
            )
            ledger = report["test"]["capital"]["raw_kelly"]
            self.assertEqual(ledger["settled"], 1)
            # Row 4 settles before row 6 opens. Row 5 encountered insufficient cash.
            self.assertEqual(ledger["scaled"], int(mode == "scale"))
            self.assertEqual(ledger["rejected"], int(mode == "reject"))
            self.assertEqual(ledger["open"], 2 if mode == "scale" else 1)
            self.assertAlmostEqual(ledger["equity"], 1 + 0.6 * 0.99)
            self.assertAlmostEqual(ledger["free_cash"] + ledger["reserved"], ledger["equity"])
            self.assertGreaterEqual(ledger["free_cash"], 0)
        with self.assertRaises(ValueError):
            probability_validation([1] * 7, [1] * 7, 2, 2, reservation="borrow")
