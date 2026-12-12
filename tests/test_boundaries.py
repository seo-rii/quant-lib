import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apthq.bundle import bundle
from apthq.history import logged_call
from apthq.tools import read_dataset


class Boundaries(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def read(self, text, **kwargs):
        f = self.dir / "sample.csv"
        f.write_text(text)
        return read_dataset(f, **kwargs)

    def test_nanoseconds(self):
        for x, y in [
            ("1700000000000000000", "1700000000000000001"),
            ("1.000000000000000000", "1.000000000000000001"),
            ("2025-01-01T01:02:03.000000001Z", "2025-01-01T01:02:03.000000002+00:00"),
        ]:
            rows = self.read(f"time,x\n{x},2\n{y},3\n")
            self.assertEqual(rows["timestamps"], [x, y])
            with self.assertRaises(ValueError):
                self.read(f"time,x\n{y},2\n{x},3\n")

    def test_mixed_offsets(self):
        for stamp in [
            "2025-01-01T01:00:00+09:00",
            "2025-01-01T09:00:00+09:00",
            "2025-01-01T20:00:00",
            "2025-02-30T10:00:00Z",
        ]:
            with self.assertRaises(ValueError):
                self.read(f"time,x\n2025-01-01T00:00:00+00:00,1\n{stamp},2")
        self.read("time,x\n2025-01-01T08:00:00+09:00,1\n2025-01-01T00:00:00Z,2")

    def test_events(self):
        head = "timestamp,sequence,mid\n1,1,10\n1,2,12\n"
        d = self.read(head + "2,0,15", sequence_column="sequence", metadata={"time_unit": "ns"})
        self.assertEqual(d["sequences"], [1, 2, 0])
        self.assertEqual(d["columns"], {"mid": [10, 12, 15]})
        self.assertEqual(d["metadata"]["time_unit"], "ns")
        self.assertEqual(
            self.read(head + "bad", sequence_column="sequence", max_rows=2)["sequences"], [1, 2]
        )
        for suffix in ["1,2,12", "1,0,12", "1,1.5,12", "2,-1,12"]:
            with self.assertRaises(ValueError):
                self.read(head + suffix, sequence_column="sequence")
        with self.assertRaises(ValueError):
            self.read(head)

    def test_order_and_comments(self):
        src = self.dir / "agent.py"
        out = self.dir / "out.py"
        src.write_text(
            """from apthq.signals import breakout  # SOURCE-123
momentum = None
from apthq.signals import momentum
print(callable(momentum))
from apthq.signals import ( # 원문
    breakout as alias,  # URL
    momentum as other,
) # END
print(alias is breakout, other is momentum)
from apthq.signals import momentum as alias
print(alias is other)
""",
            encoding="utf-8",
        )
        bundle(src, out)
        body = out.read_text(encoding="utf-8")
        for key in ("# SOURCE-123", "# 원문", "# URL", "# END", "def momentum("):
            self.assertEqual(body.count(key), 1)
        self.assertEqual(
            subprocess.check_output([sys.executable, "-I", "-S", str(out)]).split(),
            [b"True"] * 4,
        )

    def test_renamed_holdout(self):
        f = self.dir / "trials.jsonl"

        def trial(name, a, b, fail=False):
            logged_call(
                f,
                "compare",
                dict(
                    prices=[100, 101, 102, 103],
                    candidates=[] if fail else [dict(name="momentum", window=1)],
                ),
                manifest=dict(
                    holdout_id=name,
                    dataset=dict(source_id="series", clock="s"),
                    holdout_range=[a, b],
                ),
            )

        trial("first", 1, 4)
        with self.assertRaises(ValueError):
            trial("error", 2, 5, True)
        trial("another", 3, 5)
        trial("after", 5, 9)
        a, b, c, d = [json.loads(x)["record"] for x in f.read_text().splitlines()]
        self.assertFalse(b.get("opened"))
        self.assertEqual(c["overlap_views"], [a["trial_id"]])
        self.assertEqual(c["holdout_role"], "development")
        self.assertEqual(c["previous_views"], 0)
        self.assertEqual(d["overlap_views"], [])
