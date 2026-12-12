import itertools
import unittest
from random import Random

from apthq.slicing import execution_schedule


class SlicingTests(unittest.TestCase):
    def test_plans_and_residuals(self):
        plan = execution_schedule(
            -103, 3, risk=0.2, lot=5, volumes=[100, 200, 200], participation=0.25
        )
        self.assertEqual(plan["slices"], [-25, -40, -35])
        self.assertEqual(plan["remaining"], [-78, -38, -3])
        self.assertEqual(plan["residual"], -3)
        self.assertEqual(plan["scheduled"], -100)
        self.assertEqual(plan["temporary_cost"], 3450)
        self.assertEqual(plan["risk_penalty"], 1507.4)
        self.assertEqual(plan["objective"], 4957.4)

    def test_neutral_even_slices_risk_frontloads(self):
        self.assertEqual(execution_schedule(15, 3)["slices"], [5, 5, 5])
        self.assertEqual(execution_schedule(15, 3, risk=1)["slices"], [9, 4, 2])
        self.assertEqual(execution_schedule(16, 3)["slices"], [6, 5, 5])
        self.assertEqual(execution_schedule(0, 1)["slices"], [0])
        self.assertEqual(execution_schedule(3, 1, lot=10)["residual"], 3)
        self.assertEqual(
            execution_schedule(20, 2, volumes=[50, 100], participation=0)["residual"], 20
        )

    def test_combined_caps_and_exact_decimal_participation(self):
        plan = execution_schedule(
            100, 3, caps=[28, 31, 99], volumes=[1000, 100, 0], participation=0.29
        )
        self.assertEqual(plan["effective_caps"], [28, 29, 0])
        self.assertEqual(plan["slices"], [28, 29, 0])
        self.assertEqual(plan["residual"], 43)
        self.assertEqual(execution_schedule(10**12, 2, caps=[1, 2])["scheduled"], 3)

    def test_exhaustive_small_optima(self):
        rng = Random(829)
        for _ in range(120):
            t, lot = rng.randint(1, 5), rng.randint(1, 3)
            size = rng.randint(0, 15)
            caps = [rng.randint(0, 7) for _ in range(t)]
            limits = [min(size, c) // lot * lot for c in caps]
            eta, risk = rng.randint(1, 5), rng.randint(0, 5)
            target = min(size // lot * lot, sum(limits))

            def cost(q, eta=eta, risk=risk, size=size):
                return eta * sum(x * x for x in q) + risk * sum(
                    (size - done) ** 2 for done in itertools.accumulate(q)
                )

            best = min(
                cost(v)
                for v in itertools.product(*(range(0, c + 1, lot) for c in limits))
                if sum(v) == target
            )
            out = execution_schedule(size, t, eta, risk, lot, caps)
            self.assertEqual(out["objective"], best)
            self.assertEqual(sum(out["slices"]), target)
            self.assertEqual(sum(out["slices"]) + out["residual"], size)
            self.assertTrue(
                all(q % lot == 0 and 0 <= q <= c for q, c in zip(out["slices"], caps))
            )
            self.assertEqual(cost(out["slices"]), best)

    def test_bounds(self):
        for opts in [
            dict(periods=0),
            dict(periods=129),
            dict(quantity=True),
            dict(impact=0),
            dict(impact=float("nan")),
            dict(risk=-1),
            dict(lot=0),
            dict(caps=[2]),
            dict(volumes=[1, 1], participation=1.1),
            dict(participation=0.1),
            dict(volumes=[1, -1]),
            dict(caps=[True, 1]),
            dict(quantity=999999),
        ]:
            with self.assertRaises(ValueError):
                execution_schedule(**{"quantity": 12, "periods": 2, **opts})
