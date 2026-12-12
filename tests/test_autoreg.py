import math
import random
import unittest

from apthq.autoreg import ar_fit, arima_forecast, difference, ou_fit, ou_path


class ARTests(unittest.TestCase):
    def test_differences_and_reintegration(self):
        x = [0, 1, 4, 9, 16]
        self.assertEqual(difference(x), [1, 3, 5, 7])
        self.assertEqual(difference(x, 2), [2, 2, 2])
        self.assertEqual(arima_forecast(x, p=0, d=2, steps=2)["forecast"], [25, 36])
        self.assertEqual(arima_forecast([2, 4, 6, 8], p=0, d=1, steps=2)["forecast"], [10, 12])
        self.assertEqual(x, [0, 1, 4, 9, 16])

    def test_known_ar2(self):
        x = [1, 7]
        for _ in range(20):
            x.append(2 + 0.7 * x[-1] - 0.4 * x[-2])
        fit = ar_fit(x[:-2], p=2)
        self.assertAlmostEqual(fit["ar"][0], 0.7)
        self.assertAlmostEqual(fit["ar"][1], -0.4)
        self.assertAlmostEqual(fit["intercept"], 2)
        self.assertAlmostEqual(fit["innovation_sd"], 0)
        self.assertEqual(len(fit["residuals"]), len(x) - 4)
        out = arima_forecast(x[:-2], p=2, steps=2)
        for predicted, actual in zip(out["forecast"], x[-2:]):
            self.assertAlmostEqual(predicted, actual)

    def test_shift_and_ols_orthogonality(self):
        x = [1, -2, 4, -5, 6, 7, 4, 1, 2, 4, 3, 5, 9, 7, 1, 2, 8]
        fit = ar_fit(x, 3)
        shifted = ar_fit([v + 10**8 for v in x], 3)
        for a, b in zip(fit["ar"], shifted["ar"]):
            self.assertAlmostEqual(a, b)
        self.assertAlmostEqual(math.fsum(fit["residuals"]), 0)
        for lag in range(1, 4):
            self.assertAlmostEqual(
                math.fsum(a * b for a, b in zip(fit["residuals"], x[3 - lag :])), 0
            )

    def test_moving_average_forecast(self):
        rng = random.Random(349)
        noise = [rng.gauss(0, 1) for _ in range(3000)]
        x = [a + 0.45 * b for a, b in zip(noise[1:], noise)]
        out = arima_forecast(x, p=0, q=1, steps=3)
        self.assertAlmostEqual(out["ma"][0], 0.45, delta=0.1)
        # First-stage AR(35) for 2999 rows, then one lagged innovation.
        self.assertEqual(out["nobs"], len(x) - 36)
        self.assertEqual(out["forecast"][1:], [out["intercept"]] * 2)

    def test_bad_rank_and_work_limit(self):
        for values, options in [
            ([1, 2, 3], {}),
            ([1, 1, 1, 1], {}),
            (list(range(12)), {"p": 2}),
            ([1, float("nan"), 2, 1], {}),
            ([1] * 40000, {"p": 12}),
            ([1, 2, 3, 4], {"d": 3}),
            ([1, 2, 3, 4], {"steps": 513}),
            ([1, 2, 3, 4], {"q": -1}),
            ([1, 2, 3, 4], {"p": 13}),
        ]:
            with self.assertRaises(ValueError):
                arima_forecast(values, **options)


class OUTests(unittest.TestCase):
    def test_exact_decay(self):
        x = ou_path(start=18, mean=10, kappa=math.log(2) / 2, sigma=0, steps=5, dt=2)
        self.assertEqual(x, [18, 14, 12, 11, 10.5, 10.25])
        model = ou_fit(x, dt=2)
        self.assertAlmostEqual(model["mean"], 10)
        self.assertAlmostEqual(model["half_life"], 2)
        self.assertAlmostEqual(model["sigma"], 0)

    def test_seed_and_innovation_variance(self):
        path = ou_path(0, 0, 0.5, 0.8, steps=3000, seed=20)
        self.assertEqual(path[:21], ou_path(0, 0, 0.5, 0.8, steps=20, seed=20))
        fit = ou_fit(path)
        self.assertAlmostEqual(fit["kappa"], 0.5, delta=0.1)
        self.assertAlmostEqual(fit["sigma"], 0.8, delta=0.1)
        self.assertAlmostEqual(
            fit["stationary_sd"] ** 2, fit["sigma"] ** 2 / (2 * fit["kappa"])
        )
        self.assertAlmostEqual(
            fit["innovation_sd"] ** 2, fit["stationary_sd"] ** 2 * (1 - fit["phi"] ** 2)
        )

    def test_invalid_ou(self):
        for x in ([1, 2, 3, 4], [1, -1, 1, -1, 1], [2, 4, 8, 16]):
            with self.assertRaises(ValueError):
                ou_fit(x)
        with self.assertRaises(ValueError):
            ou_path(0, 0, 0.5, -1)
