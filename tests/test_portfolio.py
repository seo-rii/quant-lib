import math
import random
import statistics
import unittest

from apthq import portfolio as pf


class PortfolioTests(unittest.TestCase):
    def assertVector(self, left, right, places=8):
        self.assertEqual(len(left), len(right))
        for x, y in zip(left, right):
            self.assertAlmostEqual(x, y, places=places)

    def test_returns_time_by_asset(self):
        prices = [[2, 8], [4, 4], [6, 5]]
        self.assertEqual(pf.asset_returns(prices), [[1, -0.5], [0.5, 0.25]])
        self.assertEqual(prices[0], [2, 8])

    def test_covariance_unbiased_and_shrinkage(self):
        returns = [[1, 4], [2, 2], [3, 0]]
        self.assertEqual(pf.covariance(returns, 0), [[1, -2], [-2, 4]])
        self.assertEqual(pf.covariance(returns, 1), [[1, 0], [0, 4]])
        self.assertEqual(pf.covariance(returns, 0.25), [[1, -1.5], [-1.5, 4]])

    def test_risk_and_hedge(self):
        cov = [[1, 0.8], [0.8, 1]]
        self.assertAlmostEqual(pf.portfolio_risk([1, -0.5], cov, 4), math.sqrt(1.8))
        self.assertVector(pf.risk_contributions([1, -0.5], cov), [4 / 3, -1 / 3])
        self.assertEqual(pf.portfolio_risk([1, -1], [[1, 1], [1, 1]]), 0)
        self.assertEqual(pf.portfolio_risk([1, 0], [[0, 0], [0, 1]]), 0)
        with self.assertRaises(ValueError):
            pf.risk_contributions([0, 0], cov)

    def test_two_asset_solutions(self):
        cov = [[1, 0], [0, 4]]
        self.assertVector(pf.inverse_volatility(cov), [2 / 3, 1 / 3])
        self.assertVector(pf.risk_parity(cov), [2 / 3, 1 / 3])
        self.assertVector(pf.risk_budget(cov, [1, 4]), [0.5, 0.5])
        self.assertVector(pf.min_variance(cov), [0.8, 0.2])
        self.assertVector(pf.min_variance(cov, 0.6), [0.6, 0.4])
        self.assertVector(pf.min_variance(cov, 0.5), [0.5, 0.5])
        self.assertVector(pf.min_variance([[1, 1.5], [1.5, 4]]), [1, 0])
        self.assertVector(pf.min_variance([[1, -2], [-2, 4]]), [2 / 3, 1 / 3])
        self.assertVector(pf.min_variance([[1]]), [1])

    def test_correlated_risk_budget_and_scale_invariance(self):
        cov = [[1, 0.1, -0.5], [0.1, 2, 0.3], [-0.5, 0.3, 4]]
        tiny = [[x * 1e-15 for x in row] for row in cov]
        for solver in [pf.min_variance, pf.risk_parity, pf.inverse_volatility]:
            self.assertVector(solver(cov), solver(tiny))
        w = pf.risk_budget(cov, [2, 3, 5])
        self.assertVector(pf.risk_contributions(w, cov), [0.2, 0.3, 0.5])
        self.assertAlmostEqual(sum(w), 1)

    def test_capped_kkt_conditions(self):
        rng = random.Random(802)
        for n in (3, 5, 8):
            returns = [[rng.gauss(0, j + 1) for j in range(n)] for _ in range(20)]
            cov = pf.covariance(returns)
            cap = 1.5 / n
            w = pf.min_variance(cov, cap)
            self.assertAlmostEqual(sum(w), 1)
            self.assertGreaterEqual(min(w), 0)
            self.assertLessEqual(max(w), cap + 1e-12)
            marginal = [sum(x * y for x, y in zip(row, w)) for row in cov]
            for i in range(n):
                for j in range(n):
                    if w[i] > 1e-9 and w[j] < cap - 1e-9:
                        self.assertLessEqual(marginal[i], marginal[j] + 1e-7)

    def test_rotation_tied_cutoffs_skip_and_warmup(self):
        data = [[10] * 4, [15, 11, 11, 9], [10, 12, 14, 16]]
        result = pf.rotate(data, window=1, top=2, skip=1)
        self.assertEqual(result, [[0.0] * 4, [0.0] * 4, [0.5, 0.25, 0.25, 0]])
        self.assertEqual(pf.rotate(data, 1, 2, 1, True)[-1], [0.25, 0, 0, -0.25])
        self.assertEqual(pf.rotate([[1, 1], [2, 2]], 1, long_short=True)[-1], [0, 0])

    def test_pairs_prior_window_hysteresis_and_reset(self):
        data = [[math.exp(x), 1] for x in [-1, 0, 1, 3, -4]]
        path = pf.pair_trade(data, window=3, entry=2, exit=0.2)
        self.assertEqual(path, [[0, 0]] * 3 + [[-0.5, 0.5], [0, 0]])
        flat = [[x, 1] for x in [4, 3, 2, 1, 1, 1, 1, 10]]
        self.assertEqual(pf.pair_trade(flat, 4)[-1], [0, 0])

    def test_pairs_against_two_pass_reference(self):
        rng = random.Random(104)
        spreads = [rng.gauss(0, 1) for _ in range(80)]
        data = [[math.exp(x), 1] for x in spreads]
        for window in (2, 7, 40):
            expected = [[0, 0]] * window
            side = 0
            for t in range(window, len(data)):
                prev = spreads[t - window : t]
                z = (spreads[t] - statistics.mean(prev)) / statistics.stdev(prev)
                if side == 0:
                    side = 1 if z <= -1.5 else -1 if z >= 1.5 else 0
                elif z * side >= -0.25:
                    side = 0
                expected.append([0.5 * side, -0.5 * side])
            self.assertEqual(pf.pair_trade(data, window, 1.5, 0.25), expected)

    def test_causality_and_huge_windows(self):
        prices = [[2, 5], [3, 6], [1, 8], [4, 7], [2, 3], [1, 4], [8, 5]]
        for f in (pf.rotate, pf.pair_trade, pf.allocation_path):
            path = f(prices, window=3)
            for t in range(1, len(prices)):
                self.assertEqual(path[:t], f(prices[:t], window=3))
            self.assertEqual(f(prices, window=10**12), [[0, 0]] * len(prices))
        path = pf.allocation_path(prices, 3, 2)
        self.assertEqual(path[3], pf.allocate(prices[:4]))
        self.assertEqual(path[4], path[3])
        self.assertIsNot(path[3], path[4])
        self.assertEqual(path[5], pf.allocate(prices[2:6]))

    def test_limits_rebalance_and_risk_target(self):
        self.assertVector(pf.limit_weights([3, -1], 0.8, 1), [0.4, -0.4])
        self.assertVector(pf.limit_weights([0.1, 0.2]), [0.1, 0.2])
        self.assertVector(pf.rebalance([0, 1], [1, 0], turnover_limit=0.5), [0.25, 0.75])
        self.assertVector(pf.rebalance([0, 1], [0.1, 0.9], 0.1), [0, 1])
        cov = [[1, 0], [0, 1]]
        self.assertVector(pf.scale_to_risk([1, 0], cov, 1, 4), [0.5, 0])
        self.assertVector(pf.scale_to_risk([2, -1], cov, 10, cap=0.4), [0.4, -0.2])
        self.assertVector(pf.scale_to_risk([0, 0], cov, 1), [0, 0])

    def test_invalid_inputs(self):
        data = [[1, 1], [2, 1], [3, 1]]
        for fn, args in [
            (pf.asset_returns, ([[1], [1, 2]],)),
            (pf.asset_returns, ([[0], [1]],)),
            (pf.asset_returns, ([[math.nan], [1]],)),
            (pf.asset_returns, ([[True], [1]],)),
            (pf.covariance, ([[1, 2]],)),
            (pf.covariance, (data, 1.1)),
            (pf.portfolio_risk, ([1], [[1, 1], [1, 1]])),
            (pf.min_variance, ([[1, 2], [2, 1]],)),
            (pf.min_variance, ([[1, 0.9, 0.9], [0.9, 1, -0.8], [0.9, -0.8, 1]],)),
            (pf.min_variance, ([[1, 0], [0.1, 1]],)),
            (pf.min_variance, ([[1, 0], [0, 1]], 0.49)),
            (pf.risk_budget, ([[1]], [0])),
            (pf.allocate, (data, "equal", 0, 0.7)),
            (pf.allocate, (data, "risk_parity")),
            (pf.rotate, (data, 1, 2, 0, True)),
            (pf.rotate, (data, 1, 1, -1)),
            (pf.pair_trade, (data, 2, 1, 1)),
            (pf.pair_trade, ([[1, 2, 3]],)),
            (pf.allocation_path, (data, 2, 0)),
            (pf.limit_weights, ([0.5], -1)),
            (pf.scale_to_risk, ([0.5], [[1]], math.inf)),
            (pf.rebalance, ([1], [0, 1])),
        ]:
            with self.subTest(fn=fn, args=args), self.assertRaises(ValueError):
                fn(*args)


if __name__ == "__main__":
    unittest.main()
