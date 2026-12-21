"""Independent identities and common-date tests for the allocation extensions."""

import json
import math
import random
import unittest
from statistics import stdev

from apthq.allocation import (
    allocation_report,
    black_litterman,
    compare_allocations,
    estimate_covariance,
    fit_pca,
    hrp,
    optimize_portfolio,
    project_pca,
)
from apthq.backtest import replay
from apthq.portfolio import allocate, asset_returns, covariance, min_variance
from apthq.tools import call


def panel():
    rng = random.Random(93)
    prices = [[100] * 4]
    for _ in range(53):
        prices.append([x * (1 + rng.uniform(-0.03, 0.03)) for x in prices[-1]])
    return prices


class AllocationTests(unittest.TestCase):
    def vector(self, actual, expected, places=9):
        self.assertEqual(len(actual), len(expected))
        for x, y in zip(actual, expected):
            self.assertAlmostEqual(x, y, places=places)

    def test_fixed_equivalence_and_singular_diagnostics(self):
        data = [[x, 2 * x] for x in range(6)]
        singular = estimate_covariance(data, shrinkage=0)
        self.assertEqual(singular["rank"], 1)
        self.assertIsNone(singular["condition_number"])
        self.assertTrue(singular["psd"])
        fixed = estimate_covariance(data)
        self.assertEqual(fixed["covariance"], covariance(data))
        self.assertEqual(fixed["rank"], 2)
        self.assertEqual(fixed["target"], "sample_diagonal")
        json.dumps(singular, allow_nan=False)

    def test_condition_uses_eigenvalue_ratio_not_determinant(self):
        for scale in (1, 1e-50, 1e50):
            data = [[scale, 0], [-scale, 0], [0, scale * 2], [0, -scale * 2]]
            fit = estimate_covariance(data)
            self.assertAlmostEqual(fit["condition_number"], 4)
            self.assertEqual(fit["condition_norm"], "2")
            self.assertEqual(fit["nobs"], 4)
            self.assertEqual(fit["nassets"], 2)
        for method in ("fixed", "oas", "ew"):
            self.assertEqual(estimate_covariance([[0.1, 0.2]] * 3, method)["rank"], 0)

    def test_oas_two_assets_closed_form(self):
        # Rank-one sample and p=2 give rho=2/(T-1). Trace is preserved.
        data = [[x, 2 * x] for x in range(-4, 5)]
        out = estimate_covariance(data, "oas")
        self.assertAlmostEqual(out["shrinkage"], 0.25)
        self.assertEqual(out["target"], "scaled_identity")
        self.assertEqual(out["rank"], 2)
        self.vector(out["covariance"][0], [0.75 * 7.5 + 0.25 * 18.75, 0.75 * 15])
        self.vector(out["covariance"][1], [0.75 * 15, 0.75 * 30 + 0.25 * 18.75])
        tiny = estimate_covariance([[x * 1e-50 for x in row] for row in data], "oas")
        self.assertAlmostEqual(tiny["shrinkage"], 0.25)
        self.assertEqual(estimate_covariance([[1], [3]], "oas")["covariance"], [[2.0]])

    def test_ew_unbiased_and_newest_weighted(self):
        data = [[1, 2], [2, 3], [6, 1]]
        estimate = estimate_covariance(data, "ew", decay=0.5)
        self.assertAlmostEqual(estimate["effective_nobs"], 49 / 21)
        mean = 29 / 7
        var = ((1 - mean) ** 2 + 2 * (2 - mean) ** 2 + 4 * (6 - mean) ** 2) / 7
        self.assertAlmostEqual(estimate["covariance"][0][0], var / (1 - 21 / 49))
        for x, y in zip(
            estimate_covariance(data, "ew", decay=1)["covariance"], covariance(data, 0)
        ):
            self.vector(x, y)

    def test_baseline_reports_match_existing_allocations(self):
        prices = panel()
        for method in ("equal", "inverse_volatility", "min_variance", "risk_parity"):
            result = allocation_report(prices, method)
            self.vector(result["weights"], allocate(prices, method))
            self.assertTrue(result["converged"])
            self.assertLess(result["constraint_violation"], 1e-12)
            self.assertAlmostEqual(sum(result["risk_contributions"]), 1)
            self.assertEqual(result["nobs"], len(prices) - 1)
        self.assertGreater(allocation_report(prices)["iterations"], 0)

    def test_l1_optimum_kink_and_cap(self):
        a = [[1, 0], [0, 4]]
        # Left of the frictionless optimum the derivative is 5*x-4+2*cost.
        out = optimize_portfolio(a, current=[0.4, 0.6], cost_bps=100)
        self.vector(out["weights"], [0.796, 0.204])
        self.assertAlmostEqual(out["estimated_cost"], 0.00792)
        no_trade = optimize_portfolio(a, current=[0.799, 0.201], cost_bps=100)
        self.vector(no_trade["weights"], [0.799, 0.201])
        capped = optimize_portfolio(a, current=[1.0, 0.0], cost_bps=100, cap=0.6)
        self.vector(capped["weights"], [0.6, 0.4])
        self.assertLess(capped["constraint_violation"], 1e-12)
        self.vector(optimize_portfolio(a, cost_bps=100)["weights"], min_variance(a))

    def test_singular_linear_and_scaled_problems(self):
        out = optimize_portfolio([[0, 0], [0, 0]], expected=[0, 0.01], cap=0.7)
        self.vector(out["weights"], [0.3, 0.7])
        self.assertTrue(out["converged"])
        singular = optimize_portfolio([[1, -2], [-2, 4]])
        self.vector(singular["weights"], [2 / 3, 1 / 3])
        for scale in (1e-20, 1, 1e20):
            result = optimize_portfolio(
                [[scale, 0], [0, 4 * scale]],
                expected=[0.2 * scale, 0],
                current=[0.4, 0.6],
                cost_bps=100 * scale,
            )
            self.vector(result["weights"], [0.836, 0.164])

    def test_nonconvergence_visible_with_feasible_iterate(self):
        out = optimize_portfolio([[1, 0, 0], [0, 2, 0], [0, 0, 3]], max_iter=1)
        self.assertFalse(out["converged"])
        self.assertEqual(out["iterations"], 1)
        self.assertGreater(out["residual"], 0)
        self.assertLess(out["constraint_violation"], 1e-12)

    def test_hrp_cluster_order_ties_and_scale(self):
        tied = [[float(i == j) for i in range(4)] for j in range(4)]
        report = hrp(tied)
        self.assertEqual(report["order"], [0, 1, 2, 3])
        self.vector(report["weights"], [0.25] * 4)
        self.assertEqual(hrp([[1, 1], [1, 1]])["order"], [0, 1])
        clustered = [[1, 0, 0.9, 0], [0, 4, 0, 3], [0.9, 0, 1, 0], [0, 3, 0, 4]]
        report = hrp(clustered)
        self.assertEqual(report["order"], [0, 2, 1, 3])
        # Within-pair equal weights give cluster variances .95 and 3.5.
        self.assertAlmostEqual(report["weights"][0], 0.5 * 3.5 / (3.5 + 0.95))
        tiny = hrp([[x * 1e-17 for x in row] for row in clustered])
        self.vector(report["weights"], tiny["weights"])

    def test_pca_fit_projection_deterministic_ties(self):
        train = [[1, 2], [2, 4], [3, 6]]
        model = fit_pca(train)
        self.assertEqual(model["mean"], [2.0, 4.0])
        self.vector(model["components"][0], [1 / math.sqrt(5), 2 / math.sqrt(5)])
        self.vector(model["explained_variance_ratio"], [1])
        self.vector(project_pca(model, [[4, 8]])[0], [2 * math.sqrt(5)])
        tied = fit_pca([[1, 0], [-1, 0], [0, 1], [0, -1]], 2)
        self.assertEqual(tied["components"], [[1, 0], [0, 1]])
        all_factors = fit_pca(asset_returns(panel()), 4)
        for actual, expected in zip(
            all_factors["factor_covariance"], covariance(asset_returns(panel()), 0)
        ):
            self.vector(actual, expected, places=12)

    def test_black_litterman_no_weak_and_exact_views(self):
        prior = [0.2, 0.3]
        cov = [[1, 0], [0, 2]]
        out = black_litterman(cov, prior)
        self.assertEqual(out["posterior"], prior)
        self.assertEqual(out["predictive_covariance"], [[1.05, 0], [0, 2.1]])
        self.assertEqual(black_litterman(cov, prior, [], [], [])["posterior"], prior)
        weak = black_litterman(cov, prior, [[1, 0]], [0.8], [[1e20]])
        self.vector(weak["posterior"], prior)
        exact = black_litterman(cov, prior, [[1, 0]], [0.8], [[0]])
        self.vector(exact["posterior"], [0.8, 0.3])
        self.assertAlmostEqual(exact["mean_covariance"][0][0], 0)
        relative = black_litterman(cov, prior, [[1, -1]], [0.5])
        self.vector(relative["posterior"], [0.3, 0.1])
        self.vector(allocation_report(panel(), "black_litterman")["weights"], [0.25] * 4)

    def test_correlated_views_and_singular_asset_covariance(self):
        for scale in (1, 1e-22, 1e22):
            eye = [[1, 0], [0, 1]]
            out = black_litterman(
                [[scale, 0], [0, scale]],
                [0, 0],
                eye,
                [1, 0],
                [[scale, scale / 2], [scale / 2, scale]],
                tau=1,
            )
            self.vector(out["posterior"], [8 / 15, -2 / 15])
            self.vector([x / scale for x in out["mean_covariance"][0]], [7 / 15, 2 / 15])
        singular = black_litterman([[1, 1], [1, 1]], [0, 0], [[1, 0]], [1], [[1]], tau=1)
        self.vector(singular["posterior"], [0.5, 0.5])

    def test_shared_fold_costs_and_risk_error(self):
        prices = panel()
        options = {"fee_bps": 2, "slippage_bps": 1, "impact_bps_at_adv": 3, "adv": [1, 2, 3, 4]}
        out = compare_allocations(prices, 20, 10, options=options, cost_bps=1)
        self.assertEqual((out["oos_start"], out["oos_end"], out["unused_bars"]), (21, 51, 2))
        self.assertEqual(
            [(r["train_end"], r["start"], r["end"]) for r in out["folds"]],
            [(20, 21, 31), (30, 31, 41), (40, 41, 51)],
        )
        for name, record in out["methods"].items():
            with self.subTest(method=name):
                targets = [r["weights"] for r in record["folds"] for _ in range(10)]
                actual = replay(prices[21:52], targets + [targets[-1]], lag=0, **options)
                self.assertEqual(actual["stats"], record["stats"])
                self.assertGreater(record["stats"]["trading_cost"], 0)
                self.assertEqual(len(record["folds"]), 3)
                self.assertAlmostEqual(
                    sum(f["turnover"] for f in record["folds"]), record["stats"]["turnover"]
                )
        equal = out["methods"]["equal"]
        self.assertAlmostEqual(equal["mean_concentration"], 0.25)
        self.assertAlmostEqual(equal["mean_weight_change"], 0)
        risk = stdev(sum(row) / 4 for row in asset_returns(prices[21:32]))
        self.assertAlmostEqual(equal["folds"][0]["realized_risk"], risk)
        self.assertAlmostEqual(
            equal["risk_rmse"], math.sqrt(sum(r["risk_error"] ** 2 for r in equal["folds"]) / 3)
        )

    def test_comparison_accepts_and_validates_cash_financing(self):
        args = dict(prices=panel(), train=20, test=10, methods=["equal"])
        baseline = compare_allocations(**args)
        for rate in (0, 10):
            options = {"financing_bps": rate}
            out = call("compare_allocations", dict(args, options=options))
            self.assertEqual(out["options"], options)
            # Fully invested equal weights need no borrowed cash.
            self.assertEqual(out["methods"], baseline["methods"])
        with self.assertRaises(ValueError):
            call("compare_allocations", dict(args, options={"financing_bps": -1}))

    def test_decision_time_excludes_lag_and_future_prices(self):
        prices = panel()
        shock = prices[:31] + [[x * (i + 1) for i, x in enumerate(r)] for r in prices[31:]]
        settings = dict(train=20, test=10, options={"fee_bps": 2, "lag": 2}, cost_bps=0.25)
        ref = compare_allocations(prices, **settings)
        alt = compare_allocations(shock, **settings)
        for name, result in ref["methods"].items():
            for k in (0, 1):
                for key in ("weights", "predicted_risk"):
                    self.assertEqual(
                        result["folds"][k][key], alt["methods"][name]["folds"][k][key]
                    )

    def test_cost_aware_uses_drift_visible_at_decision(self):
        prices = panel()
        out = compare_allocations(
            prices,
            20,
            10,
            methods=["cost_aware"],
            cost_bps=0.02,
            options={"fee_bps": 5, "lag": 2},
        )
        first, second = out["methods"]["cost_aware"]["folds"][:2]
        w = first["weights"]
        prev = replay(prices[22:31], [w] * 9, lag=0, fee_bps=5, liquidate=False)
        holdings = [
            x * q / p / (1 + prev["returns"][-1]) for x, p, q in zip(w, prices[29], prices[30])
        ]
        target = optimize_portfolio(
            covariance(asset_returns(prices[10:31])), current=holdings, cost_bps=0.02
        )
        self.vector(second["weights"], target["weights"])

    def test_invalid_and_bounded(self):
        cov = [[1, 0], [0, 1]]
        for fn, args, kw in [
            (estimate_covariance, ([[1]] * 2,), {"estimator": "bad"}),
            (estimate_covariance, ([[1] * 21] * 2,), {}),
            (estimate_covariance, ([[1, 2]] * 100001,), {}),
            (estimate_covariance, ([[1], [2]], "ew"), {"decay": 0}),
            (optimize_portfolio, (cov,), {"cap": 0.49}),
            (optimize_portfolio, (cov,), {"max_iter": 10001}),
            (optimize_portfolio, (cov,), {"cost_bps": -1}),
            (optimize_portfolio, (cov,), {"current": [0, -1]}),
            (hrp, ([[1, 2], [2, 1]],), {}),
            (hrp, ([[1, 0], [0, 0]],), {}),
            (fit_pca, (cov, 3), {}),
            (project_pca, (fit_pca(cov), [[1]]), {}),
            (black_litterman, (cov, [0, 0], [[1, 0], [1, 0]], [1, 1], [[0, 0], [0, 0]]), {}),
            (black_litterman, (cov, [0, 0], cov, [1, 1], [[1, 2], [2, 1]]), {}),
            (black_litterman, (cov, [0, 0], [[0, 0]], [1]), {}),
            (black_litterman, (cov, [0, 0]), {"tau": 0}),
            (allocation_report, (panel(), "hrp"), {"cap": 0.6}),
            (compare_allocations, (panel(), 20, 10), {"methods": ["equal", "equal"]}),
            (compare_allocations, (panel(), 20, 10), {"options": {"lag": -1}}),
            (compare_allocations, (panel(), 20, 10), {"options": {"unknown": 5}}),
            (compare_allocations, (panel(), 60, 10), {}),
            (compare_allocations, ([[1, 2]] * 140, 2, 2), {}),
        ]:
            with self.subTest(fn=fn.__name__, kw=kw), self.assertRaises(ValueError):
                fn(*args, **kw)
