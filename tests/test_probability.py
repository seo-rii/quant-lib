import unittest

from apthq.probability import bayes, beta_predictive, game_edge


class ProbabilityTests(unittest.TestCase):
    def test_log_update(self):
        self.assertAlmostEqual(bayes([2, 1], [[0.1, 0.4]])[0], 1 / 3)
        self.assertEqual(bayes([1, 1], [[0.01, 0.01]] * 500), [0.5, 0.5])
        with self.assertRaises(ValueError):
            bayes([1, 0], [[0, 1]])
        with self.assertRaises(ValueError):
            bayes([1, 1], [[1.1, 0.1]])

    def test_beta_binomial(self):
        self.assertEqual(beta_predictive(0, 0, 0)["pmf"], [1.0])
        for p in beta_predictive(0, 0, 20)["pmf"]:
            self.assertAlmostEqual(p, 1 / 21)
        post = beta_predictive(7, 1, 2000)
        self.assertAlmostEqual(sum(post["pmf"]), 1)
        self.assertAlmostEqual(sum(k * p for k, p in enumerate(post["pmf"])), 1600)
        with self.assertRaises(ValueError):
            beta_predictive(-1, 0)

    def test_conditional_edge(self):
        result = game_edge([90, 110], [1, 1], [0.9, 0.1], 98, samples=20000)
        self.assertAlmostEqual(result["conditional_fair"], 92)
        self.assertAlmostEqual(result["edge_per_attempt"], -3)
        self.assertAlmostEqual(result["fair"], 100)
        self.assertLess(abs(result["simulation"] + 3), 5 * result["standard_error"])
        self.assertIsNone(game_edge([1], [1], [0], 1)["edge_per_fill"])
        self.assertEqual(game_edge([1], [1], [1], 3, "sell", 0.5)["simulation"], 1.5)
