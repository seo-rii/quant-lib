"""Hand-computed order cash flows and replay costs in starting-capital units."""

import math
import unittest

from apthq.backtest import backtest, replay, trade_cost


class TradeCostTests(unittest.TestCase):
    def test_cash_flows_in_currency_units(self):
        for amount, fee, cash in [(1000, 1, -1004), (-1000, 2, 995), (0, 0, 0)]:
            with self.subTest(amount=amount):
                out = trade_cost(
                    amount,
                    buy_fee_bps=10,
                    sell_fee_bps=20,
                    slippage_bps=5,
                    impact_bps_at_adv=50,
                    adv=4000,
                )
                self.assertAlmostEqual(out["adv_fraction"], 0.25 if amount else 0)
                self.assertAlmostEqual(out["fee_cost"], fee)
                self.assertAlmostEqual(out["slippage_cost"], 0.5 if amount else 0)
                self.assertAlmostEqual(out["impact_cost"], 2.5 if amount else 0)
                self.assertAlmostEqual(out["trading_cost"], fee + 3 if amount else 0)
                self.assertAlmostEqual(out["cash_change"], cash)

    def test_invalid_notional_or_liquidity(self):
        for value in (True, None, "1000", math.nan, math.inf):
            with self.assertRaises(ValueError):
                trade_cost(value)
        for adv in (0, -1, math.inf, 1e-320):
            with self.assertRaises(ValueError):
                trade_cost(1000, adv=adv, impact_bps_at_adv=10)


class ReplayCostTests(unittest.TestCase):
    def check_costs(self, result, fee, slippage=0, impact=0):
        stats = result["stats"]
        self.assertAlmostEqual(stats["fee_cost"], fee, places=12)
        self.assertAlmostEqual(stats["slippage_cost"], slippage, places=12)
        self.assertAlmostEqual(stats["impact_cost"], impact, places=12)
        self.assertAlmostEqual(stats["trading_cost"], fee + slippage + impact, places=12)

    def test_fee_fallback_is_independent_per_side_and_zero_overrides(self):
        for buy, sell, expected in [
            (None, None, 0.01 * 1.1),
            (None, 0, 0.01 * 0.5),
            (0, None, 0.01 * 0.6),
            (50, 200, 0.005 * 0.5 + 0.02 * 0.6),
        ]:
            with self.subTest(buy=buy, sell=sell):
                result = backtest(
                    [100, 120],
                    [0.5, 0],
                    lag=0,
                    fee_bps=100,
                    buy_fee_bps=buy,
                    sell_fee_bps=sell,
                    slippage_bps=10,
                )
                self.check_costs(result, expected, 0.0011)
                self.assertAlmostEqual(result["equity"][-1], 1.1 - expected - 0.0011)

    def test_short_sells_first_and_covers_at_exit_mark(self):
        result = backtest(
            [100, 60],
            [-0.75, 0],
            lag=0,
            buy_fee_bps=30,
            sell_fee_bps=80,
            borrow_bps=40,
        )
        fees = 0.75 * 0.008 + 0.45 * 0.003
        self.check_costs(result, fees)
        self.assertAlmostEqual(result["stats"]["borrow_cost"], 0.003)
        self.assertAlmostEqual(result["equity"][-1], 1.3 - fees - 0.003)

    def test_entry_and_liquidation_have_distinct_impact(self):
        options = dict(lag=0, adv=0.25, impact_bps_at_adv=100)
        closed = backtest([1, 4], [0.25, 0], **options)
        opened = backtest([1, 4], [0.25, 0], liquidate=False, **options)
        # Entry is one ADV. Closing at quadruple the price is four ADV.
        self.check_costs(closed, 0, impact=0.25 * 0.01 + 1 * 0.02)
        self.check_costs(opened, 0, impact=0.25 * 0.01)
        self.assertAlmostEqual(closed["equity"][-1], 1.7275)
        self.assertAlmostEqual(opened["equity"][-1], 1.7475)

    def test_asset_specific_depths_and_rates_without_netting(self):
        result = replay(
            [[2, 4], [8, 1]],
            [[0.25, -0.5], [0, 0]],
            lag=0,
            buy_fee_bps=20,
            sell_fee_bps=50,
            slippage_bps=10,
            adv=[1, 0.5],
            impact_bps_at_adv=[100, 200],
        )
        # Asset A buys .25 and sells 1. Asset B sells .5 and buys .125.
        fees = 0.375 * 0.002 + 1.5 * 0.005
        impact = 0.25 * 0.005 + 1 * 0.01 + 0.5 * 0.02 + 0.125 * 0.01
        self.check_costs(result, fees, 0.001875, impact)
        self.assertAlmostEqual(result["equity"][-1], 2.125 - fees - 0.001875 - impact)

    def test_scalar_broadcast_with_per_asset_rates_and_depths(self):
        for adv, rate, expected in [
            (0.5, [100, 200], 0.5 * 0.01 + 0.125 * 0.01),
            ([0.5, 0.125], 100, 0.5 * 0.01 + 0.125 * 0.01),
            (1, 100, (0.5 * math.sqrt(0.5) + 0.125 * math.sqrt(0.125)) * 0.01),
        ]:
            with self.subTest(adv=adv, rate=rate):
                result = replay(
                    [[1, 1]] * 2,
                    [[0.5, -0.125]] * 2,
                    lag=0,
                    liquidate=False,
                    adv=adv,
                    impact_bps_at_adv=rate,
                )
                self.check_costs(result, 0, impact=expected)

    def test_flip_sizes_from_prior_net_equity_and_drifted_holding(self):
        result = backtest(
            [100, 200, 100],
            [0.5, -0.5, 0],
            lag=0,
            buy_fee_bps=100,
            sell_fee_bps=200,
            slippage_bps=10,
            adv=0.5,
            impact_bps_at_adv=50,
        )
        # Use cash notionals directly. The initial long doubles to 1.
        first = 1.5 - 0.5 * (0.01 + 0.001 + 0.005)
        sell = 1 + first / 2
        cover = first / 4
        fees = (0.5 + cover) * 0.01 + sell * 0.02
        slip = (0.5 + sell + cover) * 0.001
        impact = 0.005 * (0.5 + sell * math.sqrt(2 * sell) + cover * math.sqrt(2 * cover))
        self.check_costs(result, fees, slip, impact)
        self.assertAlmostEqual(result["equity"][1], first)
        self.assertAlmostEqual(result["equity"][2], 1.5 + cover - fees - slip - impact)
        self.assertAlmostEqual(result["turnover"][1], (sell + cover) / first)

    def test_band_skips_rebalance_but_allows_close(self):
        result = backtest(
            [100] * 3,
            [0.5] * 3,
            lag=0,
            band=0.01,
            adv=0.5,
            impact_bps_at_adv=100,
        )
        self.check_costs(result, 0, impact=0.01)
        self.assertAlmostEqual(result["turnover"][1], 0.5 / 0.995)
        self.assertAlmostEqual(result["equity"][-1], 0.99)

    def test_band_trim_pays_large_linear_cost_once(self):
        result = backtest([1] * 5, [1] * 5, lag=0, band=0.2, fee_bps=500, liquidate=False)
        # After entry the holding is 1 / 0.95. Each unit sold costs 0.05.
        self.assertAlmostEqual(result["turnover"][1], (1 / 0.95 - 1) / 0.95, places=14)
        self.assertEqual(result["turnover"][2:], [0, 0])
        self.assertEqual(result["stats"]["trade_bars"], 2)

    def test_band_trim_accounts_for_each_side_and_impact(self):
        result = replay(
            [[1, 1]] * 5,
            [[0.6, -0.4]] * 5,
            lag=0,
            band=0.5,
            buy_fee_bps=1000,
            sell_fee_bps=500,
            slippage_bps=100,
            adv=[0.6, 0.4],
            impact_bps_at_adv=[1000, 2000],
            liquidate=False,
        )
        # With flat marks the positions return to the original proportions
        # as soon as the cost of the trim has been deducted.
        growth = 1 + result["returns"][1]
        for weight, target in zip(result["weights"][1], (0.6, -0.4)):
            self.assertAlmostEqual(weight / growth, target, places=12)
        self.assertEqual(result["turnover"][2:], [0, 0])

    def test_band_trim_uses_smaller_solution_when_full_exit_is_too_expensive(self):
        result = backtest(
            [1, 25, 25, 25],
            [0.5, 0.95, 0.95, 0.95],
            lag=0,
            band=0.1,
            gross_limit=0.95,
            impact_bps_at_adv=5000,
            liquidate=False,
        )
        self.assertLess(result["turnover"][1], 0.05)
        self.assertAlmostEqual(result["weights"][1][0] / (1 + result["returns"][1]), 0.95)
        self.assertEqual(result["turnover"][2], 0)

    def test_band_trim_closes_when_no_solvent_reduction_meets_the_limit(self):
        result = backtest(
            [1] * 4,
            [1] * 4,
            lag=0,
            band=0.2,
            buy_fee_bps=500,
            sell_fee_bps=10000,
            liquidate=False,
        )
        self.assertEqual(result["stats"]["bankrupt_at"], 2)
        self.assertEqual(result["weights"][1], [0])
        self.assertAlmostEqual(result["turnover"][1], 1 / 0.95)

    def test_band_trim_does_not_lose_impact_when_full_adv_ratio_overflows(self):
        result = backtest(
            [1, 25, 25, 25],
            [0.5, 0.95, 0.95, 0.95],
            lag=0,
            band=0.1,
            gross_limit=0.95,
            impact_bps_at_adv=1e-152,
            adv=1e-308,
            liquidate=False,
        )
        self.assertAlmostEqual(result["weights"][1][0] / (1 + result["returns"][1]), 0.95)
        self.assertEqual(result["turnover"][2], 0)

    def test_no_fill_no_cost_with_lag(self):
        result = backtest(
            [10, 20],
            [1, 1],
            buy_fee_bps=30,
            sell_fee_bps=70,
            slippage_bps=10,
            impact_bps_at_adv=500,
            adv=0.1,
        )
        self.check_costs(result, 0)
        self.assertEqual(result["equity"], [1.0, 1.0])

    def test_invalid_rates_and_depths(self):
        for key in ("buy_fee_bps", "sell_fee_bps", "impact_bps_at_adv", "adv"):
            bad = [-1, math.inf, math.nan, True, "3"]
            if key in ("impact_bps_at_adv", "adv"):
                bad.extend([[], [1], [1, 2, 3], [2, -1], [1, math.nan], [False, 1], None])
            if key == "adv":
                bad.extend([0, [1, 0]])
            for value in bad:
                with self.subTest(key=key, value=value), self.assertRaises(ValueError):
                    replay([[1, 1]] * 2, [[0.5, -0.5]] * 2, lag=0, **{key: value})
