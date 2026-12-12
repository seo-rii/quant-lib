"""Regression checks for boundary fixes and the pre-contest additions."""

import math
import random
import unittest

from apthq.alpha import factor_experiment
from apthq.backtest import replay
from apthq.execution import fair_value, quote_plan
from apthq.multiple import deflated_sharpe, probabilistic_sharpe, sharpe_inference
from apthq.pairs import engle_granger
from apthq.pricing import black_scholes, implied_vol, iv_diagnostics
from apthq.research import compare, experiment, grid, plateau, walk_forward
from apthq.tools import call, read_csv
from apthq.volatility import range_variance

CLOSE = read_csv("examples/market.csv")["close"]


def panel(rows, assets, seed):
    rng = random.Random(seed)
    prices = [[100.0] * assets]
    for _ in range(rows - 1):
        prices.append([p * math.exp(rng.gauss(0, 0.01)) for p in prices[-1]])
    return prices, [[rng.gauss(0, 1) for _ in range(assets)] for _ in range(rows)]


class Fixes(unittest.TestCase):
    def test_long_only_sleeves_survive_rounding(self):
        prices, scores = panel(100, 5, 3)
        out = factor_experiment(prices, scores, holding=3, options={"long_only": True})
        self.assertTrue(math.isfinite(out["stats"]["total_return"]))
        with self.assertRaises(ValueError):
            replay([[1, 1], [1, 1]], [[-1e-9, 0.5]] * 2, long_only=True)
        dust = replay([[1, 1], [1, 2]], [[-1e-16, 0.5]] * 2, long_only=True, lag=0)
        self.assertEqual(dust["weights"][0][0], 0.0)

    def test_band_holds_at_the_gross_limit(self):
        prices = [
            [100 * (1 + 0.001 * ((i * 7) % 5 - 2)), 100 * (1 + 0.001 * ((i * 3) % 5 - 2))]
            for i in range(51)
        ]
        targets = [[0.5, 0.5]] * 51
        free = replay(prices, targets, band=0.05, fee_bps=0)["stats"]["trade_bars"]
        paid = replay(prices, targets, band=0.05, fee_bps=5)
        # Entry cost lifts exposure above one. Only the trim back to the limit trades.
        self.assertLessEqual(paid["stats"]["trade_bars"], free + 4)
        self.assertLess(paid["stats"]["turnover"], 2.01)
        self.assertTrue(all(sum(map(abs, row)) <= 1 + 1e-12 for row in paid["weights"]))
        loose = replay(prices, targets, band=0.05, fee_bps=5, gross_limit=1.5)
        self.assertLessEqual(paid["stats"]["trade_bars"], loose["stats"]["trade_bars"] + 4)

    def test_flat_implied_volatility_is_not_converged(self):
        price = black_scholes(100, 70, 1, 0.03, 0.05, "call", 0.01)["price"]
        result = iv_diagnostics(price, 100, 70, 1, 0.03, "call", 0.01)
        self.assertEqual(result["stop_reason"], "flat_price")
        self.assertFalse(result["converged"])
        self.assertGreater(result["vol_resolution"], 1e-6)
        with self.assertRaises(ValueError):
            implied_vol(price, 100, 70, 1, 0.03, "call", 0.01)
        exact = black_scholes(100, 100, 1, 0.05, 0.2)["price"]
        ok = iv_diagnostics(exact, 100, 100, 1, 0.05)
        self.assertTrue(ok["converged"] and ok["vol_resolution"] < 1e-12)

    def test_fractional_effective_trials(self):
        changes = [0.01, -0.02, 0.04, -0.01, 0.02, 0.01]
        trials = [0.1, 0.2, 0.3, 0.4]
        low = deflated_sharpe(changes, trials, 2)["z"]
        mid = deflated_sharpe(changes, trials, 2.5)["z"]
        high = deflated_sharpe(changes, trials, 3)["z"]
        self.assertTrue(high < mid < low)
        # Counts just above one must not lower the hurdle below the single-trial case.
        single = deflated_sharpe(changes, trials, 1)
        for near in (1.0001, 1.2):
            result = deflated_sharpe(changes, trials, near)
            self.assertEqual((result["benchmark"], result["dsr"]), (0.0, single["dsr"]))
        for bad in (0.5, 4.5, True, "2"):
            with self.assertRaises(ValueError):
                deflated_sharpe(changes, trials, bad)

    def test_augmented_residual_test(self):
        def walk(rng, n, theta):
            e = [rng.gauss(0, 1) for _ in range(n + 1)]
            level, out = 0.0, []
            for i in range(1, n + 1):
                level += e[i] + theta * e[i - 1]
                out.append(math.exp(level * 0.01))
            return out

        rng = random.Random(7)
        rejected = {0: 0, 4: 0}
        for i in range(30):
            y, x = walk(rng, 150, -0.6), walk(rng, 150, -0.6)
            for lags in rejected:
                p = engle_granger(y, x, simulations=39, seed=i, lags=lags)["pvalue"]
                rejected[lags] += p <= 0.05
        self.assertGreaterEqual(rejected[0], 20)
        self.assertLessEqual(rejected[4], 5)
        base = engle_granger(CLOSE[:60], CLOSE[1:61], simulations=19)
        self.assertEqual(base["adf_lags"], 0)
        self.assertEqual(engle_granger(CLOSE[:60], CLOSE[1:61], 19, lags=2)["adf_lags"], 2)
        for bad in (-1, 13, 1.0, 29):
            with self.assertRaises(ValueError):
                engle_granger(CLOSE[:60], CLOSE[1:61], 19, lags=bad)


class Additions(unittest.TestCase):
    def test_plateau_prefers_supported_candidates(self):
        rows = [
            {"candidate": {"name": "m", "window": w}, "score": s}
            for w, s in [(2, 9.0), (4, 0.0), (6, 0.0), (8, 5.0), (10, 6.0), (12, 3.0)]
        ]
        rows.append({"candidate": {"name": "m", "window": 14}, "score": None})
        rows.append({"candidate": {"name": "other"}, "score": 4.0})
        ranked = plateau(rows)
        self.assertEqual(ranked[0]["candidate"], {"name": "m", "window": 10})
        self.assertAlmostEqual(ranked[0]["neighbor_score"], 14 / 3)
        lone = next(r for r in ranked if r["candidate"]["name"] == "other")
        self.assertEqual((lone["neighbors"], lone["neighbor_score"]), (0, 4.0))
        self.assertIsNone(ranked[-1]["neighbor_score"])
        self.assertNotIn("neighbor_score", rows[0])
        edge = next(r for r in ranked if r["candidate"].get("window") == 12)
        self.assertEqual(edge["neighbors"], 1)

    def test_selection_is_opt_in(self):
        rules = grid("momentum", window=[4, 6, 8, 12, 16, 24], threshold=[0, 0.003])
        costs = {"lag": 1, "fee_bps": 2}
        best = compare(CLOSE[:121], rules, **costs)
        self.assertNotIn("neighbor_score", best[0])
        self.assertEqual(best[0]["candidate"]["threshold"], 0.003)
        smooth = compare(CLOSE[:121], rules, selection="plateau", **costs)
        self.assertEqual(
            smooth[0]["candidate"], {"window": 8, "threshold": 0, "name": "momentum"}
        )
        self.assertEqual(smooth[0]["neighbors"], 3)
        plain = walk_forward(CLOSE, 80, 24, rules, gap=4, **costs)
        self.assertNotIn("selection", plain)
        chosen = walk_forward(CLOSE, 80, 24, rules, gap=4, selection="plateau", **costs)
        self.assertEqual(chosen["selection"], "plateau")
        self.assertIn("train_neighbor_score", chosen["folds"][0])
        report = experiment(CLOSE, 80, 24, rules, gap=4, selection="plateau", **costs)
        self.assertEqual(report["folds"][0]["candidate"], chosen["folds"][0]["candidate"])
        with self.assertRaises(ValueError):
            compare(CLOSE[:121], rules, selection="median")
        by_tool = call(
            "compare", {"prices": CLOSE[:121], "candidates": rules, "selection": "plateau"}
        )
        self.assertIn("neighbor_score", by_tool["ranking"][0])

    def test_sharpe_inference(self):
        changes = [0.01, -0.02, 0.04, -0.01, 0.02, 0.01, 0.03, -0.01]
        result = sharpe_inference(changes)
        psr = probabilistic_sharpe(changes)
        self.assertEqual(result["psr"], psr["psr"])
        self.assertEqual(result["dependence_ratio"], 1.0)
        low, high = result["interval"]
        self.assertAlmostEqual((low + high) / 2, result["sharpe"])
        self.assertTrue(low < 0 < high and not result["track_record_met"])
        # Hand check: 1 + factor * (z / S)^2 with factor = se^2 * (T - 1).
        factor = result["standard_error"] ** 2 * 7
        self.assertAlmostEqual(
            result["min_track_record"],
            1 + factor * (1.6448536269514722 / result["sharpe"]) ** 2,
        )
        self.assertIsNone(sharpe_inference(changes, benchmark=1.0)["min_track_record"])
        trending = [0.01, 0.012, 0.011, 0.009, -0.01, -0.012, -0.011, -0.009] * 6
        wide = sharpe_inference(trending, lags=3)
        self.assertGreater(wide["dependence_ratio"], 1.5)
        self.assertGreater(wide["adjusted_standard_error"], wide["standard_error"])
        for bad in ({"lags": 8}, {"lags": -1}, {"confidence": 1}, {"lags": 1.0}):
            with self.assertRaises(ValueError):
                sharpe_inference(changes, **bad)
        # Alternating returns: rho_1 = -15/16, Bartlett weight one half.
        self.assertAlmostEqual(
            sharpe_inference([0.01, -0.01] * 8, lags=1)["dependence_ratio"], 1 / 16
        )

    def test_range_variance(self):
        o, h, lo, c = [100.0, 104.0], [110.0, 104.0], [95.0, 104.0], [105.0, 104.0]
        span, move = math.log(110 / 95), math.log(105 / 100)
        self.assertAlmostEqual(
            range_variance(o, h, lo, c, "parkinson", 1)[0], span**2 / (4 * math.log(2))
        )
        self.assertAlmostEqual(
            range_variance(o, h, lo, c, "garman_klass", 1)[0],
            0.5 * span**2 - (2 * math.log(2) - 1) * move**2,
        )
        self.assertAlmostEqual(
            range_variance(o, h, lo, c, "rogers_satchell", 1)[0],
            math.log(110 / 105) * math.log(110 / 100) + math.log(95 / 105) * math.log(95 / 100),
        )
        self.assertEqual(range_variance(o, h, lo, c, "parkinson", 1)[1], 0.0)
        self.assertEqual(range_variance(o, h, lo, c, "parkinson", 2)[0], None)
        # Flat bars with alternating gaps isolate the close-to-open term.
        opens, closes, last = [], [], 100.0
        for i in range(6):
            opens.append(last * (1.01 if i % 2 else 0.99))
            closes.append(opens[-1])
            last = closes[-1]
        path = range_variance(opens, opens, opens, closes, "yang_zhang", 2)
        gaps = [math.log(opens[i] / closes[i - 1]) for i in (4, 5)]
        self.assertEqual(path[:2], [None, None])
        self.assertAlmostEqual(path[-1], (gaps[0] - gaps[1]) ** 2 / 2)
        rng = random.Random(1)
        bars, last = [], 100.0
        for _ in range(600):
            start = level = last * math.exp(rng.gauss(0, 0.003))
            top = low = level
            for _ in range(100):
                level *= math.exp(rng.gauss(0, 0.001))
                top, low = max(top, level), min(low, level)
            bars.append((start, top, low, level))
            last = level
        cols = list(zip(*bars))
        for name in ("parkinson", "garman_klass", "rogers_satchell", "yang_zhang"):
            values = [v for v in range_variance(*cols, name, 20) if v is not None]
            mean = math.fsum(values) / len(values)
            self.assertTrue(0.7e-4 < mean < 1.2e-4, (name, mean))
        future = [list(col) for col in cols]
        future[3][-1] *= 1.0001
        self.assertEqual(
            range_variance(*cols, "yang_zhang", 20)[:-1],
            range_variance(*future, "yang_zhang", 20)[:-1],
        )
        for bad in (
            dict(estimator="close"),
            dict(window=0),
            dict(estimator="yang_zhang", window=1),
            dict(window=True),
        ):
            with self.assertRaises(ValueError):
                range_variance(o, h, lo, c, **bad)
        with self.assertRaises(ValueError):
            range_variance([100], [99], [95], [98])
        with self.assertRaises(ValueError):
            range_variance([100, 100], [101], [99], [100])

    def test_fair_value(self):
        book = fair_value([[9998, 3], [9996, 25], [9995, 25]], [[10002, 4], [10004, 25]], 10)
        self.assertEqual(
            (book["wall_bid"], book["wall_ask"], book["wall_mid"]), (9996, 10004, 10000)
        )
        self.assertEqual(book["filtered_mid"], 10000)
        self.assertEqual(book["mid"], 10000)
        self.assertIsNone(fair_value([[9998, 3]], [[10002, 4]], 5)["filtered_mid"])
        for bad in (([], [[1, 1]], 1), ([[2, 1]], [[2, 1]], 1), ([[1, 1]], [[2, 1]], 0)):
            with self.assertRaises(ValueError):
                fair_value(*bad)

    def test_quote_plan(self):
        bids = [[9998, 3], [9996, 25], [9995, 2]]
        asks = [[10002, 4], [10004, 25], [10005, 1]]

        def rows(plan):
            return [(o["kind"], o["side"], o["price"], o["quantity"]) for o in plan["orders"]]

        self.assertEqual(
            rows(quote_plan(bids, asks, 10000, 0, 50)),
            [("make", "buy", 9999.0, 50), ("make", "sell", 10001.0, 50)],
        )
        crossed_fair = quote_plan([[10001, 5], [9996, 25]], [[10004, 25]], 10000, 45, 50)
        self.assertEqual(
            rows(crossed_fair),
            [
                ("take", "sell", 10001, 5),
                ("make", "buy", 9997.0, 5),
                ("make", "sell", 10003.0, 90),
            ],
        )
        self.assertEqual(crossed_fair["position_range"], [-50, 50])
        full = quote_plan(bids, asks, 10000, 50, 50)
        self.assertIsNone(full["bid"])
        self.assertEqual(full["ask"]["quantity"], 100)
        cleared = quote_plan([[10000, 6], [9996, 25]], asks, 10000, 45, 50, clear=20)
        self.assertEqual(rows(cleared)[0], ("clear", "sell", 10000, 6))
        short = quote_plan(bids, [[10000, 6], [10004, 25]], 10000, -45, 50, clear=20)
        self.assertEqual(rows(short)[0], ("clear", "buy", 10000, 6))
        # A price exactly at fair is cleared, never taken.
        self.assertEqual(rows(quote_plan([[10000, 6]], asks, 10000, 0, 50))[0][0], "make")
        skewed = quote_plan(bids, asks, 10000, 40, 50, skew=0.1)
        self.assertEqual(skewed["reference"], 9996.0)
        self.assertEqual(skewed["bid"]["price"], 9995.0)
        self.assertEqual(rows(skewed)[0], ("take", "sell", 9998, 3))
        capped = quote_plan(bids, asks, 10000, 0, 50, quote_size=7)
        self.assertEqual((capped["buy_quantity"], capped["sell_quantity"]), (7, 7))
        decimal = quote_plan(
            [[100.1, 5]], [[100.2, 7], [100.4, 9]], 100.3, 0, 10, 0.1, 0.1, tick=0.1
        )
        self.assertEqual(
            rows(decimal),
            [("take", "buy", 100.2, 7), ("make", "buy", 100.2, 3), ("make", "sell", 100.4, 10)],
        )
        # A zero edge on a grid reference still leaves the two quotes apart.
        for book in (([[9999, 3]], [[10001, 4]]), ([], [])):
            flat = quote_plan(*book, 10000, 0, 10, make_edge=0)
            self.assertEqual((flat["bid"]["price"], flat["ask"]["price"]), (9999.0, 10001.0))
        half = quote_plan([[9999, 3]], [[10000, 4]], 9999.5, 0, 10, make_edge=0)
        self.assertEqual((half["bid"]["price"], half["ask"]["price"]), (9999.0, 10000.0))
        # A level resting at or ahead of the edge price does not push the quote back.
        joined = quote_plan([[9999, 3], [9990, 30]], [[10001, 4]], 10000, 0, 10)
        self.assertEqual(joined["bid"]["price"], 9999.0)
        ahead = quote_plan([[9999, 3], [9990, 30]], [[10003, 4]], 10000, 0, 10, make_edge=2)
        self.assertEqual((ahead["bid"]["price"], ahead["ask"]["price"]), (9998.0, 10002.0))
        empty = quote_plan([], [], 10000, 0, 5)
        self.assertEqual((empty["bid"]["price"], empty["ask"]["price"]), (9999.0, 10001.0))
        rng = random.Random(5)
        for _ in range(300):
            mid = rng.randrange(50, 150)
            bid_side = [[mid - 1 - i, rng.randrange(1, 9)] for i in range(rng.randrange(0, 4))]
            ask_side = [[mid + 1 + i, rng.randrange(1, 9)] for i in range(rng.randrange(0, 4))]
            limit = rng.randrange(1, 20)
            position = rng.randrange(-limit, limit + 1)
            plan = quote_plan(
                bid_side,
                ask_side,
                mid + rng.choice([0, 1, rng.uniform(-3, 3)]),
                position,
                limit,
                take_edge=rng.choice([0, 1]),
                make_edge=rng.choice([0, 1, 2]),
                skew=rng.choice([0, 0.2]),
                clear=rng.choice([None, 0, limit // 2]),
            )
            low, high = plan["position_range"]
            self.assertTrue(-limit <= low <= position <= high <= limit)
            bid, ask = plan["bid"], plan["ask"]
            taken = {o["price"]: o["quantity"] for o in plan["orders"] if o["kind"] != "make"}
            left_ask = next((px for px, q in ask_side if taken.get(px, 0) < q), None)
            left_bid = next((px for px, q in bid_side if taken.get(px, 0) < q), None)
            if bid and left_ask is not None:
                self.assertLess(bid["price"], left_ask)
            if ask and left_bid is not None:
                self.assertGreater(ask["price"], left_bid)
            if bid and ask:
                self.assertLess(bid["price"], ask["price"])
        for bad in (
            dict(position=51),
            dict(limit=0),
            dict(fair=0),
            dict(take_edge=-1),
            dict(tick=0),
            dict(clear=51),
            dict(quote_size=0),
            dict(position=1.0),
        ):
            with self.assertRaises(ValueError):
                quote_plan(bids, asks, **{"fair": 10000, "position": 0, "limit": 50, **bad})
        with self.assertRaises(ValueError):
            quote_plan([[10, 1]], [[10, 1]], 10, 0, 5)


if __name__ == "__main__":
    unittest.main()
