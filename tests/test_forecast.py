import unittest

from apthq import forecast as f
from apthq.autoreg import arima_test


def forecasts():
    return [
        dict(
            asset="A",
            decision=t,
            horizon=1,
            target_end=t + 1,
            available_at=t + 1,
            actual=0,
            prediction=1,
            reference=2,
            fold=1,
            fit_id="f1",
            candidate_id="A",
        )
        for t in range(4)
    ]


class ForecastTests(unittest.TestCase):
    def test_loss_clock(self):
        data = forecasts()
        data[1]["available_at"] = 7
        data[2]["prediction"] = 3
        r = f.loss_table(data, 3, lags=1)
        self.assertEqual(r["differences"], [3, None, -5, None])
        self.assertEqual(r["hac"]["mean"], -1)
        self.assertEqual(r["hac"]["excluded"], 2)
        self.assertIsNone(r["rows"][1]["actual"])
        self.assertEqual(r["rows"][1]["status"], "pending")
        self.assertEqual(r["hac"]["se"], 8**0.5)
        self.assertEqual(r["rows"][0]["fit_id"], "f1")

    def test_asset_pairing(self):
        data = forecasts()
        data.extend([dict(row, asset="B", prediction=2, weight=3) for row in data])
        self.assertEqual(f.loss_table(data, 5)["differences"], [0.75] * 4)
        with self.assertRaises(ValueError):
            f.loss_table(data + data[:1], 5)
        with self.assertRaises(ValueError):
            f.loss_table([dict(data[0], reference_end=3)], 5)
        with self.assertRaises(ValueError):
            f.loss_table([dict(data[0], available_at=0)], 5)
        with self.assertRaises(ValueError):
            f.loss_table(data, 5, metric="log", clip=0)

    def test_forecast_families(self):
        row = dict(forecasts()[0], reference=0.5, prediction=0)
        for metric in ("brier", "log", "qlike", "absolute"):
            r = f.loss_table([row], 1, metric=metric)
            self.assertGreater(r["differences"][0], 0)
        with self.assertRaises(ValueError):
            f.loss_table([dict(row, prediction=-0.1)], 1, metric="brier")
        with self.assertRaises(ValueError):
            f.loss_table([dict(row, prediction=-1)], 1, metric="qlike")

    def test_interval(self):
        self.assertEqual(f.interval_score(1, 0, 2, 0.1), 2)
        self.assertEqual(f.interval_score(3, 0, 2, 0.1), 22)
        self.assertGreater(f.interval_score(1, -100, 100, 0.1), f.interval_score(1, 0, 2, 0.1))
        r = arima_test(
            [4, 1, 3, 7, 6, 8, 12, 1, 5, 80, 100], 6, p=0, d=1, horizon=2, details=True
        )
        self.assertEqual(len(r["losses"]["rows"]), 4)
        self.assertEqual(r["losses"]["rows"][0]["target_end"], 7)
        self.assertIn("interval_score", r["scores"]["arima"])
        self.assertIn("empirical", r["interval_baselines"])

    def test_autocorrelation(self):
        self.assertAlmostEqual(f.sum_sharpe([1, 2, 3, 4], 2)["variance"], 3.125)
        self.assertIsNone(f.sum_sharpe([1, 1, 1], 1)["sharpe"])
        with self.assertRaises(ValueError):
            f.sum_sharpe([1, 2], 3)

    def test_resampling(self):
        x = [1, 2, 3, 2, 1, -1, 2, 0]
        d = [[a, -a, 0] for a in x]
        ix = f.block_indices(8, 2, 99, seed=3)
        p = f.spa(d, indices=ix)
        self.assertEqual(p["constant"], [2])
        self.assertEqual(p["pvalue"], f.spa([row[::-1] for row in d], indices=ix)["pvalue"])
        self.assertEqual(f.paired_sharpe(x, x, indices=ix)["difference"], 0)
        self.assertEqual(f.paired_sharpe(x, x, indices=ix)["interval"], [0, 0])
        self.assertEqual(f.mcs([[a, a] for a in x], indices=ix)["survivors"], [0, 1])
        r = f.mcs([[a, a + 100 + (i % 2)] for i, a in enumerate(x)], indices=ix)
        self.assertEqual(r["survivors"], [0])
        with self.assertRaises(ValueError):
            f.spa(d, indices=[[9] * 8] * 40)
        with self.assertRaises(ValueError):
            f.spa([[1.0]] * 8, indices=ix)

    def test_sequential(self):
        a = f.bounded_sequence([0.1] * 50, -1, 1)
        self.assertTrue(all(x["lower"] <= 0.1 <= x["upper"] for x in a))
        with self.assertRaises(ValueError):
            f.bounded_sequence([2], -1, 1)
        r = f.adaptive_intervals([0] * 4, [100, 0, 0, 0], [5, 2, 3, 4], list(range(1, 21)))
        s = f.adaptive_intervals([0] * 4, [0, 0, 0, 0], [5, 2, 3, 4], list(range(1, 21)))
        self.assertEqual(r["bounds"], s["bounds"])
        self.assertEqual(r["reveal_order"], [1, 2, 3])
