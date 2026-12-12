"""Roundoff alone must never open a new factor sleeve."""

import math
import unittest

from apthq.alpha import factor_experiment, factor_weights
from apthq.inference import neutralize


class ResidualTests(unittest.TestCase):
    def test_exactly_explained_style_has_no_cost(self):
        scores = [1, 2, 3]
        styles = [[x] for x in scores]
        self.assertEqual(neutralize(scores, styles=styles), [0.0] * 3)
        out = factor_experiment(
            [[100] * 3] * 3, [scores] * 3, styles=[styles] * 3, options={"lag": 0, "fee_bps": 2}
        )
        self.assertEqual(out["latest_target"], [0.0] * 3)
        self.assertEqual(out["mean_gross"], 0)
        for key in ("trading_cost", "total_return", "turnover"):
            self.assertEqual(out["stats"][key], 0)
        diag = out["neutralization"]
        self.assertEqual(diag["counts"], {"explained": 3})
        self.assertLessEqual(diag["latest"]["residual_norm"], diag["latest"]["tolerance"])

    def test_near_equal_missing_and_constant_rows(self):
        matrix = [[0.3, 0.1 + 0.2, None], [None] * 3, [5, 5, None]]
        self.assertEqual(factor_weights(matrix), [[0.0] * 3] * 3)
        reported = factor_weights(matrix, long_only=True, details=True)
        self.assertEqual(reported["weights"], [[0.0] * 3] * 3)
        self.assertEqual(
            [r["status"] for r in reported["diagnostics"]], ["flat", "missing", "flat"]
        )
        self.assertEqual(neutralize([None, 0.1 + 0.2, 0.3]), [None, 0.0, 0.0])

    def test_genuine_tiny_scores_and_near_fit_scale_together(self):
        for scale in (1e-200, 1e-20, 1.0, 1e100):
            with self.subTest(scale=scale):
                vals = [scale * x for x in (1.0, 2.0, 3.0)]
                w = factor_weights([vals])[0]
                self.assertAlmostEqual(w[0], -0.5)
                self.assertAlmostEqual(w[2], 0.5)
                noisy = [vals[0], vals[1] + scale * 1e-14, vals[2]]
                diag = neutralize(noisy, styles=[[x] for x in vals], details=True)
                self.assertEqual(diag["status"], "explained")
                self.assertGreater(diag["original_norm"], diag["tolerance"])
                noisy[1] += scale * 1e-6
                live = neutralize(noisy, styles=[[x] for x in vals], details=True)
                self.assertEqual(live["status"], "ok")
                self.assertGreater(live["residual_norm"], live["tolerance"])

    def test_group_anchor_handles_large_shift_permutation_and_mask(self):
        x = [2, 5, 9, 6, 3, 11, None]
        g = ["a", "b", "a", "a", "b", "b", "a"]
        style = [1, 3, 2, 6, 2, 7, None]
        ref = neutralize(x, g, [[s] for s in style])
        for order in ([0, 1, 2, 3, 4, 5, 6], [6, 2, 5, 4, 3, 1, 0]):
            shifted = [None if x[i] is None else x[i] + 1e14 for i in order]
            design = [[None if style[i] is None else style[i] - 1e14] for i in order]
            res = neutralize(shifted, [g[i] for i in order], design)
            self.assertIsNone(res[order.index(6)])
            for j in range(6):
                self.assertAlmostEqual(res[order.index(j)], ref[j], places=10)
            weights = factor_weights([res])[0]
            for group in ("a", "b"):
                self.assertAlmostEqual(
                    math.fsum(w for w, i in zip(weights, order) if g[i] == group), 0
                )
            self.assertAlmostEqual(
                math.fsum(w * (style[i] or 0) for i, w in zip(order, weights)), 0
            )

    def test_previous_sleeve_runs_off_without_renewal(self):
        s = [[1], [2], [3]]
        px = [[100.0] * 3] * 3
        scores = [[1, 0, 1], [1, 2, 3], [1, 2, 3]]
        first = factor_experiment(px[:2], scores[:2], holding=2, styles=[s] * 2)
        self.assertEqual(first["neutralization"]["latest_sleeve"], [0.0] * 3)
        self.assertAlmostEqual(sum(map(abs, first["latest_target"])), 0.5)
        last = factor_experiment(px, scores, holding=2, styles=[s] * 3)
        self.assertEqual(last["latest_target"], [0.0] * 3)
