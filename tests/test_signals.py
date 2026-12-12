import math
import random
import statistics
import unittest

from apthq.indicators import (
    EMA,
    RSI,
    Donchian,
    RollingStats,
    atr,
    bollinger,
    donchian,
    ema,
    kama,
    rolling_regression,
    rolling_std,
    rsi,
    sma,
    zscore,
)
from apthq.signals import STRATEGIES, signal


class IndicatorTests(unittest.TestCase):
    def test_moments_against_independent_windows(self):
        rng = random.Random(130)
        values = [rng.uniform(-100, 100) for _ in range(130)]
        for w in [1, 2, 9, 16, 55]:
            stats = RollingStats(w)
            self.assertIsNone(stats.regression())
            for i, value in enumerate(values):
                moments = stats.update(value)
                fit = stats.regression()
                if i < w - 1:
                    self.assertIsNone(moments)
                    self.assertIsNone(fit)
                    continue
                batch = values[i + 1 - w : i + 1]
                mean = statistics.mean(batch)
                self.assertAlmostEqual(moments[0], mean)
                self.assertAlmostEqual(moments[1], statistics.pstdev(batch))
                if w == 1:
                    self.assertEqual(fit, (0, 0))
                    continue
                x = [j - (w - 1) / 2 for j in range(w)]
                slope = sum(v * t for v, t in zip(batch, x)) / sum(t * t for t in x)
                sse = sum((v - mean - slope * t) ** 2 for v, t in zip(batch, x))
                tss = sum((v - mean) ** 2 for v in batch)
                self.assertAlmostEqual(fit[0], slope)
                self.assertAlmostEqual(fit[1], 1.0 - sse / tss)

    def test_moments_keep_small_variation_and_forget_outliers(self):
        self.assertEqual(rolling_std([1e12, 1e12 + 2], 2), [None, 1])
        self.assertEqual(rolling_std([1e15, 1, 1, 1], 3)[-1], 0.0)
        self.assertEqual(rolling_regression([9, 7, 5], 3), [None, None, (-2, 1)])
        self.assertEqual(rolling_regression([9, 9, 9], 3)[-1], (0, 0))
        with self.assertRaises(ValueError):
            rolling_std([1, 1e308], 2)

    def test_bands_and_center(self):
        self.assertEqual(zscore([3, 3, 1, 3], 2), [None, 0, -1, 1])
        self.assertEqual(sma([3, 3, 1, 3], 2), [None, 3, 2, 2])
        self.assertEqual(bollinger([3, 3, 1], 2), [None, (3, 3, 3), (0, 2, 4)])
        with self.assertRaises(ValueError):
            bollinger([4], width=-1)

    def test_channel_excludes_incoming_and_handles_duplicates(self):
        p = [2, 1, 3, 5, 5, 1, 1, 1, 3, 1, 3, 9]
        for w in (1, 3, 4, 6, 12):
            expected = [None] * w
            for i in range(w, len(p)):
                expected.append((min(p[i - w : i]), max(p[i - w : i])))
            self.assertEqual(donchian(p, w), expected)

    def test_seeds_and_smoothing(self):
        self.assertEqual(ema([2, 3, 4, 7, 2], 3), [None, None, 3, 5, 3.5])
        self.assertEqual(rsi([1, 2, 1, 1], 2), [None, None, 50, 50])
        self.assertAlmostEqual(rsi([1, 2, 1, 1, 2], 2)[-1], 250 / 3)
        self.assertEqual(rsi([3, 3, 3], 2)[-1], 50)
        self.assertEqual(rsi([3, 2, 1], 2)[-1], 0)
        self.assertEqual(rsi([1, 2, 3], 2)[-1], 100)
        self.assertEqual(kama([3, 3, 3, 3], 2), [None, 3, 3, 3])
        self.assertEqual(kama([3], 1), [3])
        self.assertAlmostEqual(kama([1, 2, 3], 2)[-1], 1.5 + 1.5 * (2 / 3) ** 2)
        self.assertAlmostEqual(kama([1, 2, 1], 2)[-1], 1.5 - 0.5 * (2 / 31) ** 2)

    def test_true_range_includes_gaps(self):
        self.assertEqual(
            atr([10, 14, 13, 16], [7, 12, 10, 15], [9, 13, 12, 16], 2),
            [None, 4, 3.5, 3.75],
        )
        with self.assertRaises(ValueError):
            atr([1], [2], [1])
        with self.assertRaises(ValueError):
            atr([1], [], [1])

    def test_streaming_input_rejected_before_use(self):
        for cls in (EMA, RSI, Donchian, RollingStats):
            state = cls(2)
            with self.assertRaises(ValueError):
                state.update(math.nan)
            self.assertIsNone(state.update(2))
            with self.assertRaises(ValueError):
                cls(False)


class SignalTests(unittest.TestCase):
    def test_prefix_invariance_range_and_alignment(self):
        rng = random.Random(77)
        p = [rng.uniform(80.0, 120.0) for _ in range(60)] + list(range(120, 161)) + [20]
        for name in STRATEGIES:
            with self.subTest(name=name):
                positions = signal(name, iter(p))
                self.assertEqual(len(p), len(positions))
                self.assertTrue(all(-1.0 <= x <= 1.0 for x in positions))
                self.assertIn(0.0, positions)
                self.assertEqual(any(positions), name != "cash")
                for size in range(len(p)):
                    self.assertEqual(signal(name, p[:size]), positions[:size])
                self.assertEqual(signal(name, [12.5] * 100), [0.0] * 100)

    def test_momentum_dead_band_and_channel_memory(self):
        self.assertEqual(
            signal("momentum", [100, 110, 100, 121], window=1, threshold=0.1),
            [0, 0, 0, 1],
        )
        self.assertEqual(
            signal("breakout", [3, 2, 3, 4, 3, 2, 4, 4, 5], window=2),
            [0, 0, 0, 1, 1, -1, 1, 1, 1],
        )

    def test_mean_reversion_hysteresis(self):
        p = [10, 10, 10, 10, 7, 8, 9, 10, 13, 11, 10, 12]
        self.assertEqual(
            signal("reversion", p, window=4, entry=1.5, exit=0.2),
            [0, 0, 0, 0, 1, 1, 0, 0, -1, 0, 0, 0],
        )
        self.assertEqual(
            signal("rsi_reversion", p, window=4),
            [0, 0, 0, 0, 1, 1, 0, 0, -1, -1, 0, 0],
        )
        self.assertEqual(signal("rsi_reversion", [4, 3, 2, 10], window=2), [0, 0, 1, -1])

    def test_trend_signs(self):
        self.assertEqual(signal("trend", [1, 3, 1], fast=1, slow=2), [0, 1, -1])
        self.assertEqual(
            signal("macd", [10, 11, 12, 15, 10, 12, 13], fast=1, slow=3, smooth=2),
            [0, 0, 0, 1, -1, 1, 1],
        )
        self.assertEqual(signal("adaptive_trend", [2, 4, 8], window=2), [0, 0, 1])
        self.assertEqual(signal("regression_trend", [2, 4, 8, 4], window=3), [0, 0, 1, 0])
        self.assertEqual(signal("ensemble", [2, 4, 8], window=2), [0, 0, 1])

    def test_volatility_is_log_per_bar_and_capped(self):
        sizes = signal("vol_momentum", [1, 2, 2, 4, 8], window=2, risk_window=2, target=0.1)
        self.assertEqual(sizes[:2], [0, 0])
        self.assertAlmostEqual(sizes[2], 0.2 / math.log(2))
        self.assertEqual(sizes[-1], 1)

    def test_validation(self):
        for name in STRATEGIES:
            for bad in [None, "20", [-1], [0], [True], [math.inf], [math.nan], [10**600]]:
                with self.subTest(name=name, bad=bad), self.assertRaises(ValueError):
                    signal(name, bad)
        for name, kwargs in [
            ("unknown", {}),
            ("trend", {"fast": 30}),
            ("macd", {"smooth": 0}),
            ("momentum", {"threshold": -1}),
            ("momentum", {"window": 1.0}),
            ("momentum", {"unknown": 1}),
            ("reversion", {"entry": 0.5}),
            ("rsi_reversion", {"upper": 50}),
            ("regression_trend", {"min_r2": 1.1}),
            ("vol_momentum", {"target": 0}),
            ("vol_momentum", {"risk_window": 1}),
            ("breakout", {"window": 2**32}),
        ]:
            with self.subTest(name=name, kwargs=kwargs), self.assertRaises(ValueError):
                signal(name, [1, 2, 3], **kwargs)
        for name in ("momentum", "reversion", "adaptive_trend", "breakout", "ensemble"):
            self.assertEqual(signal(name, [1, 2, 3], window=2**30), [0.0] * 3)
