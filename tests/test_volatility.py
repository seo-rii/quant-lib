import math
import tempfile
import unittest
from pathlib import Path

from apthq.tools import call, read_csv
from apthq.volatility import ewma_variance, fit_garch, garch_variance, volatility_test


class VolatilityTests(unittest.TestCase):
    def test_path(self):
        self.assertEqual(ewma_variance([1, 0], 0, 0.5), [0.5, 0.25])
        self.assertAlmostEqual(garch_variance([2], 0.2, 0.01, 0.1, 0.8)[0], 0.57)
        with self.assertRaises(ValueError):
            garch_variance([1], 1, 0.1, 0.1, 0.9)
        with self.assertRaises(ValueError):
            fit_garch([0] * 10)

    def test_holdout(self):
        p = [100.0, 104.0, 100.0, 102.0, 105.0, 98.0, 99.0, 94.0]
        a = volatility_test(p, 4, 3)
        b = volatility_test(p[:5] + [110.0, 120.0], 4, 3)
        self.assertEqual(a["garch"], b["garch"])
        self.assertEqual(a["test"], 3)
        c = volatility_test(p[:6], 4, 3)
        changes = [math.log(y / x) for x, y in zip(p, p[1:])]
        h = sum(x * x for x in changes[:4]) / 4
        for x in changes[:4]:
            h = 0.94 * h + 0.06 * x * x
        self.assertAlmostEqual(c["scores"]["ewma"]["rmse"], abs(h - changes[4] ** 2))

    def test_csv_dialects(self):
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "data.csv"
            f.write_text("Gmt time,Close,Volume\n31/01/2020,1,3\n01/02/2020,2,4\n")
            cols = read_csv(f, time_format="%d/%m/%Y")
            self.assertEqual(cols, {"Close": [1, 2], "Volume": [3, 4]})
            with self.assertRaises(ValueError):
                read_csv(f, time_format="%Y-%m-%d")
            f.write_text("date,x\n2020-02-01,1\n2020-02-01,1\n")
            with self.assertRaises(ValueError):
                read_csv(f, time_format="%Y-%m-%d")

    def test_series_resolution(self):
        result = call(
            "arima_forecast",
            {"values": "@C", "p": 0, "d": 1, "steps": 2},
            {"C": [1, 2, 4, 5, 8, 9, 11, 14, 17, 20]},
        )
        self.assertEqual(len(result["forecast"]), 2)
