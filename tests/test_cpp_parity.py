"""Feed identical inputs to cpp/apthq.hpp and the Python package.

Skipped when g++ is absent. Signal checks use the Python conventions that the
C++ classes offer as options, see docs/contracts.
"""

import random
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from apthq.execution import fair_value, quote_plan
from apthq.indicators import ema
from apthq.signals import momentum, reversion

ROOT = Path(__file__).resolve().parents[1]
KINDS = ["take", "clear", "make"]


def words(values):
    return " ".join(repr(v) if isinstance(v, float) else str(v) for v in values)


def book(rng, mid, bid):
    rows, price = [], mid
    for _ in range(rng.randrange(0, 5)):
        price += -rng.randrange(1, 4) if bid else rng.randrange(1, 4)
        rows.append([price, rng.randrange(1, 30)])
    return rows


@unittest.skipUnless(shutil.which("g++"), "g++ not installed")
class CppParity(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = tempfile.TemporaryDirectory()
        cls.binary = str(Path(cls.folder.name) / "parity")
        subprocess.run(
            ["g++", "-std=gnu++17", "-O1", "-o", cls.binary, str(ROOT / "cpp" / "parity.cpp")],
            check=True,
        )

    @classmethod
    def tearDownClass(cls):
        cls.folder.cleanup()

    def run_lines(self, lines):
        done = subprocess.run(
            [self.binary], input="\n".join(lines) + "\n", capture_output=True, text=True
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        out = done.stdout.splitlines()
        self.assertEqual(len(out), len(lines))
        return [line.split() for line in out]

    def test_signal_conventions(self):
        rng = random.Random(11)
        prices = [100.0]
        for _ in range(400):
            prices.append(prices[-1] * (1 + rng.gauss(0, 0.01)))
        data = f"{len(prices)} {words(prices)}"
        got = self.run_lines(
            [
                f"ema 7 {data}",
                f"momentum 5 0.004 {data}",
                f"momentum 5 0 {data}",
                f"reversion 20 1.5 0.5 1 {data}",
                f"reversion 20 1.5 0.5 0 {data}",
            ]
        )
        for mine, theirs in zip(ema(prices, 7), got[0]):
            if mine is None:
                self.assertEqual(theirs, "none")
            else:
                self.assertAlmostEqual(mine, float(theirs), places=9)
        self.assertEqual(momentum(prices, 5, 0.004), [float(v) for v in got[1]])
        self.assertEqual(momentum(prices, 5), [float(v) for v in got[2]])
        self.assertEqual(reversion(prices, 20, 1.5, 0.5), [float(v) for v in got[3]])
        # The C++ default scores against the window before the current value.
        self.assertNotEqual(got[3], got[4])
        self.assertIn("1", got[1])
        self.assertIn("-1", got[3])

    def test_fair_value_and_quote_plan(self):
        rng = random.Random(5)
        lines, expected = [], []
        while len(lines) < 400:
            mid = rng.randrange(50, 150)
            bids, asks = book(rng, mid, True), book(rng, mid, False)
            flat = words(v for row in bids + asks for v in row)
            if bids and asks and rng.random() < 0.3:
                least = rng.randrange(1, 20)
                lines.append(f"fair {len(bids)} {len(asks)} {least} {flat}")
                expected.append(("fair", fair_value(bids, asks, least)))
                continue
            limit = rng.randrange(1, 40)
            position = rng.randrange(-limit, limit + 1)
            fair = mid + rng.choice([0, 0.5, -0.25, 1, -2, 3])
            take, make = rng.choice([0, 0.5, 1]), rng.choice([0, 0.5, 1, 2])
            skew = rng.choice([0, 0.125, 0.5])
            clear = rng.choice([None, 0, limit // 2, limit])
            size = rng.choice([None, 1, 7])
            lines.append(
                f"plan {len(bids)} {len(asks)} {fair} {position} {limit} {take} {make} {skew} "
                f"{-1 if clear is None else clear} {-1 if size is None else size} {flat}"
            )
            plan = quote_plan(
                bids, asks, fair, position, limit, take, make, 1, skew, clear, size
            )
            expected.append(("plan", plan))
        kinds = set()
        for (name, want), got in zip(expected, self.run_lines(lines)):
            if name == "fair":
                keys = ("mid", "weighted_mid", "wall_bid", "wall_ask", "wall_mid")
                for key, value in zip(keys, got):
                    self.assertAlmostEqual(want[key], float(value), places=9)
                filtered = None if got[5] == "none" else float(got[5])
                self.assertEqual(want["filtered_mid"], filtered)
                continue
            self.assertAlmostEqual(want["reference"], float(got[0]), places=9)
            self.assertEqual(
                [want["buy_quantity"], want["sell_quantity"]], [int(got[1]), int(got[2])]
            )
            rows = [
                (got[i], KINDS[int(got[i + 1])], float(got[i + 2]), int(got[i + 3]))
                for i in range(3, len(got), 4)
            ]
            mine = [
                (o["side"], o["kind"], float(o["price"]), o["quantity"]) for o in want["orders"]
            ]
            self.assertEqual(mine, rows)
            kinds.update(kind for _, kind, _, _ in rows)
        self.assertEqual(kinds, set(KINDS))


if __name__ == "__main__":
    unittest.main()
