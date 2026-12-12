import math
import random
import statistics
import unittest

from apthq.derivatives import (
    bond_metrics,
    delta_hedge,
    monte_carlo,
    put_call_parity,
    vasicek_discount,
)
from apthq.pricing import black_scholes


class DerivativesTests(unittest.TestCase):
    def test_pair_uncertainty(self):
        # 0.02 drift cancels the diffusion correction for vol=0.2.
        rng = random.Random(123)
        pairs = [50 * math.expm1(abs(rng.gauss(0, 0.2))) * math.exp(-0.02) for _ in range(9)]
        mc = monte_carlo(100, 100, 1, 0.02, 0.2, pairs=9, seed=123)
        self.assertEqual(mc["paths"], 18)
        self.assertAlmostEqual(mc["price"], statistics.mean(pairs))
        self.assertAlmostEqual(mc["standard_error"], statistics.stdev(pairs) / 3)
        self.assertAlmostEqual(mc["ci95"][1], mc["price"] + 1.96 * mc["standard_error"])

    def test_seed_and_call_put_convergence(self):
        for kind in ("call", "put"):
            mc = monte_carlo(101, 99, 1.5, 0.03, 0.25, kind, 0.02, 5000, 81)
            self.assertEqual(mc, monte_carlo(101, 99, 1.5, 0.03, 0.25, kind, 0.02, 5000, 81))
            self.assertLess(abs(mc["error"]), 4 * mc["standard_error"])
        rare = monte_carlo(1, 1000, 1, 0, 0.01, pairs=20)
        self.assertEqual(rare["positive_payoffs"], 0)
        self.assertIsNone(rare["ci95"])

    def test_continuous_dividend_parity(self):
        c, p = [black_scholes(101, 99, 2, 0.04, 0.2, k, 0.01)["price"] for k in ("call", "put")]
        parity = put_call_parity(c, p, 101, 99, 2, 0.04, 0.01)
        self.assertAlmostEqual(parity["residual"], 0)
        self.assertAlmostEqual(parity["implied_call"], c)
        self.assertAlmostEqual(parity["implied_put"], p)
        self.assertAlmostEqual(put_call_parity(8, 1, 106, 100, 0, 0.04)["residual"], 1)

    def test_static_hedge_cash_account(self):
        for kind in ("call", "put"):
            q = black_scholes(100, 105, 1, 0.03, 0.2, kind)
            hedge = delta_hedge([100, 119, 97], 105, 1, 0.03, 0.2, kind, step=3)
            expected = (q["price"] - q["delta"] * 100) * math.exp(0.03) + q["delta"] * 97
            self.assertAlmostEqual(hedge["pnl"], expected - (0 if kind == "call" else 8))
            self.assertEqual(hedge["trades"], 2)

    def test_dynamic_hedge_and_tail(self):
        path = [100, 110, 90, 103]
        result = delta_hedge(path, 100, 1, 0, 0.2, fee_bps=5, step=2)
        start = black_scholes(100, 100, 1, 0, 0.2)
        last = black_scholes(90, 100, 1 / 3, 0, 0.2)
        expected = start["price"] - 10 * start["delta"] + 13 * last["delta"] - 3
        self.assertAlmostEqual(result["pnl"], expected - result["fees"])
        self.assertAlmostEqual(result["fees"], result["turnover"] * 0.0005)
        self.assertEqual(result["trades"], 3)

    def test_bond_sensitivities(self):
        self.assertAlmostEqual(bond_metrics(100, 0.04, 5, 0.04)["price"], 100)
        zero = bond_metrics(100, 0, 2.5, 0.025)
        self.assertAlmostEqual(zero["price"], 100 / 1.0125**5)
        self.assertAlmostEqual(zero["macaulay_duration"], 2.5)
        for ytm in (-0.01, 0.04):
            b = bond_metrics(100, 0.03, 5, ytm)
            h = 1e-4
            lo, hi = [bond_metrics(100, 0.03, 5, y)["price"] for y in (ytm - h, ytm + h)]
            self.assertAlmostEqual((lo - hi) / 2, b["dv01"], places=7)
            self.assertAlmostEqual(
                (lo - hi) / (2 * h * b["price"]), b["modified_duration"], places=5
            )
            self.assertAlmostEqual(
                (lo + hi - 2 * b["price"]) / (h * h * b["price"]), b["convexity"], places=5
            )

    def test_vasicek_integral(self):
        fixed = vasicek_discount(-0.01, 2, 0.3, -0.01, 0)
        self.assertAlmostEqual(fixed["discount"], math.exp(0.02))
        for k in (1e-10, 0.01, 0.1, 2):
            # Midpoint quadrature of the Brownian kernel, distinct from the closed form.
            n = 2000
            v = (
                0.02**2
                * 3
                / n
                * sum((math.expm1(-k * 3 * (i + 0.5) / n) / k) ** 2 for i in range(n))
            )
            d = vasicek_discount(0.04, 3, k, 0.03, 0.02)
            self.assertAlmostEqual(v, d["variance_integral"], places=8)
            self.assertAlmostEqual(math.exp(-3 * d["zero_rate"]), d["discount"])

    def test_rejected_inputs(self):
        for fn, args in [
            (monte_carlo, (100, 100, 1, 0.05, 0.2, "put", 0, 1)),
            (put_call_parity, (-1, 1, 1, 1, 1, 0)),
            (delta_hedge, ([3, 4], 1, 1, 0, 0.3, "call", 1, 0)),
            (bond_metrics, (100, 0.1, 2.1, 0.03)),
            (bond_metrics, (100, 0.1, 2, -2)),
            (vasicek_discount, (0.01, 1, 0, 0.3, 0.01)),
        ]:
            with self.assertRaises(ValueError):
                fn(*args)
