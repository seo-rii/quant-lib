import math
import random
import unittest
from statistics import NormalDist

from apthq.autoreg import (
    arima_diagnostics,
    arima_forecast,
    arima_test,
    ou_fit,
    ou_path,
    ou_sensitivity,
)
from apthq.volatility import variance_diagnostics, volatility_test


class VarianceDiagnosticsTests(unittest.TestCase):
    def test_qlike_at_zero_and_floor(self):
        v = variance_diagnostics([0, 1], [0, 2], variance_floor=0.25)
        self.assertEqual(v["floored"], 1)
        self.assertAlmostEqual(v["qlike"], (math.log(0.25) + math.log(2) + 0.5) / 2)
        self.assertAlmostEqual(v["mae"], 0.5)  # MAE uses raw forecasts
        self.assertEqual(v["count"], 2)
        self.assertEqual(v["subperiods"][1]["start"], 1)
        self.assertEqual(v["subperiods"][1]["stop"], 2)
        flat = variance_diagnostics([0, 0], [1, 1])
        self.assertEqual(flat["acf"], [None])
        self.assertEqual(flat["squared_acf"], [None])

    def test_standardized_lags_and_one_sided_exceedance(self):
        v = variance_diagnostics([-2, 0, 4], [1, 1, 4], lags=2)
        self.assertAlmostEqual(v["acf"][0], 0)
        self.assertAlmostEqual(v["acf"][1], -0.5)
        self.assertAlmostEqual(v["squared_acf"][0], -2 / 3)
        self.assertEqual(v["exceedances"], 1)
        self.assertAlmostEqual(v["coverage_gap"], 2 / 3 - 0.95)

    def test_holdout_alignment_and_subperiod_prefix(self):
        prices = [100 * math.exp(r) for r in [0, 0.01, 0.02, 0.01, 0, 0.04, 0.03, 0.08, 0.10]]
        a = volatility_test(prices, 4, 3, fit=False)
        b = volatility_test(prices[:-1] + [200], 4, 3, fit=False)
        self.assertEqual(a["garch"], b["garch"])
        for key in a["scores"]:
            self.assertEqual(
                a["scores"][key]["subperiods"][0], b["scores"][key]["subperiods"][0]
            )
        first = volatility_test(prices[:6], 4, 3, fit=False)
        self.assertAlmostEqual(first["scores"]["ewma"]["qlike"], math.log(0.0001) + 16)

    def test_limits(self):
        for kwargs in (
            {"lags": 0},
            {"variance_floor": 0},
            {"confidence": 1},
            {"subperiods": 13},
        ):
            with self.assertRaises(ValueError):
                variance_diagnostics([1], [1], **kwargs)
        for forecast in ([0, -1], [1], [0, math.nan]):
            with self.assertRaises(ValueError):
                variance_diagnostics([0, 1], forecast)


class ArimaDiagnosticsTests(unittest.TestCase):
    def test_schur_sign_conventions_and_ljung_box(self):
        e = [1, -1, 1, -1]
        diag = arima_diagnostics([1.2, -0.5], [-1.2, 0.5], e, lags=2)
        self.assertTrue(diag["ar_stable"])
        self.assertTrue(diag["ma_invertible"])
        self.assertIsNone(diag["ljung_box"]["pvalue"])
        unstable = arima_diagnostics([1], [0.9, -0.9], e, lags=1)
        self.assertFalse(unstable["ar_stable"])
        self.assertFalse(unstable["ma_invertible"])
        raw = arima_diagnostics([], [], e, lags=2)
        self.assertEqual(raw["residual_acf"], [-0.75, 0.5])
        q = 4 * 6 * (0.75**2 / 3 + 0.5**2 / 2)
        self.assertAlmostEqual(raw["ljung_box"]["statistic"], q)
        self.assertAlmostEqual(raw["ljung_box"]["pvalue"], math.exp(-q / 2))
        odd = arima_diagnostics([], [], e, lags=1)["ljung_box"]
        self.assertAlmostEqual(odd["pvalue"], math.erfc(math.sqrt(odd["statistic"] / 2)))
        self.assertIsNone(arima_diagnostics([], [], [1, 1, 1])["ljung_box"]["statistic"])

    def test_differenced_intervals(self):
        v = [1, 3, 4, 7, 11, 16, 19]
        for d, factors in ((0, [1, 1, 1]), (1, [1, 2, 3]), (2, [1, 5, 14])):
            model = arima_forecast(v, p=0, d=d, steps=3)
            for i, scale in enumerate(factors):
                width = model["innovation_sd"] * NormalDist().inv_cdf(0.975) * math.sqrt(scale)
                self.assertAlmostEqual(model["upper"][i] - model["forecast"][i], width)
                self.assertAlmostEqual(model["forecast"][i] - model["lower"][i], width)

    def test_same_origin_forecast_comparison_and_frozen_parameters(self):
        values = [4, 1, 3, 7, 6, 8, 12, 1, 5, 80, 100]
        test = arima_test(values, 6, p=0, d=1, horizon=2)
        changed = arima_test(values[:6] + [100] * 5, 6, p=0, d=1, horizon=2)
        self.assertEqual(test["model"], changed["model"])
        scores = test["scores"]
        self.assertEqual(test["test"], 4)
        self.assertEqual(scores["naive"]["first_forecast"], 8)
        self.assertAlmostEqual(scores["mean"]["first_forecast"], sum(values[:6]) / 6)
        self.assertAlmostEqual(scores["drift"]["first_forecast"], 8 + 2 * 4 / 5)
        self.assertAlmostEqual(scores["arima"]["first_forecast"], 8 + 2 * 4 / 5)
        self.assertAlmostEqual(scores["arima"]["last_forecast"], 5 + 2 * 4 / 5)
        self.assertAlmostEqual(scores["naive"]["mae"], (7 + 7 + 79 + 95) / 4)
        for name, row in scores.items():
            for key in ("first_forecast", "half_width"):
                self.assertEqual(row[key], changed["scores"][name][key])
            self.assertEqual(row["coverage"], row["covered"] / 4)

    def test_ma_forecast_and_coverage(self):
        rng = random.Random(709)
        shocks = [rng.gauss(0, 1) for _ in range(1201)]
        x = [a + 0.4 * b for a, b in zip(shocks[1:], shocks)]
        test = arima_test(x, 600, p=0, q=1, horizon=3)
        model = arima_forecast(x[:600], p=0, q=1, steps=3)
        row = test["scores"]["arima"]
        self.assertAlmostEqual(row["first_forecast"], model["forecast"][2])
        self.assertAlmostEqual(row["half_width"], model["upper"][2] - model["forecast"][2])
        self.assertAlmostEqual(row["coverage"], 0.95, delta=0.05)

    def test_limits(self):
        for options in ({"horizon": 0}, {"horizon": 2}, {"lags": 100}, {"confidence": 0.2}):
            with self.assertRaises(ValueError):
                arima_test([1, 2, 4, 2, 3], 4, **options)

    def test_ou_windows_and_instability(self):
        xs = ou_path(3, 0, 0.1, 0.5, steps=150, seed=1)
        windows = ou_sensitivity(xs, [20, 90], dt=2)["windows"]
        self.assertAlmostEqual(windows[1]["half_life"], ou_fit(xs[-90:], 2)["half_life"])
        self.assertEqual(windows[1]["window"], 90)
        self.assertNotEqual(windows[0]["phi"], windows[1]["phi"])
        near = ou_sensitivity(list(range(20)), [20])["windows"][0]
        self.assertTrue(near["near_unit"])
        self.assertIsNone(near["half_life"])
        flat = ou_sensitivity([1] * 20, [10])["windows"][0]
        self.assertEqual(flat["status"], "constant_lags")
        with self.assertRaises(ValueError):
            ou_sensitivity(xs, [len(xs) + 1])
