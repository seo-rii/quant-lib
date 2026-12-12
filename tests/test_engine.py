import math
import unittest

from apthq.backtest import backtest, replay
from apthq.execution import (
    book_features,
    maker_quote,
    replay_book,
    schedule,
    sweep,
    target_order,
)
from apthq.metrics import diagnostics, drawdowns, performance, returns, tail_risk
from apthq.pricing import black_scholes, implied_vol, kelly, position_size
from apthq.research import bootstrap, compare, experiment, grid, stress, walk_forward


class AccountingTests(unittest.TestCase):
    def test_no_lookahead(self):
        p = [100, 200, 100]
        self.assertAlmostEqual(backtest(p, [1, 0, 0])["equity"][-1], 0.5)
        self.assertAlmostEqual(backtest(p, [1, 0, 0], lag=0)["equity"][-1], 2)
        self.assertEqual(backtest(p, [1, 0, 0], lag=2)["returns"], [0, 0])

    def test_buy_and_liquidate(self):
        result = backtest([10, 11], [1, 1], lag=0, fee_bps=70, slippage_bps=30)
        self.assertAlmostEqual(result["stats"]["trading_cost"], 0.021)
        self.assertAlmostEqual(result["equity"][-1], 1.079)
        self.assertAlmostEqual(result["stats"]["turnover"], 2.1)

    def test_drifted_weight_turnover(self):
        prices = [[1, 1], [2, 1], [2, 1]]
        targets = [[0.5, 0.5]] * 3
        trial = replay(prices, targets, lag=0, liquidate=False)
        self.assertAlmostEqual(trial["turnover"][1], 1 / 3)
        trial = replay(prices, targets, lag=0, liquidate=False, band=0.4)
        self.assertEqual(trial["turnover"][1], 0)
        self.assertAlmostEqual(trial["weights"][1][0], 2 / 3)

    def test_borrow_and_insolvency(self):
        trial = backtest([1, 1, 3, 1], [-1] * 4, lag=0, borrow_bps=50)
        self.assertEqual(trial["stats"]["bankrupt_at"], 2)
        self.assertAlmostEqual(trial["equity"][1], 0.995)
        self.assertEqual(trial["equity"][-2:], [0, 0])
        self.assertEqual(trial["stats"]["max_drawdown"], 1)

    def test_constraints(self):
        for x, y, kw in [
            ([1, 0], [0, 0], {}),
            ([2, 1], [0], {}),
            ([1, 1], [0, 1.1], {}),
            ([1, 2], [0, -1], dict(long_only=True)),
            ([1, 2], [0, 0], dict(fee_bps=-1)),
        ]:
            with self.assertRaises(ValueError):
                backtest(x, y, **kw)
        with self.assertRaises(ValueError):
            replay([[1, 2], [2]], [[0], [1]])

    def test_risk_metrics(self):
        self.assertEqual(returns([1, 2, 1]), [1, -0.5])
        self.assertAlmostEqual(sum(returns([1, 2, 1], log=True)), 0)
        self.assertEqual(drawdowns([1, 0.5, 2, 1]), [0, 0.5, 0, 0.5])
        metrics = performance([-0.5, 0, 1, 0.5], periods=4)
        self.assertAlmostEqual(metrics["total_return"], 0.5)
        self.assertAlmostEqual(metrics["compound_rate"], 0.5)
        self.assertEqual(metrics["underwater_bars"], 2)
        self.assertAlmostEqual(metrics["sharpe"], 0.5 / math.sqrt(1.25 / 3))
        self.assertEqual(tail_risk([-0.4, -0.2, 0, 0.1], 0.75), {"var": 0.2, "cvar": 0.4})
        self.assertAlmostEqual(tail_risk([-0.4, -0.2, 0, 0.1], 0.625)["cvar"], 1 / 3)
        self.assertIsNone(diagnostics([1] * 6)["lag1"])
        self.assertIsNone(performance([0, 0])["sharpe"])
        for seq in ([], [float("nan")], [-1.01]):
            with self.assertRaises(ValueError):
                performance(seq)


class ResearchTests(unittest.TestCase):
    def setUp(self):
        self.p = [100 + 4 * math.sin(i * 0.3) for i in range(101)]
        self.specs = grid("momentum", window=[2, 5], threshold=[0, 0.005])

    def test_train_and_test_boundaries(self):
        res = walk_forward(self.p, 36, 20, self.specs, gap=4)
        self.assertEqual(
            [(f["train_end"], f["start"], f["end"]) for f in res["folds"]],
            [(36, 40, 60), (56, 60, 80), (76, 80, 100)],
        )
        self.assertEqual(len(res["returns"]), 60)
        alt = walk_forward(self.p[:37] + [80] * 64, 36, 20, self.specs, gap=4)
        for key in ("candidate", "train_score"):
            self.assertEqual(res["folds"][0][key], alt["folds"][0][key])
        truncated = walk_forward(self.p[:-1], 36, 20, self.specs, gap=4)
        self.assertEqual(truncated["returns"], res["returns"][:40])
        self.assertEqual(truncated["unused_bars"], 19)

    def test_first_fill_uses_prior_history(self):
        candidate = [{"name": "momentum", "window": 1}]
        res = walk_forward([1, 2, 3, 4, 5], 1, 2, candidate, gap=1)
        self.assertAlmostEqual(res["returns"][0], 4 / 3 - 1)
        self.assertAlmostEqual(res["stats"]["total_return"], 5 / 3 - 1)

    def test_selection_delay_even_with_warmed_indicators(self):
        out = experiment([1, 2, 3, 4, 5], 2, 2, [{"name": "momentum", "window": 1}])
        self.assertAlmostEqual(out["stats"]["total_return"], 5 / 4 - 1)
        self.assertEqual(out["last_fold_stress"]["late"]["total_return"], 0)
        self.assertEqual(out["last_fold_stress"]["base"], out["folds"][0]["stats"])

    def test_grid_ranking_and_flat_data(self):
        self.assertEqual(len(self.specs), 4)
        ranked = compare([10] * 60, self.specs)
        self.assertEqual([row["candidate"] for row in ranked], self.specs)
        with self.assertRaises(ValueError):
            walk_forward([10] * 60, 30, 10, self.specs, objective="sharpe")
        with self.assertRaises(ValueError):
            grid("momentum", window=range(65))

    def test_resampling_and_adverse_cases(self):
        base = experiment(self.p, 36, 20, self.specs, gap=4, fee_bps=2)
        self.assertEqual(base["last_fold_stress"]["base"], base["folds"][-1]["stats"])
        self.assertEqual(base["reference"]["bars"], 60)
        self.assertEqual(bootstrap([0.1, -0.05] * 10), bootstrap([0.1, -0.05] * 10))
        self.assertEqual(bootstrap([0] * 20)["loss_fraction"], 0)
        cases = stress(self.p, self.specs[0])
        self.assertLess(cases["extra_5bps"]["total_return"], cases["base"]["total_return"])


class MicrostructureTests(unittest.TestCase):
    def test_quote_features(self):
        f = book_features([[99, 6], [98, 3]], [[101, 2]], [99, 3, 102, 5])
        self.assertEqual(f["weighted_mid"], 100.5)
        self.assertEqual(f["ofi"], 1)
        self.assertEqual(f["top_imbalance"], 0.5)
        self.assertAlmostEqual(f["depth_imbalance"], 7 / 11)
        with self.assertRaises(ValueError):
            book_features([[101, 1]], [[101, 1]])

    def test_event_ledger(self):
        book = {"bids": [[99, 5]], "asks": [[101, 2]]}
        orders = [{"units": 5, "limit": 101}, {"units": 0}, {"units": 3}]
        ledger = replay_book([book] * 3, orders, 1000, 5, fee_bps=100)
        self.assertEqual(ledger["position"], 0)
        self.assertEqual(ledger["traded"], 4)
        self.assertEqual(ledger["requested"], 7)
        self.assertAlmostEqual(ledger["cash"], 992)
        self.assertAlmostEqual(ledger["fees"], 4)
        self.assertEqual(ledger["equity"][1], 1000)
        with self.assertRaises(ValueError):
            replay_book([book] * 3, orders, 100, 5)

    def test_partial_fills(self):
        buy = sweep([[10, 2], [11, 3], [12, 1]], 7, 11, 100)
        self.assertEqual(buy["remaining"], 2)
        self.assertAlmostEqual(buy["cash_delta"], -53.53)
        sell = sweep([[10, 3], [9, 2]], -4, 10, 100)
        self.assertEqual(sell["filled"], -3)
        self.assertAlmostEqual(sell["cash_delta"], 29.7)
        self.assertIsNone(sweep([], 2)["vwap"])
        with self.assertRaises(ValueError):
            sweep([[2, 2], [1, 2]], 1)

    def test_inventory_and_lot(self):
        quote = maker_quote(100, 3, 2, 1, 0.1, 1.5, 0.05, 3)
        self.assertIsNone(quote["bid"])
        self.assertAlmostEqual(quote["reservation"], 98.8)
        self.assertGreaterEqual(quote["ask"], quote["reservation"] + quote["half_spread"])
        self.assertEqual(
            target_order(1000, 505, 0, 1, 99, 101, 10, lot=2, fee_bps=5)["quantity"], 4
        )
        self.assertEqual(target_order(1000, 0, 3, 0, 99, 101, 3, lot=2)["quantity"], -2)

    def test_schedule(self):
        self.assertEqual(schedule(-11, [1, 1, 1]), [-4, -4, -3])
        self.assertEqual(schedule(7, [0, 2, 5]), [0, 2, 5])


class PricingTests(unittest.TestCase):
    def test_price_greeks_and_bisection(self):
        self.assertAlmostEqual(black_scholes(100, 100, 1, 0.05, 0.2)["price"], 10.45058357)
        for kind in ("call", "put"):

            def value(s=100, v=0.25, t=1, r=0.04, kind=kind):
                return black_scholes(s, 105, t, r, v, kind, 0.02)["price"]

            actual = black_scholes(100, 105, 1, 0.04, 0.25, kind, 0.02)
            self.assertAlmostEqual(
                implied_vol(actual["price"], 100, 105, 1, 0.04, kind, 0.02), 0.25
            )
            h = 0.0001
            self.assertAlmostEqual(
                (value(100 + h) - value(100 - h)) / (2 * h), actual["delta"], places=5
            )
            self.assertAlmostEqual(
                (value(100 + h) - 2 * value() + value(100 - h)) / (h * h),
                actual["gamma"],
                places=4,
            )
            self.assertAlmostEqual(
                (value(v=0.25 + h) - value(v=0.25 - h)) / (2 * h), actual["vega"], places=5
            )
            self.assertAlmostEqual(
                (value(t=1 - h) - value(t=1 + h)) / (2 * h), actual["theta"], places=5
            )
            self.assertAlmostEqual(
                (value(r=0.04 + h) - value(r=0.04 - h)) / (2 * h), actual["rho"], places=4
            )
        with self.assertRaises(ValueError):
            implied_vol(101, 100, 100, 1, 0.05)

    def test_sizing(self):
        self.assertAlmostEqual(kelly(0.6, 1)["weight"], 0.1)
        self.assertEqual(kelly(0.1, 2)["weight"], 0)
        self.assertEqual(position_size(10000, 100, 95, 0.01, lot=3, fee_bps=10)["units"], 18)
