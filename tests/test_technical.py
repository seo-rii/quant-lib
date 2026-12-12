import math
import random
import unittest

from apthq.technical import (
    adx,
    atr_trailing,
    confirmed_pivots,
    session_vwap,
    trend_filter,
    volume_filter,
)


class TechnicalTests(unittest.TestCase):
    def test_vwap_sessions_and_zeros(self):
        p = [10, 11, 12, 13, 14, 15]
        high = [x + 1 for x in p]
        low = [x - 1 for x in p]
        result = session_vwap(high, low, p, [1, 3, 0, 0, 2, 2], [1, 1, 1, 2, 2, 2])
        self.assertEqual(result, [10, 10.75, 10.75, None, 14, 14.5])
        self.assertAlmostEqual(session_vwap([15], [9], [9], [1])[0], 11)

    def test_wilder_hand_calculation(self):
        # First two TRs 3,2. DM pairs (+2,0),(0,+1).
        bars = adx([11, 13, 12, 12], [9, 11, 10, 10], [10, 12, 11, 11], 2)
        self.assertEqual(bars[:2], [None, None])
        self.assertIsNone(bars[2][0])
        self.assertAlmostEqual(bars[2][1], 40)
        self.assertAlmostEqual(bars[2][2], 20)
        self.assertAlmostEqual(bars[3][0], 100 / 3)
        self.assertAlmostEqual(bars[3][1], 100 * 0.5 / 2.25)
        f = [9] * 7
        self.assertEqual(adx(f, f, f, 3)[5], (0, 0, 0))
        self.assertEqual(adx([10, 11], [10, 9], [10, 10], 1)[1], (0, 0, 0))

    def test_confirmation_reset(self):
        p = [10, 11, 12, 13, 14, 15]
        days = [1, 1, 1, 1, 2, 2]
        for sign in (1, -1):
            c = p[::sign]
            signals = trend_filter(c, c, c, [1] * 6, days, window=2, confirm=2)
            self.assertEqual(signals, [0, 0, 0, sign, 0, 0])

    def test_pivots_delayed_no_plateaus(self):
        h = [9, 10, 9, 8, 8, 9]
        result = confirmed_pivots(h, h, 1, 2)
        self.assertEqual(result, [(None, None)] * 3 + [(None, 10), (None, None), (None, None)])
        rng = random.Random(17)
        p = [rng.randrange(1, 10) for _ in range(100)]
        for left, right in ((1, 1), (4, 7), (6, 1)):
            got = confirmed_pivots(p, p, left, right)
            for i in range(left + right, len(p)):
                chunk = p[i - left - right : i + 1]
                mid = chunk.pop(left)
                self.assertEqual(
                    got[i],
                    (mid if mid < min(chunk) else None, mid if mid > max(chunk) else None),
                )

    def test_trailing_stop_rearm(self):
        h = [11, 16, 17, 19, 20, 21]
        lows = [9, 11, 14, 17, 18, 19]
        c = [10, 15, 16, 18, 19, 20]
        targets = [1, 1, 1, 1, 0, 1]
        # At bar 1 the old stop survives. Bar 2 touches the stop set at bar 1.
        self.assertEqual(atr_trailing(h, lows, c, targets, 1, 0.25), [1, 1, 0, 0, 0, 1])
        short = atr_trailing(
            [30 - x for x in lows],
            [30 - x for x in h],
            [30 - x for x in c],
            [-w for w in targets],
            1,
            0.25,
        )
        self.assertEqual(short, [-1, -1, 0, 0, 0, -1])

    def test_frozen_quantiles(self):
        p = [100, 110, 99, 120, 118]
        v = [100, 50, 50, 35, 49]
        base = volume_filter(p, v, 2, 0.5, 0, 1)
        self.assertAlmostEqual(base["return_cutoff"], math.log(0.99) / 2)
        self.assertEqual(base["targets"], [0, 0, 0, 0, 1])
        self.assertEqual(base["neutral_count"], 1)
        alt = volume_filter(p + [1e7], v + [1e-6], 2, 0.5, 0, 1)
        for key in ("return_cutoff", "volume_low", "volume_high"):
            self.assertEqual(base[key], alt[key])
        self.assertEqual(base["targets"], alt["targets"][:-1])

    def test_volume_gaps_and_extremes(self):
        data = volume_filter([1, 2, 3, 4, 5, 6, 7, 8, 9], [0, 1, 100, 50, 25, 0, 2, 400, 1], 4)
        self.assertEqual(data["valid_training_changes"], 2)
        self.assertAlmostEqual(data["volume_low"], math.log(0.5))
        self.assertEqual(data["missing_test_changes"], 4)
        self.assertEqual(data["targets"][-4:], [1] * 4)

    def test_prefix_invariance(self):
        p = [10 + math.sin(i) for i in range(50)]

        def run(values):
            h = [n + 1 for n in values]
            lows = [n - 1 for n in values]
            v = [1] * len(values)
            return (
                session_vwap(h, lows, values, v),
                adx(h, lows, values, 3),
                trend_filter(h, lows, values, v, window=3, confirm=2),
                confirmed_pivots(h, lows, 2, 3),
                atr_trailing(h, lows, values, v, 3, 1),
            )

        full = run(p)
        for i in range(len(p)):
            for a, b in zip(full, run(p[:i])):
                self.assertEqual(a[:i], b)

    def test_invalid_data(self):
        p = [10, 11, 12]
        for fn, args in [
            (adx, ([10], [11], [11])),
            (session_vwap, (p, p, p, [0, -1, 0])),
            (trend_filter, (p, p, p, p, [1, 2, 1])),
            (confirmed_pivots, (p, p, 3, 0)),
            (atr_trailing, (p, p, p, [1, 2, 0])),
            (volume_filter, (p, [1, 0, 2], 2)),
            (volume_filter, (p, p, 3)),
        ]:
            with self.assertRaises(ValueError):
                fn(*args)
