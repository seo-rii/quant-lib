import json
import tempfile
import unittest
from pathlib import Path

from apthq.history import history, logged_call


class ManifestTests(unittest.TestCase):
    def test_nested_defaults_and_followup(self):
        params = {
            "prices": [2, 3, 2, 4, 3, 2],
            "options": {"fee_bps": 3, "buy_fee_bps": 0},
            "candidates": [{"name": "momentum"}, {"name": "momentum", "window": 20}],
        }
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "history.jsonl"
            m = {"candidate_family_id": "c", "holdout_id": "x", "trial_id": "t1"}
            logged_call(p, "compare", params, manifest=m, timestamps=[1, 2, 3, 4, 5, 6])
            with self.assertRaises(ValueError):
                logged_call(p, "compare", params, manifest=m)
            logged_call(
                p,
                "compare",
                params,
                manifest=dict(m, parent_trial_id="t1", trial_id="t2"),
                timestamps=[2, 3, 4, 5, 6, 7],
            )
            a, b = [json.loads(row)["record"] for row in p.read_text().splitlines()]
            self.assertEqual(b["holdout_role"], "development")
            self.assertEqual(b["previous_views"], 1)
            self.assertEqual(b["last_view"], a["trial_id"])
            self.assertNotEqual(a["timestamps_sha256"], b["timestamps_sha256"])
            self.assertEqual(a["effective"]["options"]["sell_fee_bps"], 3)
            self.assertEqual(a["effective"]["options"]["buy_fee_bps"], 0)
            self.assertEqual(a["effective"]["candidates"][1]["duplicate_of"], 0)
            self.assertEqual(a["output_sha256"], b["output_sha256"])
            self.assertEqual(history(p)["count"], 2)
            with self.assertRaises(ValueError):
                logged_call(p, "compare", params, manifest={"parent_trial_id": "missing"})

    def test_cli_example(self):
        from apthq.tools import read_dataset

        data = read_dataset("examples/market.csv")
        m = json.loads(Path("examples/manifest.json").read_text())
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "history.jsonl"
            logged_call(
                p,
                "audit",
                dict(prices="@close", train=120, samples=1),
                data["columns"],
                m,
                data["timestamps"],
            )
            entry = json.loads(p.read_text())["record"]
            self.assertEqual(entry["effective"]["seed"], 42)
            self.assertEqual(entry["dataset"]["revision"], "market-v1")
            self.assertEqual(entry["result"]["holdout"]["start"], 120)
            self.assertEqual(len(entry["effective"]["candidates"]), 6)
