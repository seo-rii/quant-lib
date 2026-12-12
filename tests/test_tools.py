import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apthq.bundle import bundle
from apthq.server import Session
from apthq.tools import call, descriptors, read_csv

ROOT = Path(__file__).resolve().parents[1]
EX = ROOT / "examples"
CSV = EX / "market.csv"


class ToolTests(unittest.TestCase):
    def test_request_corpus(self):
        cases = json.loads((EX / "calls.json").read_text(encoding="utf-8"))
        cols = read_csv(CSV)
        self.assertEqual(set(cases), {d["name"] for d in descriptors()})
        for name, args in cases.items():
            with self.subTest(name=name):
                result = call(name, args, cols)
                self.assertIsInstance(result, dict)
                json.dumps(result, allow_nan=False)
        self.assertEqual(call("catalog", {}, cols)["columns"], {"close": 181, "peer": 181})
        self.assertEqual(call("schedule", cases["schedule"])["slices"], [7, 8, 9, 13])

    def test_cli(self):
        proc = subprocess.run(
            [
                sys.executable,
                "-I",
                str(ROOT / "run.py"),
                "call",
                "experiment",
                "@" + str(EX / "experiment.json"),
                "--csv",
                str(CSV),
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        self.assertEqual(len(json.loads(proc.stdout)["folds"]), 4)

    def test_csv_errors(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "input.csv"
            for text in [
                "time,x\n2,10\n2,20",
                "x,y\n1",
                "x,x\n1,2",
                "x\nnan",
                "x\n",
                "date,x\nb,1\na,2",
            ]:
                path.write_text(text, encoding="utf-8")
                with self.assertRaises(ValueError):
                    read_csv(path)

    def test_invalid_inputs(self):
        for name, args in [
            ("book", {"bids": [[1, 1]], "asks": [[2, 2]], "previous": [1]}),
            ("diagnostics", {"prices": "@../../etc/passwd"}),
            ("kelly", {"probability": True, "payoff": 1}),
            ("backtest", {"prices": [1, 2], "targets": [1, 1], "options": {"code": "x"}}),
            ("walk_forward", {"prices": [1] * 100, "train": 1, "test": 1}),
            ("bootstrap", {"changes": [0] * 5000, "samples": 5000}),
            ("compare", {"prices": [1, 2, 3], "candidates": [{"name": "fake"}]}),
            ("snapshot", {"prices": [1, float("inf")]}),
            ("catalog", {"file": "x"}),
        ]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                call(name, args)

    def test_protocol(self):
        session = Session()

        def msg(method, **params):
            return session.respond(
                {"jsonrpc": "2.0", "method": method, "params": params, "id": 5}
            )

        self.assertIn("error", msg("tools/list"))
        self.assertEqual(
            msg("initialize", protocolVersion="future")["result"]["protocolVersion"],
            "2025-11-25",
        )
        self.assertIsNone(
            session.respond({"jsonrpc": "2.0", "method": "notifications/initialized"})
        )
        self.assertEqual(len(msg("tools/list")["result"]["tools"]), len(descriptors()))
        self.assertIn("error", msg("tools/call", name="run_shell"))
        self.assertTrue(msg("tools/call", name="kelly", arguments={})["result"]["isError"])
        self.assertEqual(msg("ping")["result"], {})
        self.assertIn("structuredContent", msg("tools/call", name="catalog")["result"])

    def test_stdio(self):
        lines = [
            b"{",
            b'{"jsonrpc":"2.0","method":"initialize","id":1,"params":{"protocolVersion":"2025-03-26"}}',
            b'{"jsonrpc":"2.0","method":"notifications/initialized"}',
            b"x" * (2**21 + 1),
            b'{"jsonrpc":"2.0","method":"tools/call","params":{"name":"catalog"},"id":2}',
        ]
        proc = subprocess.run(
            [sys.executable, "-I", str(ROOT / "run.py"), "mcp"],
            input=b"\n".join(lines) + b"\n",
            check=True,
            capture_output=True,
        )
        responses = [json.loads(r) for r in proc.stdout.splitlines()]
        self.assertEqual(len(responses), 4)
        self.assertEqual(responses[0]["error"]["code"], -32700)
        self.assertIn("error", responses[2])
        self.assertNotIn("structuredContent", responses[3]["result"])
        self.assertFalse(responses[3]["result"]["isError"])


class BundleTests(unittest.TestCase):
    def test_standalone(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "main.py"
            bundle(EX / "stream.py", out)
            result = subprocess.run(
                [sys.executable, "-I", str(out)],
                cwd=tmp,
                input="10\n11\n12\n13\n12\n10\n",
                check=True,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.stdout.split(), "0 0 0 1 1 -1".split())
            with self.assertRaises(FileExistsError):
                bundle(EX / "stream.py", out)

    def test_combined(self):
        source = """from apthq.signals import signal as produce
from apthq.execution import sweep
from apthq.portfolio import rotate
from apthq.pricing import implied_vol
from apthq.research import experiment
math = None
p = [10., 11., 12., 10., 11., 9.] * 15
assert produce('breakout',p,window=2)[2] == 1
assert sweep([[10, 5]],3)['filled'] == 3
assert rotate([[1,2],[2,2]],window=1)[-1] == [1,0]
assert .19 < implied_vol(10.45,100,100,1,.05) < .21
assert len(experiment(p,40,20)['folds'])==2
"""
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "main.py"
            out = Path(tmp) / "combined.py"
            script.write_text(source, encoding="utf-8")
            bundle(script, out)
            subprocess.run([sys.executable, "-I", str(out)], cwd=tmp, check=True)
            self.assertIn("github.com/seo-rii/apth-quant", out.read_text(encoding="utf-8"))

    def test_reject_unsupported(self):
        with tempfile.TemporaryDirectory() as tmp:
            script = Path(tmp) / "entry.py"
            for src in (
                "import apthq",
                "from apthq.signals import *",
                "from apthq.tools import call",
                "def f():\n    from apthq.signals import trend",
            ):
                script.write_text(src, encoding="utf-8")
                with self.assertRaises(ValueError):
                    bundle(script, Path(tmp) / "out.py")
