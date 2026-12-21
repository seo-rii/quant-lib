import math
import random
import unittest

from apthq.metrics import performance
from apthq.multiple import (
    adjust_pvalues,
    deflated_sharpe,
    probabilistic_sharpe,
    sharpe_inference,
)


class MultipleTests(unittest.TestCase):
    def test_family_adjustments(self):
        p = [0.01, 0.001, 0.04, 0.03, 0.08]
        examples = {
            "holm": ([0.04, 0.005, 0.09, 0.09, 0.09], 2),
            "bonferroni": ([0.05, 0.005, 0.20, 0.15, 0.40], 2),
            "bh": ([0.025, 0.005, 0.05, 0.05, 0.08], 4),
        }
        for method, (expected, count) in examples.items():
            result = adjust_pvalues(p, method)
            for actual, reference in zip(result["adjusted"], expected):
                self.assertAlmostEqual(actual, reference)
            self.assertEqual(result["discoveries"], count)
            self.assertEqual(result["rejected"], [x <= 0.05 for x in expected])
            self.assertEqual(result["tests"], len(p))

    def test_step_up_and_step_down(self):
        # Both raw p-values fail Bonferroni and Holm, but pass BH at rank two.
        self.assertEqual(adjust_pvalues([0.04, 0.04], "bh")["rejected"], [True, True])
        self.assertEqual(adjust_pvalues([0.04, 0.04])["rejected"], [False, False])
        for method in ("holm", "bonferroni", "bh"):
            self.assertEqual(adjust_pvalues([0.05], method)["rejected"], [True])
            self.assertEqual(adjust_pvalues([1, 0], method)["adjusted"], [1, 0])

    def test_reference_rank_definitions(self):
        rng = random.Random(123)
        for n in range(1, 50):
            p = sorted(rng.random() ** 3 for _ in range(n))
            holm = adjust_pvalues(p)["adjusted"]
            bh = adjust_pvalues(p, "bh")["adjusted"]
            for i in range(n):
                self.assertAlmostEqual(
                    holm[i], min(1, max(p[j] * (n - j) for j in range(i + 1)))
                )
                self.assertAlmostEqual(bh[i], min(p[j] * n / (j + 1) for j in range(i, n)))

    def test_reject_invalid_families(self):
        for args in (
            ([],),
            ([0.1, math.nan],),
            ([True],),
            ([1.01],),
            ([-0.01],),
            ([0], "x"),
            ([0], "bh", 0),
        ):
            with self.assertRaises(ValueError):
                adjust_pvalues(*args)


class SharpeTests(unittest.TestCase):
    changes = [0.01, -0.02, 0.04, -0.01, 0.02, 0.01]

    def test_sharpe_and_moments(self):
        sample = probabilistic_sharpe(self.changes, risk_free=0.0001)
        self.assertAlmostEqual(
            sample["sharpe"], performance(self.changes, risk_free=0.0001)["sharpe"]
        )
        self.assertAlmostEqual(sample["skewness"], 0.09977899652166562)
        self.assertAlmostEqual(sample["kurtosis"], 2.0502424210133725)
        binary = probabilistic_sharpe([0, 0.01, 0, 0.01])
        self.assertAlmostEqual(binary["kurtosis"], 1)
        self.assertAlmostEqual(binary["skewness"], 0)
        self.assertAlmostEqual(binary["standard_error"], 1 / math.sqrt(3))
        self.assertAlmostEqual(binary["psr"], 0.9331927987311419)
        self.assertAlmostEqual(binary["psr"] + binary["pvalue"], 1)

    def test_null_and_stable_tail(self):
        res = probabilistic_sharpe([-0.01, 0.01] * 6)
        self.assertAlmostEqual(res["psr"], 0.5)
        tail = probabilistic_sharpe([0, 0.01] * 100)
        self.assertGreater(tail["pvalue"], 0)
        self.assertLess(tail["pvalue"], 1e-30)

    def test_one_sided_track_record_at_low_confidence(self):
        changes = [0.01, -0.01, 0.02, -0.01]
        for confidence in (0.25, 0.5, 0.75):
            with self.subTest(confidence=confidence):
                result = sharpe_inference(changes, confidence=confidence)
                self.assertEqual(result["track_record_met"], result["psr"] >= confidence)
                if confidence <= 0.5:
                    self.assertEqual(result["min_track_record"], 1.0)
                else:
                    self.assertGreater(result["min_track_record"], len(changes))
        below = sharpe_inference(changes, benchmark=1, confidence=0.25)
        self.assertIsNone(below["min_track_record"])
        self.assertFalse(below["track_record_met"])

    def test_deflation_trial_scale(self):
        x = self.changes
        sr = performance(x)["sharpe"]
        # Symmetric three-point set has sample standard deviation 0.2.
        trial = deflated_sharpe(x, [sr - 0.4, sr - 0.2, sr])
        self.assertAlmostEqual(trial["trial_sd"], 0.2)
        self.assertAlmostEqual(trial["benchmark"], 0.2 * 0.8528044961506948)
        self.assertAlmostEqual(trial["dsr"], probabilistic_sharpe(x, trial["benchmark"])["psr"])
        self.assertLess(trial["dsr"], trial["psr_zero"])
        one = deflated_sharpe(x, [sr])
        self.assertEqual(one["dsr"], trial["psr_zero"])
        alt = deflated_sharpe(x, [sr - 0.4, sr - 0.2, sr], effective_trials=2)
        self.assertAlmostEqual(alt["benchmark"], 0.2 * 0.5197553442805939)
        self.assertGreater(alt["dsr"], trial["dsr"])

    def test_invalid_paths(self):
        for changes in ([0.1] * 20, [1, 2, 3], [-1.01, 0, 1, 2], [math.inf, 0, 1, 2]):
            with self.assertRaises(ValueError):
                probabilistic_sharpe(changes)
        for values, n in (([], None), ([0.1], 2), ([0.2], True), ([math.nan], 1)):
            with self.assertRaises(ValueError):
                deflated_sharpe(self.changes, values, n)
