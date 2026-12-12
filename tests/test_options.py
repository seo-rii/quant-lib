import math
import random
import unittest
from statistics import fmean, stdev

from apthq.options import asian_option, crr_price, greek_check
from apthq.pricing import black_scholes, implied_vol, iv_diagnostics


class IVTests(unittest.TestCase):
    def test_round_trip_and_accounting(self):
        for k in ("call", "put"):
            for sigma in (0.15, 0.2, 0.35, 2.5):
                args = (100, 105, 1.5, -0.02)
                price = black_scholes(*args, sigma, k, 0.01)["price"]
                d = iv_diagnostics(price, *args, k, 0.01)
                self.assertTrue(d["converged"])
                self.assertAlmostEqual(d["vol"], sigma, places=8)
                self.assertEqual(implied_vol(price, *args, k, 0.01), d["vol"])
                self.assertEqual(d["model_price"] - price, d["residual"])
                self.assertEqual(d["iterations"], d["newton_steps"] + d["bisections"] + 1)
                low, high = d["bracket"]
                self.assertLessEqual(low, d["vol"])
                self.assertLessEqual(d["vol"], high)
                self.assertEqual(high - low, d["bracket_width"])
                self.assertEqual(d["vega"], black_scholes(*args, d["vol"], k, 0.01)["vega"])

    def test_deep_otm_small_price_does_not_imply_small_volatility_error(self):
        args = (100, 500, 0.5, -0.05)
        p = black_scholes(*args, 0.32)["price"]
        self.assertLess(p, 1e-10)
        d = iv_diagnostics(p, *args)
        self.assertGreater(d["bisections"], 0)
        self.assertAlmostEqual(d["vol"], 0.32, places=8)

    def test_status_and_invalid_inputs(self):
        d = iv_diagnostics(10.45, 100, 100, 1, 0.05, max_iter=1)
        self.assertEqual(d["stop_reason"], "max_iterations")
        self.assertFalse(d["converged"])
        self.assertFalse(d["price_within_tolerance"])
        exact = black_scholes(100, 100, 1, 0.05, 0.2)["price"]
        self.assertEqual(iv_diagnostics(exact, 100, 100, 1, 0.05)["stop_reason"], "exact_price")
        for p in (
            0,
            101,
            black_scholes(100, 100, 1, 0.05, 1e-8)["price"],
            black_scholes(100, 100, 1, 0.05, 10)["price"],
        ):
            with self.assertRaises(ValueError):
                iv_diagnostics(p, 100, 100, 1, 0.05)
        for opts in (
            dict(max_iter=True),
            dict(max_iter=257),
            dict(vol_tol=0),
            dict(price_tol=float("nan")),
            dict(vol_tol=-1),
        ):
            with self.assertRaises(ValueError):
                iv_diagnostics(10.45, 100, 100, 1, 0.05, **opts)


class SensitivityTests(unittest.TestCase):
    def test_cross_check_with_carry(self):
        for k in ("call", "put"):
            d = greek_check(100, 105, 1.2, 0.04, 0.25, k, 0.02)
            self.assertEqual(
                set(d["absolute_error"]), {"delta", "gamma", "theta", "vega", "rho"}
            )
            for name, err in d["absolute_error"].items():
                self.assertLess(err, 1e-6)
                self.assertLess(err, abs(d["coarse"][name] - d["analytic"][name]))
                self.assertEqual(
                    d["richardson"][name], (4 * d["fine"][name] - d["coarse"][name]) / 3
                )
        for h in (0, 1e-25, 0.5, True):
            with self.assertRaises(ValueError):
                greek_check(100, 105, 1, 0.05, 0.2, step=h)


class TreeTests(unittest.TestCase):
    def test_one_step_and_parity_on_same_grid(self):
        d = crr_price(100, 100, 1, 0.05, 0.2, dividend=0.01, steps=1)
        p = (math.exp(0.04) - math.exp(-0.2)) / (math.exp(0.2) - math.exp(-0.2))
        self.assertAlmostEqual(d["probability_up"], p)
        self.assertAlmostEqual(d["price"], math.exp(-0.05) * p * 100 * math.expm1(0.2))
        c, p = [
            crr_price(100, 105, 1, 0.05, 0.2, k, 0.01, steps=41)["price"]
            for k in ("call", "put")
        ]
        self.assertAlmostEqual(c - p, 100 * math.exp(-0.01) - 105 * math.exp(-0.05))

    def test_grid_convergence_and_early_exercise(self):
        args = (100, 100, 1, 0.05, 0.2)
        for k in ("call", "put"):
            coarse = crr_price(*args, k, steps=16)
            fine = crr_price(*args, k, steps=400, american=True)
            self.assertLess(abs(fine["european_error"]), abs(coarse["european_error"]))
            self.assertLess(abs(fine["european_error"]), 0.006)
            self.assertGreaterEqual(fine["price"], fine["european"])
            if k == "call":
                self.assertEqual(fine["early_exercise_premium"], 0)
                self.assertIsNone(fine["first_exercise_step"])
            else:
                self.assertAlmostEqual(fine["price"], 6.09, places=2)
                self.assertGreater(fine["early_exercise_nodes"], 0)
                self.assertGreater(fine["early_exercise_premium"], 0.5)
        for s, k, q in [(50, "put", 0.0), (200, "call", 0.2)]:
            d = crr_price(s, 100, 1, 0.05, 0.2, k, q, american=True)
            self.assertEqual(d["first_exercise_step"], 0)
            self.assertEqual(d["price"], abs(s - 100))

    def test_invalid_grid(self):
        with self.assertRaises(ValueError):
            crr_price(100, 100, 1, 0.5, 0.1, steps=1)
        for opts in (dict(steps=0), dict(steps=True), dict(steps=1025), dict(american=1)):
            with self.assertRaises(ValueError):
                crr_price(100, 100, 1, 0.05, 0.2, **opts)


class AsianTests(unittest.TestCase):
    def test_vanilla_limit_control_and_single_evaluation_stream(self):
        for k in ("call", "put"):
            d = asian_option(100, 100, 1, 0.05, 0.2, k, fixings=1, pairs=64, pilot=32)
            self.assertEqual(d["control_beta"], 1)
            self.assertAlmostEqual(
                d["price"], black_scholes(100, 100, 1, 0.05, 0.2, k)["price"]
            )
            self.assertLess(d["standard_error"], 1e-12)
        a, b = [asian_option(100, 100, 1, 0.05, 0.2, pilot=n, pairs=1024) for n in [64, 512]]
        self.assertEqual(a["raw_price"], b["raw_price"])
        self.assertEqual(a["raw_standard_error"], b["raw_standard_error"])
        self.assertNotEqual(a["control_beta"], b["control_beta"])
        self.assertLess(b["standard_error"], b["raw_standard_error"] / 5)
        self.assertAlmostEqual(b["geometric_price"], 5.94020022163352)
        self.assertGreater(b["price"], b["geometric_price"])

    def test_independent_pair_error_reconstruction(self):
        n = 64
        d = asian_option(
            100, 99, 1, 0.05, 0.2, "put", 0.01, fixings=2, pairs=n, pilot=16, seed=122
        )
        rng = random.Random(122)
        raw, cv = [], []
        for _ in range(n):
            w, z = [rng.gauss(0, 1) * 0.2 / math.sqrt(2) for _ in range(2)]
            pa = pg = 0
            for side in (-1, 1):
                s1 = 100 * math.exp(0.01 + side * w)
                s2 = s1 * math.exp(0.01 + side * z)
                pa += max(0, 99 - (s1 + s2) / 2)
                pg += max(0, 99 - math.sqrt(s1 * s2))
            raw.append(pa * math.exp(-0.05) / 2)
            cv.append(
                raw[-1] - d["control_beta"] * (pg * math.exp(-0.05) / 2 - d["geometric_price"])
            )
        self.assertAlmostEqual(d["raw_price"], fmean(raw))
        self.assertAlmostEqual(d["price"], fmean(cv))
        self.assertAlmostEqual(d["raw_standard_error"], stdev(raw) / math.sqrt(n))
        self.assertAlmostEqual(d["standard_error"], stdev(cv) / math.sqrt(n))

    def test_no_pilot_variance_and_invalid_controls(self):
        d = asian_option(100, 10000, 1, 0.05, 0.2, pairs=5, pilot=5)
        self.assertEqual(d["control_beta"], 0)
        self.assertEqual(d["positive_pairs"], 0)
        self.assertIsNone(d["ci95"])
        for opts in (
            dict(pairs=1),
            dict(fixings=True),
            dict(fixings=513),
            dict(pilot=0),
            dict(seed=False),
            dict(pairs=100000),
        ):
            with self.assertRaises(ValueError):
                asian_option(100, 100, 1, 0.05, 0.2, **opts)
