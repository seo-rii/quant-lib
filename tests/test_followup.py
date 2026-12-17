"""Checks for calibration and accounting fixes that follow the boundary hardening."""

import math
import random
import statistics
import unittest

from apthq.allocation import compare_allocations
from apthq.autoreg import arima_forecast
from apthq.backtest import replay
from apthq.execution import quote_plan
from apthq.forecast import spa
from apthq.making import micro_price, passive_replay
from apthq.pairs import kalman_filter, kalman_smoother, pair_path, pairs_lab, synthetic_pair
from apthq.tools import call


class Followup(unittest.TestCase):
    def test_financing_charges_borrowed_cash_only(self):
        prices = [[100.0], [101.0], [102.0], [103.0]]
        levered = replay(
            prices, [[1.5]] * 4, lag=0, gross_limit=2, financing_bps=10, liquidate=False
        )
        self.assertAlmostEqual(levered["returns"][0], 1.5 * 0.01 - 0.5 * 0.001)
        self.assertGreater(levered["stats"]["financing_cost"], 0)
        self.assertEqual(levered["stats"]["borrow_cost"], 0.0)
        for path in ([[1.0]] * 4, [[-1.0]] * 4):
            flat = replay(prices, path, lag=0, gross_limit=2, financing_bps=10)
            self.assertEqual(flat["stats"]["financing_cost"], 0.0)
        # Short proceeds fund the long leg, so a 130/30 book borrows no cash.
        two = [[100.0, 100.0], [101.0, 99.0], [102.0, 98.0]]
        hedged = replay(two, [[1.3, -0.3]] * 3, lag=0, gross_limit=2, financing_bps=10)
        self.assertEqual(hedged["stats"]["financing_cost"], 0.0)
        with self.assertRaises(ValueError):
            replay(prices, [[1.0]] * 4, financing_bps=-1)
        by_tool = call(
            "backtest",
            {
                "prices": [100, 101, 102, 103],
                "targets": [1.5] * 4,
                "options": {"lag": 0, "gross_limit": 2, "financing_bps": 10},
            },
        )
        self.assertGreater(by_tool["stats"]["financing_cost"], 0)

    def test_limit_trim_pays_its_own_cost(self):
        prices = [
            [100 * (1 + 0.001 * ((i * 7) % 5 - 2)), 100 * (1 + 0.001 * ((i * 3) % 5 - 2))]
            for i in range(51)
        ]
        targets = [[0.5, 0.5]] * 51
        free = replay(prices, targets, band=0.05)["stats"]["trade_bars"]
        for fee in (5, 50, 300):
            paid = replay(prices, targets, band=0.05, fee_bps=fee, slippage_bps=fee / 5)
            # One trim after the entry pays for it. No dust trims follow.
            self.assertEqual(paid["stats"]["trade_bars"], free + 1)

    def test_kalman_z_has_unit_scale(self):
        spreads = {"empirical": [], "model": []}
        for seed in range(8):
            sample = synthetic_pair("cointegrated", 600, seed)
            for mode, bucket in spreads.items():
                rows = kalman_filter(sample["y"], sample["x"], 120, z_scale=mode)
                bucket.append(statistics.pstdev(row["z"] for row in rows))
        self.assertTrue(all(0.9 < v < 1.1 for v in spreads["empirical"]), spreads)
        self.assertTrue(all(v < 0.8 for v in spreads["model"]), spreads)
        sample = synthetic_pair("cointegrated", 400, 42)
        base = kalman_filter(sample["y"], sample["x"], 120, z_scale="model")
        rows = kalman_filter(sample["y"], sample["x"], 120)
        for old, new in zip(base, rows):
            self.assertEqual(old["beta"], new["beta"])
            self.assertEqual(old["innovation_variance"], new["innovation_variance"])
            self.assertAlmostEqual(new["z"] * new["innovation_scale"], new["spread"])
            self.assertAlmostEqual(
                old["z"] * math.sqrt(old["innovation_variance"]), old["spread"]
            )
        self.assertNotIn("innovation_scale", base[0])
        # The scale at t uses innovations before t only.
        longer = {k: v + [v[-1] * 1.5] for k, v in sample.items()}
        self.assertEqual(kalman_filter(longer["y"], longer["x"], 120)[: len(rows)], rows)
        self.assertEqual(len(kalman_smoother(sample["y"], sample["x"], 120)), len(rows))
        traded = {
            mode: pairs_lab(sample["y"], sample["x"], 120, simulations=19, z_scale=mode)
            for mode in spreads
        }
        self.assertEqual(traded["model"]["methods"]["kalman"]["stats"]["trade_bars"], 0)
        self.assertGreater(traded["empirical"]["methods"]["kalman"]["stats"]["trade_bars"], 0)
        self.assertEqual(
            traded["model"]["methods"]["fixed"], traded["empirical"]["methods"]["fixed"]
        )
        with self.assertRaises(ValueError):
            pair_path(sample["y"], sample["x"], 120, method="kalman", z_scale="rolling")

    def test_strong_moving_average_root(self):
        estimates = []
        for seed in range(12):
            rng = random.Random(seed)
            noise = [rng.gauss(0, 1) for _ in range(1001)]
            series = [a + 0.9 * b for a, b in zip(noise[1:], noise)]
            estimates.append(arima_forecast(series, p=0, q=1)["ma"][0])
        # A fixed AR(5) first stage averaged about 0.84 here.
        self.assertAlmostEqual(statistics.fmean(estimates), 0.9, delta=0.02)
        rng = random.Random(3)
        short = arima_forecast([rng.gauss(0, 1) for _ in range(22)], p=0, q=1)
        # Short samples keep the previous AR(5) first stage.
        self.assertEqual(short["nobs"], 22 - 5 - 1)

    def test_equivalent_allocations_are_reported(self):
        rng = random.Random(2)
        prices = [[100.0] * 5]
        for _ in range(200):
            prices.append(
                [
                    p * math.exp(rng.gauss(0.0003, 0.01 * (1 + i / 3)))
                    for i, p in enumerate(prices[-1])
                ]
            )
        self.assertEqual(
            compare_allocations(prices)["equivalent"],
            [["equal", "black_litterman"], ["min_variance", "cost_aware"]],
        )
        self.assertEqual(
            compare_allocations(prices, cost_bps=5)["equivalent"],
            [["equal", "black_litterman"]],
        )
        views = {"p": [[1, -1, 0, 0, 0]], "q": [0.01]}
        self.assertEqual(
            compare_allocations(prices, views=views)["equivalent"],
            [["min_variance", "cost_aware"]],
        )
        self.assertEqual(
            compare_allocations(prices, methods=["equal", "risk_parity"])["equivalent"], []
        )

    def test_trade_through_respects_price_priority(self):
        events = [
            {
                "kind": "place",
                "id": "a",
                "side": "buy",
                "price": 99,
                "units": 3,
                "ahead": 1,
                "mid": 100,
            },
            {
                "kind": "place",
                "id": "b",
                "side": "buy",
                "price": 98,
                "units": 2,
                "ahead": 0,
                "mid": 100,
            },
            {
                "kind": "place",
                "id": "c",
                "side": "sell",
                "price": 101,
                "units": 2,
                "ahead": 0,
                "mid": 100,
            },
            {"kind": "trade", "side": "buy", "price": 98, "units": 5, "mid": 100},
            {"kind": "trade", "side": "sell", "price": 102, "units": 1, "mid": 100},
            {"kind": "mark", "mid": 100},
        ]

        def fills(**options):
            out = passive_replay(events, 10, horizons=(1,), **options)["fills"]
            return [(f["id"], f["price"], f["units"]) for f in out]

        self.assertEqual(fills(), [("b", 98, 2)])
        # Five units reach 98: one queued ahead at 99, three for a, one for b, then c.
        self.assertEqual(fills(trade_through=True), [("a", 99, 3), ("b", 98, 1), ("c", 101, 1)])
        with self.assertRaises(ValueError):
            passive_replay(events, 10, trade_through=1)
        by_tool = call(
            "passive_replay", {"events": events, "inventory_limit": 10, "trade_through": True}
        )
        self.assertEqual(by_tool["fills_count"], 3)

    def test_clear_continues_past_taken_levels(self):
        plan = quote_plan([[9990, 5]], [[9998, 5], [10000, 10]], 10000, -45, 50, clear=20)
        rows = [(o["kind"], o["side"], o["price"], o["quantity"]) for o in plan["orders"]]
        self.assertEqual(rows[:2], [("take", "buy", 9998, 5), ("clear", "buy", 10000, 10)])
        self.assertEqual(plan["position_range"], [-50, 50])
        mirror = quote_plan([[10002, 5], [10000, 10]], [[10010, 5]], 10000, 45, 50, clear=20)
        rows = [(o["kind"], o["side"], o["price"], o["quantity"]) for o in mirror["orders"]]
        self.assertEqual(rows[:2], [("take", "sell", 10002, 5), ("clear", "sell", 10000, 10)])

    def test_micro_price_recovers_imbalance_drift(self):
        rng = random.Random(4)
        bid, quotes = 1000, []
        for _ in range(10000):
            x, y = rng.randrange(1, 40), rng.randrange(1, 40)
            quotes.append({"bid": bid, "ask": bid + 1, "bid_size": x, "ask_size": y})
            if rng.random() < 0.3:
                bid += 1 if rng.random() < x / (x + y) else -1
        table = micro_price(quotes)
        values = [row["adjustment"] for row in table["states"]]
        self.assertEqual([row["bin"] for row in table["states"]], [0, 1, 2, 3, 4])
        self.assertEqual(values, sorted(values))
        for low, high in zip(values, reversed(values)):
            self.assertAlmostEqual(low, -high)
        # The mid moves with probability 0.3, up with the bid share of size.
        # The top bin holds shares of 0.8 and more, so its drift is near 0.3 * 0.76.
        self.assertAlmostEqual(values[-1], 0.3 * 0.76, delta=0.02)
        self.assertLess(table["last_term"], 1e-6)
        self.assertEqual(table["transitions"], 9999)
        scaled = [dict(q, bid=q["bid"] / 4, ask=q["ask"] / 4) for q in quotes[:2000]]
        whole = micro_price(quotes[:2000])["states"]
        for a, b in zip(micro_price(scaled, tick=0.25)["states"], whole):
            self.assertAlmostEqual(a["adjustment"] * 4, b["adjustment"])
        # One state that always steps up one tick, and its mirror.
        up = [{"bid": 10 + i, "ask": 11 + i, "bid_size": 9, "ask_size": 1} for i in range(6)]
        steps = micro_price(up, bins=2, terms=1)["states"]
        self.assertEqual([row["adjustment"] for row in steps], [-1.0, 1.0])
        # Balanced sizes put each move and its mirror in one bin, so the drift cancels.
        even = [
            {"bid": 100 + i, "ask": 101 + i, "bid_size": 5, "ask_size": 5} for i in range(4)
        ]
        for bins in (5, 1):
            flat = micro_price(even, bins=bins)["states"]
            self.assertEqual([row["adjustment"] for row in flat], [0.0])
        frozen = [{"bid": 10, "ask": 11, "bid_size": 5, "ask_size": 5}] * 5
        wide = [{"bid": 10 + i, "ask": 15 + i, "bid_size": 5, "ask_size": 5} for i in range(5)]
        for bad in (
            frozen,
            wide,
            quotes[:1],
            [{"bid": 2, "ask": 1, "bid_size": 1, "ask_size": 1}] * 3,
        ):
            with self.assertRaises(ValueError):
                micro_price(bad)
        with self.assertRaises(ValueError):
            micro_price(quotes[:50], bins=21)

    def test_spa_reports_expected_blocks(self):
        rng = random.Random(1)
        rows = [[rng.gauss(0, 1) for _ in range(3)] for _ in range(60)]
        self.assertEqual(spa(rows, block=5, samples=49)["expected_blocks"], 12)
        draws = [[rng.randrange(60) for _ in range(60)] for _ in range(20)]
        self.assertIsNone(spa(rows, indices=draws)["expected_blocks"])


if __name__ == "__main__":
    unittest.main()
