"""Cross-module checks for the public tool and standalone interfaces."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apthq.bundle import bundle
from apthq.history import logged_call
from apthq.tools import call

CASES = json.loads((Path(__file__).resolve().parents[1] / "examples/calls.json").read_text())


class MethodInterfaces(unittest.TestCase):
    def test_missing_values_have_explicit_semantics(self):
        row = dict(symbol="A", available_at=1, event_time=1, value=8)
        missing = dict(row, value=None, available_at=2, reason="halt")
        self.assertEqual(call("as_of", {"records": [row, missing], "decision_time": 2}), {})
        h = call("hac_mean", {"values": [1, None, 3], "benchmark": [0, 1, 1], "lags": 1})
        self.assertEqual((h["mean"], h["excluded"], h["nobs"]), (1.5, 1, 2))
        self.assertEqual(
            call("neutralize", {"scores": [1, None, 3]})["residuals"], [-1, None, 1]
        )
        bid = call("post_only_quote", dict(CASES["post_only_quote"], ask=None))
        self.assertEqual((bid["bid_units"], bid["ask_units"]), (1, 0))
        with self.assertRaises(ValueError):
            call("hac_mean", {"values": [1, False, 3]})
        with self.assertRaises(ValueError):
            call("calibration", {"probabilities": [0.2, 0.3], "outcomes": [0, None]})

    def test_factor_dates_and_csv_scores(self):
        args = dict(
            prices=[[1, 1, 1], [2, 2, 2], [3, 4, 5], [3, 4, 6]],
            scores=[[1, None, 3]] * 4,
            details=True,
            dates=list("abcd"),
            horizons=[1],
            hac_lags=1,
            quantiles=2,
        )
        result = call("factor_report", args)["horizons"]["1"]
        self.assertEqual([x["date"] for x in result["observations"]], list("ab"))
        self.assertEqual(result["hac"]["nobs"], 2)
        self.assertEqual(result["observations"][0]["assets"], 2)
        via_csv = call(
            "factor_report", dict(args, scores="@a,b,c"), dict(a=[1] * 4, b=[2] * 4, c=[3] * 4)
        )
        self.assertEqual(via_csv["missing_scores"], 0)

    def test_pending_label_pair(self):
        cfg = dict(CASES["learning_test"])
        cfg["labels"] = cfg["labels"][:-1] + [None]
        with self.assertRaises(ValueError):
            call("learning_test", cfg)
        cfg["label_available_at"] = cfg["label_available_at"][:-1] + [None]
        self.assertEqual(call("learning_test", cfg)["scores"]["pending"], 1)

    def test_resolved_matrix_has_one_fingerprint(self):
        cfg = dict(train=3, test=2, methods=["equal"])
        columns = {
            "a": [100, 101, 102, 100, 104, 105, 102],
            "b": [99, 97, 100, 101, 99, 104, 101],
        }
        prices = [list(row) for row in zip(*columns.values())]
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "check.jsonl"
            for arg in ("@a,b", prices):
                logged_call(dest, "compare_allocations", dict(cfg, prices=arg), columns)
            left, right = [json.loads(line)["record"] for line in dest.read_text().splitlines()]
            self.assertEqual(left["inputs"], right["inputs"])
            self.assertEqual(left["output_sha256"], right["output_sha256"])
            self.assertNotEqual(left["request_sha256"], right["request_sha256"])

    def test_pending_outcomes_are_fingerprinted(self):
        cfg = dict(CASES["probability_validation"])
        cfg["outcomes"] = cfg["outcomes"][:-1] + [None]
        with tempfile.TemporaryDirectory() as temp:
            dest = Path(temp) / "check.jsonl"
            result = logged_call(dest, "probability_validation", cfg)
            entry = json.loads(dest.read_text())["record"]
            self.assertEqual(result["test"]["pending"], 1)
            self.assertEqual(entry["effective"]["as_of"], len(cfg["outcomes"]))
            self.assertNotIn("outcomes", entry["effective"])
            self.assertIn("outcomes", entry["inputs"])

    def test_independent_multi_module_bundle(self):
        source = """from apthq.ledger import OrderLedger
from apthq.learning import fit, predict
from apthq.inference import hac_mean
from apthq.data import as_of
from apthq.allocation import allocation_report
from apthq.pricing import iv_diagnostics
from apthq.options import crr_price
from apthq.slicing import execution_schedule
import json
ledger = OrderLedger(120)
ledger.apply(dict(type="submit", order_id="o", symbol="A", side="buy", limit=10, quantity=2))
restored = OrderLedger.restore(json.loads(json.dumps(ledger.snapshot())))
assert restored.summary() == ledger.summary()
print(json.dumps([
    predict([1],fit([[0],[1],[2]],[1,2,3])),
    hac_mean([3,4,5],1),
    as_of([dict(symbol="A",event_time=1,available_at=2,value=3)],2),
    allocation_report([[11,10],[10,11],[9,12],[11,11]],method="hrp"),
    iv_diagnostics(price=10.45,spot=100,strike=100,years=1,rate=0.05),
    crr_price(spot=100,strike=100,years=1,rate=0.05,vol=0.2,steps=32),
    execution_schedule(quantity=10,periods=3,risk=0.1),
],sort_keys=True,allow_nan=False))
"""
        with tempfile.TemporaryDirectory() as temp:
            src, dest = Path(temp) / "entry.py", Path(temp) / "standalone.py"
            src.write_text(source)
            bundle(src, dest)
            expected = subprocess.check_output(
                [sys.executable, "-S", "-c", source], cwd=Path(__file__).resolve().parents[1]
            )
            actual = subprocess.check_output([sys.executable, "-I", "-S", str(dest)], cwd=temp)
            self.assertEqual(actual, expected)
