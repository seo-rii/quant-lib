import math
import unittest
from fractions import Fraction

from apthq.stopping import bayesian_stopping, calibration, optimal_stopping


class StoppingTests(unittest.TestCase):
    def test_bellman_values_and_policy(self):
        rewards = [[1, 4], [3, 0], [0, 8]]
        result = optimal_stopping(rewards, [[0.5, 0.5], [1, 0]], cost=1)
        self.assertEqual(result["values"], [[1, 4], [3, 0], [0, 8]])
        self.assertEqual(result["actions"][1], ["stop", "stop"])
        self.assertEqual(result["continuation"], [[0.5, 2], [3, -1], [None, None]])
        self.assertEqual(result["values"][-1], rewards[-1])
        self.assertIsNot(result["values"][-1], rewards[-1])

    def test_delayed_reward_and_discount(self):
        result = optimal_stopping([[0], [1], [16]], [[1]], cost=1, discount=0.5)
        self.assertEqual(result["values"], [[2.5], [7], [16]])
        self.assertEqual(result["actions"], [["continue"], ["continue"], ["stop"]])
        terminal = optimal_stopping([[-2]], [[1]])
        self.assertEqual(terminal["values"], [[-2]])

    def test_informative_draw(self):
        self.assertEqual(bayesian_stopping(1)["action"], "stop")
        r = bayesian_stopping(2)
        self.assertEqual(r["action"], "continue")
        self.assertEqual(r["thresholds"], [0, 1])
        self.assertAlmostEqual(r["value"], 1 / 12)
        self.assertEqual(r["myopic"], 0)
        self.assertIsNone(bayesian_stopping(0)["continuation"])
        self.assertEqual(bayesian_stopping(3, cost=2)["thresholds"], [None] * 3)

    def test_policy_against_exact_path_enumeration(self):
        def solve(n, a, b):
            if not n:
                return 0
            p = Fraction(a, a + b)
            discount = Fraction(3, 4)
            return max(
                0,
                p * (2 + discount * solve(n - 1, a + 1, b))
                + (1 - p) * (-1 + discount * solve(n - 1, a, b + 1))
                - Fraction(1, 4),
            )

        r = bayesian_stopping(6, 2, 3, win=2, loss=-1, cost=0.25, discount=0.75)
        self.assertAlmostEqual(r["value"], float(solve(6, 2, 3)))
        for t, threshold in enumerate(r["thresholds"]):
            for k in range(t + 1):
                self.assertEqual(
                    threshold is not None and k >= threshold, solve(6 - t, 2 + k, 3 + t - k) > 0
                )

    def test_invalid_stopping_inputs(self):
        for rewards, transition in [
            ([], [[1]]),
            ([[1]] * 513, [[1]]),
            ([[1, 2]], [[1]]),
            ([[1]], [[0.8]]),
            ([[1, 2]], [[1, 0], [-1, 2]]),
            ([[1]], [[float("nan")]]),
        ]:
            with self.assertRaises(ValueError):
                optimal_stopping(rewards, transition)
        for args in (
            {"horizon": 513},
            {"horizon": -1},
            {"horizon": True},
            {"horizon": 1, "beta": 0},
            {"horizon": 1, "loss": 2},
            {"horizon": 1, "discount": 1.1},
            {"horizon": 1, "cost": -1},
        ):
            with self.assertRaises(ValueError):
                bayesian_stopping(**args)


class CalibrationTests(unittest.TestCase):
    def test_binary_scores_and_ece(self):
        r = calibration([0.25, 0.5, 0.75, 1], [0, 1, 0, 1], bins=2)
        self.assertEqual([row["count"] for row in r["bins"]], [1, 3])
        self.assertEqual(r["brier"], (0.25**2 + 0.5**2 + 0.75**2) / 4)
        self.assertAlmostEqual(r["log_loss"], -math.log(0.75 * 0.5 * 0.25) / 4)
        self.assertAlmostEqual(r["ece"], 0.125)
        self.assertEqual(r["base_rate"], 0.5)
        self.assertEqual(r["mean_probability"], 0.625)

    def test_clipping_and_bin_boundaries(self):
        result = calibration([0, 1], [1, 0], epsilon=1e-20)
        self.assertAlmostEqual(result["log_loss"], -math.log(1e-20))
        self.assertEqual(result["brier"], 1)
        self.assertEqual(result["ece"], 1)
        self.assertEqual(calibration([0.29], [0], bins=100)["bins"][0]["index"], 29)

    def test_reject_invalid_vectors(self):
        for p, y in (
            ([], []),
            ([0.1], [True]),
            ([0.0], [1, 0]),
            ([-0.1], [0]),
            ([1.2], [1]),
            ([float("nan")], [1]),
            ([0.2], [2]),
        ):
            with self.assertRaises(ValueError):
                calibration(p, y)
        with self.assertRaises(ValueError):
            calibration([0.3], [1], bins=101)
