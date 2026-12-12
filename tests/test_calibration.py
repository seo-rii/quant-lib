"""Temporal calibration, delayed labels and fixed-stake counterfactuals."""

import json
import math
import unittest

from apthq.probability import probability_validation


class ProbabilityValidationTests(unittest.TestCase):
    def setUp(self):
        self.probs = [0.1, 0.9, 0.2, 0.3, 0.5, 1.0, 0.8, 0.9]
        self.labels = [0, 1, 0, 0, 1, 1, 1, 0]

    def run_split(self, **options):
        return probability_validation(
            self.probs, self.labels, train=2, calibrate=4, bins=2, **options
        )

    def test_independent_stages_and_test_scores(self):
        out = self.run_split()
        bounds = [(out[s]["start"], out[s]["end"]) for s in ("train", "calibration", "test")]
        self.assertEqual(bounds, [(0, 2), (2, 6), (6, 8)])
        self.assertEqual(out["train"]["smoothed_rate"], 0.5)
        low, high = out["calibration"]["mapping"]
        self.assertEqual((low["count"], high["count"]), (2, 2))
        self.assertEqual((low["probability"], high["probability"]), (0.25, 0.75))
        raw, adjusted = out["test"]["raw"], out["test"]["calibrated"]
        self.assertAlmostEqual(raw["brier"], (0.2**2 + 0.9**2) / 2)
        self.assertAlmostEqual(adjusted["brier"], (0.25**2 + 0.75**2) / 2)
        self.assertAlmostEqual(adjusted["log_loss"], -math.log(0.75 * 0.25) / 2)
        self.assertAlmostEqual(adjusted["brier_iid_se"], 0.25)
        self.assertAlmostEqual(adjusted["log_loss_iid_se"], math.log(3) / 2)
        self.assertEqual(adjusted["bins"][0]["frequency"], 0.5)
        lo, hi = adjusted["bins"][0]["frequency_interval95"]
        self.assertAlmostEqual(lo, 0.09453120573423)
        self.assertAlmostEqual(hi, 1 - lo)
        self.assertEqual(adjusted["count"], 2)

    def test_late_labels_never_change_earlier_fits(self):
        # Labels 1 and 5 arrive just after the train and calibration cutoffs.
        times = [1, 3, 3, 4, 5, 7, 7, 12]
        early = self.run_split(available_at=times)
        self.assertEqual(early["train"]["count"], 1)
        self.assertAlmostEqual(early["train"]["smoothed_rate"], 1 / 3)
        self.assertEqual(early["calibration"]["pending"], 1)
        self.assertEqual(early["test"]["pending"], 1)
        self.assertEqual(early["test"]["count"], 1)
        self.assertIsNone(early["test"]["raw"]["brier_iid_se"])
        self.labels[1] = self.labels[5] = 0
        self.labels[7] = 1
        self.assertEqual(early, self.run_split(available_at=times))
        late = self.run_split(available_at=times, as_of=12)
        self.assertEqual(late["train"], early["train"])
        self.assertEqual(late["calibration"], early["calibration"])
        self.assertEqual(late["test"]["count"], 2)

    def test_earlier_cutoff_and_missing_test_labels(self):
        before = self.run_split(as_of=6)
        self.assertEqual(before["test"]["count"], 0)
        self.assertEqual(before["test"]["pending"], 0)
        self.assertIsNone(before["test"]["calibrated"]["brier"])
        self.labels[6] = None
        self.assertEqual(self.run_split(as_of=7)["test"]["pending"], 1)
        out = self.run_split(available_at=[1, 2, 3, 4, 5, 6, 7, None])
        self.assertEqual(out["test"]["count"], 0)
        self.assertEqual(out["test"]["pending"], 2)
        self.assertIsNone(out["test"]["sizing"]["guarded"]["mean_net_pnl"])
        json.dumps(out, allow_nan=False)

    def test_test_outcomes_do_not_change_policies(self):
        first = self.run_split(threshold=0.73)
        self.labels[6:] = [0, 0]
        second = self.run_split(threshold=0.73)
        self.assertEqual(first["calibration"], second["calibration"])
        self.assertEqual(first["frozen"], second["frozen"])
        for name, s in first["test"]["sizing"].items():
            self.assertEqual(s["mean_stake"], second["test"]["sizing"][name]["mean_stake"])
        self.assertNotEqual(first["test"]["raw"]["brier"], second["test"]["raw"]["brier"])

    def test_regime_groups_include_pending_without_refitting(self):
        regime = ["train"] * 6 + ["quiet", "volatile"]
        out = self.run_split(regimes=regime, available_at=[1, 2, 3, 4, 5, 6, 7, 10])
        self.assertEqual(set(out["regimes"]), {"quiet", "volatile"})
        self.assertEqual(out["regimes"]["quiet"]["calibrated"]["mean_probability"], 0.75)
        self.assertEqual(out["regimes"]["volatile"]["pending"], 1)
        self.assertIsNone(out["regimes"]["volatile"]["calibrated"]["log_loss"])
        both = self.run_split(regimes=regime)
        self.assertEqual(both["regimes"]["quiet"]["raw"]["base_rate"], 1)
        self.assertEqual(both["regimes"]["volatile"]["raw"]["base_rate"], 0)

    def test_common_cost_and_sparse_abstention(self):
        policies = self.run_split(cost_bps=100)["test"]["sizing"]
        point = policies["calibrated_kelly"]
        self.assertEqual(point["trades"], 2)
        self.assertEqual(point["mean_stake"], 0.25)
        self.assertAlmostEqual(point["total_cost"], 0.005)
        self.assertAlmostEqual(point["net_pnl"], -0.005)
        self.assertAlmostEqual(point["mean_log_growth"], math.log(1.2475 * 0.7475) / 2)
        self.assertAlmostEqual(policies["fractional"]["net_pnl"], -0.0025)
        self.assertEqual(policies["no_trade"]["net_pnl"], 0)
        self.assertEqual(policies["guarded"]["abstained"], 2)
        self.assertEqual(
            self.run_split(threshold=0.8)["test"]["sizing"]["calibrated_kelly"]["trades"], 0
        )

    def test_cost_adjusted_interior_optimum(self):
        self.probs[6:] = [0.6, 0.6]
        stake = self.run_split(cost_bps=1000)["test"]["sizing"]["raw_kelly"]["mean_stake"]
        self.assertAlmostEqual(stake, 0.6 / 1.1 - 0.4 / 0.9)
        self.assertAlmostEqual(0.6 * 0.9 / (1 + 0.9 * stake) - 0.4 * 1.1 / (1 - 1.1 * stake), 0)
        self.assertEqual(
            self.run_split(cost_bps=3000)["test"]["sizing"]["raw_kelly"]["trades"], 0
        )

    def test_guarded_lower_bound_decreases_size(self):
        result = probability_validation(
            [0.75] * 105,
            [0, 1] + [1] * 80 + [0] * 20 + [1, 1, 0],
            2,
            100,
            bins=2,
            cap=0.9,
            fraction=0.5,
        )
        mapping = result["calibration"]["mapping"]
        self.assertIsNone(mapping[0]["frequency_interval95"])
        self.assertEqual(mapping[0]["probability"], 0.5)
        lower = mapping[1]["frequency_interval95"][0]
        stakes = result["test"]["sizing"]
        self.assertAlmostEqual(stakes["guarded"]["mean_stake"], 0.5 * (2 * lower - 1))
        self.assertGreater(stakes["guarded"]["mean_stake"], 0)
        self.assertLess(stakes["guarded"]["mean_stake"], stakes["fractional"]["mean_stake"])

    def test_failure_modes(self):
        for params in [
            {"train": True},
            {"train": 0},
            {"calibrate": 0},
            {"train": 6},
            {"bins": 51},
            {"threshold": -0.2},
            {"threshold": math.nan},
            {"as_of": 5},
            {"fraction": 1.1},
            {"regimes": ["bad"]},
            {"available_at": [0] * 8},
            {"available_at": [1] * 7},
            {"available_at": [None] * 8},
            {"cap": 1},
            {"min_count": 0},
            {"payoff": 0},
            {"cost_bps": -1},
            {"cost_bps": 10000},
            {"cap": 0.9, "cost_bps": 2000},
        ]:
            with self.subTest(params=params), self.assertRaises(ValueError):
                probability_validation(
                    self.probs, self.labels, **{"train": 2, "calibrate": 4, **params}
                )
        for p, y in [
            ([0.5] * 50001, [0] * 50001),
            ([0.1, 0.5, 2], [0, 1, 0]),
            ([0.1, 0.5, 0.9], [0, False, 0]),
            ([0.1, 0.5, 0.9], [0, None, 0]),
            ([0.1, 0.5, 0.9], [0, 1]),
        ]:
            with self.assertRaises(ValueError):
                probability_validation(p, y, 1, 1)
