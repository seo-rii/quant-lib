import json
import math
import unittest
from statistics import fmean

from apthq.backtest import replay
from apthq.pairs import (
    engle_granger,
    kalman_filter,
    kalman_smoother,
    pair_path,
    pair_weights,
    pairs_lab,
    synthetic_pair,
)


class PairTests(unittest.TestCase):
    def test_formation_and_simulated_null(self):
        sample = synthetic_pair("cointegrated", 120, 42)
        fit = engle_granger(**sample, simulations=99, seed=104)
        null = engle_granger(**synthetic_pair("independent", 120, 42), simulations=99, seed=104)
        self.assertAlmostEqual(fit["beta"], 1.35, delta=0.1)
        self.assertEqual(fit["critical_05"], null["critical_05"])
        self.assertEqual(fit["pvalue"], 0.01)
        self.assertGreater(null["pvalue"], 0.1)
        self.assertLess(fit["statistic"], fit["critical_05"])
        scaled = engle_granger([3 * v for v in sample["y"]], sample["x"], 99, 104)
        self.assertAlmostEqual(scaled["statistic"], fit["statistic"])
        self.assertAlmostEqual(scaled["intercept"], fit["intercept"] + math.log(3))

    def test_augmented_fit_rejects_dependent_lags_in_any_price_unit(self):
        # The centered residuals repeat every three bars, so
        # 3 e[t] = 2 Δe[t] + Δe[t-1] and the three regressors are dependent.
        x = [1, 2] * 12
        for unit in (1, 100, 1000):
            with self.subTest(unit=unit), self.assertRaisesRegex(ValueError, "degenerate"):
                engle_granger([unit, 1.02 * unit, 1.03 * unit] * 8, x, 99, lags=2)
        # The five-bar cycle also makes the level dependent on its four changes.
        with self.assertRaisesRegex(ValueError, "degenerate"):
            engle_granger([20, 21, 22, 23, 24] * 12, [1, 2, 3] * 20, 19, lags=4)

    def test_augmented_fit_preserves_full_rank_small_residuals(self):
        sample = synthetic_pair("cointegrated", 120, 42)
        x, y = sample["x"], sample["y"]
        fit = engle_granger(y, x, 19, lags=4)
        small = engle_granger([v**1e-6 for v in y], x, 19, lags=4)
        self.assertAlmostEqual(small["statistic"], fit["statistic"], places=6)
        self.assertEqual(small["pvalue"], fit["pvalue"])

    def test_residual_df_is_not_ols_slope_t(self):
        sample = synthetic_pair("independent", 64, 2)
        fit = engle_granger(**sample, simulations=39)
        residuals = [
            math.log(y) - fit["intercept"] - fit["beta"] * math.log(x)
            for y, x in zip(sample["y"], sample["x"])
        ]
        den = sum(x * x for x in residuals[:-1])
        phi = sum(x * y for x, y in zip(residuals, residuals[1:])) / den
        ss = sum((y - phi * x) ** 2 for x, y in zip(residuals, residuals[1:]))
        stat = (phi - 1) * math.sqrt(den * (len(residuals) - 2) / ss)
        self.assertAlmostEqual(fit["statistic"], stat)
        self.assertGreaterEqual(fit["pvalue"], 1 / 40)

    def test_targets_and_filter_are_prefix_causal(self):
        sample = synthetic_pair("break", 200, 19)
        shorter = {k: v[:120] for k, v in sample.items()}
        for method in ("ratio", "fixed", "rolling", "kalman"):
            full = pair_path(**sample, method=method)
            partial = pair_path(**shorter, method=method)
            self.assertEqual(partial["targets"], full["targets"][:120])
            self.assertEqual(partial["rows"], full["rows"][:60])
            self.assertEqual(full["targets"][:60], [[0.0, 0.0]] * 60)
            for a, b in full["targets"]:
                self.assertLessEqual(abs(a) + abs(b), 1 + 1e-12)
        a = kalman_filter(**sample)
        b = kalman_filter(**shorter)
        self.assertEqual(a[:60], b)
        self.assertEqual(a[1]["beta"], a[0]["filtered_beta"])
        self.assertEqual(a[0]["beta"], pair_path(**sample)["rows"][0]["beta"])

    def test_rolling_fit_excludes_current_observation(self):
        sample = synthetic_pair("cointegrated", 180, 18)
        rows = pair_path(**sample, window=30, method="rolling")["rows"]
        t = 110
        lagged = engle_granger(sample["y"][t - 30 : t], sample["x"][t - 30 : t], 19)
        self.assertAlmostEqual(rows[t - 60]["beta"], lagged["beta"])
        self.assertAlmostEqual(rows[t - 60]["intercept"], lagged["intercept"])
        sample["y"][t] *= 4
        new = pair_path(**sample, window=30, method="rolling")["rows"]
        self.assertEqual(rows[t - 60]["beta"], new[t - 60]["beta"])
        self.assertNotEqual(rows[t - 60]["z"], new[t - 60]["z"])

    def test_rts_offline_only_and_zero_process_static_limit(self):
        sample = synthetic_pair("break", 180, 32)
        shorter = {k: v[:90] for k, v in sample.items()}
        filtered = kalman_filter(**sample)
        smooth = kalman_smoother(**sample)
        self.assertEqual(smooth[-1]["smoothed_beta"], filtered[-1]["filtered_beta"])
        self.assertNotAlmostEqual(
            smooth[29]["smoothed_beta"], kalman_smoother(**shorter)[-1]["smoothed_beta"]
        )
        static = kalman_smoother(**sample, process_variance=0)
        x, y = [list(map(math.log, sample[k])) for k in ("x", "y")]
        slope = sum((a - fmean(x)) * (b - fmean(y)) for a, b in zip(x, y)) / sum(
            (a - fmean(x)) ** 2 for a in x
        )
        for row in static:
            self.assertAlmostEqual(row["smoothed_beta"], slope)
        with self.assertRaises(ValueError):
            pair_path(**sample, method="smoother")

    def test_break_and_same_cost_replay(self):
        options = {
            "lag": 2,
            "fee_bps": 3.0,
            "slippage_bps": 2,
            "borrow_bps": 0.5,
            "adv": [4, 6],
            "impact_bps_at_adv": 10,
        }
        sample = synthetic_pair("break", 300, 42)
        lab = pairs_lab(**sample, formation=120, simulations=39, options=options)
        steady = pairs_lab(
            **synthetic_pair("cointegrated", 300, 42),
            formation=120,
            simulations=39,
            options=options,
        )
        self.assertEqual(lab["engle_granger"], steady["engle_granger"])
        self.assertGreater(
            lab["methods"]["fixed"]["max_abs_z"], steady["methods"]["fixed"]["max_abs_z"] * 2
        )
        for method, row in lab["methods"].items():
            path = pair_path(**sample, formation=120, method=method)
            holdout = list(zip(sample["y"][120:], sample["x"][120:]))
            direct = replay(holdout, path["targets"][120:], **options)
            self.assertEqual(direct["stats"], row["stats"])
            self.assertEqual(direct["weights"][:2], [[0.0, 0.0]] * 2)
        json.dumps(lab, allow_nan=False)

    def test_currency_and_quantity_conversion(self):
        self.assertEqual(pair_weights(2), [1 / 3, -2 / 3])
        self.assertEqual(pair_weights(2, mode="levels", price_y=200, price_x=100), [0.5, -0.5])
        self.assertEqual(pair_weights(3, mode="equal_dollars", side=-1), [-0.5, 0.5])
        self.assertEqual(pair_weights(-2, mode="returns"), [1 / 3, 2 / 3])
        self.assertEqual(pair_weights(5, side=0), [0, 0])

    def test_input_contracts(self):
        data = synthetic_pair(n=120)
        for kwargs in (
            {"formation": 8},
            {"lag": 0},
            {"simulations": 10},
            {"exit": 3},
            {"process_variance": -1},
            {"observation_variance": 0},
        ):
            if "lag" in kwargs:
                kwargs = {"options": kwargs}
            with self.assertRaises(ValueError):
                pairs_lab(**data, **kwargs)
        for xs, ys in (
            ([1] * 20, [1] * 20),
            (list(range(20)), [2] * 20),
            (data["x"], data["x"]),
            (data["y"], data["x"][:-1]),
        ):
            with self.assertRaises(ValueError):
                engle_granger(ys, xs)
        with self.assertRaises(ValueError):
            pair_weights(2, mode="levels")
        with self.assertRaises(ValueError):
            pair_path(**data, method="rolling", window=61)
