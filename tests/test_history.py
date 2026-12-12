import json
import tempfile
import unittest
from pathlib import Path

from apthq.history import history, logged_call
from apthq.tools import call


class LogTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.path = Path(d.name) / "runs" / "history.jsonl"
        self.args = {
            "prices": [123.45678, 124, 125, 123],
            "candidates": [{"name": "momentum", "window": 1}],
        }

    def test_summary(self):
        expected = call("compare", self.args)
        self.assertEqual(logged_call(self.path, "compare", self.args), expected)
        logged_call(
            self.path, "compare", dict(self.args, prices="@x"), {"x": self.args["prices"]}
        )
        with self.assertRaises(ValueError):
            logged_call(self.path, "compare", dict(self.args, candidates=[]))
        rows = history(self.path)["runs"]
        self.assertEqual([r["status"] for r in rows], ["ok", "ok", "failed"])
        self.assertEqual(rows[0]["data_sha256"], rows[1]["data_sha256"])
        self.assertNotEqual(rows[0]["request_sha256"], rows[1]["request_sha256"])
        data = self.path.read_text()
        self.assertNotIn("123.45678", data)
        self.assertEqual(json.loads(data.splitlines()[0])["record"]["result"], expected)

    def test_detect_corruption(self):
        logged_call(self.path, "compare", self.args)
        self.path.write_text(self.path.read_text().replace('"ok"', '"edit"'))
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            history(self.path)
        with self.assertRaises(ValueError):
            logged_call(self.path, "compare", self.args)
        self.assertEqual(self.path.read_bytes(), before)

    def test_mcp_read_only(self):
        with self.assertRaises(ValueError):
            call("compare", dict(self.args, history=str(self.path)))
        self.assertFalse(self.path.exists())
