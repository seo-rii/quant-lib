import tempfile
import unittest
from pathlib import Path

from apthq.data import as_of, check_times
from apthq.tools import read_csv, read_dataset


class VintageTests(unittest.TestCase):
    def test_decision(self):
        r = dict(symbol="A", event_time=3, available_at=6, value=9)
        rows = [
            r,
            dict(r, available_at=10, sequence=1, value=11),
            dict(r, available_at=10, sequence=2, value=12),
        ]
        self.assertEqual(as_of(rows, 5), {})
        self.assertEqual(as_of(reversed(rows), 9), as_of([r], 9))
        self.assertEqual(as_of(rows, 10, 1)["A"]["value"], 11)
        self.assertEqual(as_of(rows, 10)["A"]["value"], 12)
        self.assertEqual(as_of(rows, 10, max_age=6), {})
        with self.assertRaises(ValueError):
            as_of([r, r], 6)
        with self.assertRaises(ValueError):
            check_times(3, 6, 5, 7)
        self.assertTrue(check_times(3, 6, 6, 7, 9))

    def test_no_resurrection(self):
        a = dict(symbol="A", event_time=1, available_at=1, value=12)
        for flag in ({"member": False}, {"tradable": False}, {"value": None}):
            rows = [
                a,
                dict(a, event_time=2, available_at=2, **flag),
                dict(a, available_at=3, value=14),
            ]
            self.assertEqual(as_of(rows, 4), {})
            self.assertEqual(as_of(rows, 4, tradable_only=False)["A"]["event_time"], 2)

    def test_loader(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "d.csv"
            p.write_text("date,x\n31/12/2025,1\n01/01/2026,2\n")
            data = read_dataset(p, "%d/%m/%Y", {"timezone": "UTC"})
            self.assertEqual(data["timestamps"], ["31/12/2025", "01/01/2026"])
            self.assertEqual(data["columns"], read_csv(p, "%d/%m/%Y"))
            self.assertEqual(data["metadata"]["timezone"], "UTC")
