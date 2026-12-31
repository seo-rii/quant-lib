import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apthq.paired import paired, read_scores

ROOT = Path(__file__).resolve().parents[1]
LOG = """Market 1 (seed 100): score 10.500000000, final cash 1.2, perfect-information score 99.000000000
Market 2 (seed 107): score 0.000000000, final cash 0.4
Market 3 (seed 114): Day 7: Order total exceeds available cash
Market 3 (seed 114): score 0
Average score: 3.500000000
Failed markets: 1
"""


class PairedTests(unittest.TestCase):
    def write(self, text):
        handle = tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8")
        self.addCleanup(Path(handle.name).unlink)
        with handle:
            handle.write(text)
        return handle.name

    def test_judge_log(self):
        scores, failed = read_scores(self.write(LOG))
        self.assertEqual(scores, {"100": 10.5, "107": 0.0, "114": 0.0})
        self.assertEqual(failed, ["114"])
        # stderr may be discarded or arrive without its score line
        only_out = "Market 3 (seed 114): score 0\n"
        self.assertEqual(read_scores(self.write(only_out)), ({"114": 0.0}, ["114"]))
        only_err = "Market 3 (seed 114): Day 7: timeout\n"
        self.assertEqual(read_scores(self.write(only_err)), ({"114": 0.0}, ["114"]))

    def test_columns(self):
        scores, failed = read_scores(self.write("seed,score\n1,2.5\n2,-1e3\n"))
        self.assertEqual((scores, failed), ({"1": 2.5, "2": -1000.0}, []))
        self.assertEqual(read_scores(self.write("1 2.5\n2\t3\n"))[0], {"1": 2.5, "2": 3.0})

    def test_rejects_ambiguous_files(self):
        twice = "Market 1 (seed 5): score 1.0\nMarket 1 (seed 5): score 2.0\n"
        for text in (
            "",
            twice,
            "Average score: 3\n",
            "1,2\n1,3\n",
            "1,nan\n",
            "seed,score\n1,2\nbroken\n",
        ):
            with self.subTest(text=text), self.assertRaises(ValueError):
                read_scores(self.write(text))

    def test_statistics(self):
        base = {str(i): 100.0 * i for i in range(40)}
        cand = {k: v + (3 if int(k) % 2 else -1) for k, v in base.items()}
        out = paired(base, cand)
        sd = 2 * math.sqrt(40 / 39)
        self.assertEqual((out["pairs"], out["wins"], out["losses"]), (40, 20, 20))
        self.assertAlmostEqual(out["difference"], 1)
        self.assertAlmostEqual(out["se"], sd / math.sqrt(40))
        self.assertEqual(out["verdict"], "better")
        # 80% power at two-sided 5%: (z(.975) + z(.8))^2 * variance / effect^2
        self.assertEqual(out["pairs_needed"], math.ceil(7.8489 * sd * sd))
        self.assertEqual(
            paired(base, cand, target=0.5)["pairs_needed"], math.ceil(4 * 7.8489 * sd * sd)
        )
        self.assertEqual(paired(cand, base)["verdict"], "worse")

    def test_small_or_noisy_samples_stay_undecided(self):
        base = {str(i): 0.0 for i in range(40)}
        noisy = {k: (100.0 if int(k) % 2 else -99.0) for k in base}
        self.assertEqual(paired(base, noisy)["verdict"], "undecided")
        few = {k: 5.0 + int(k) for k in list(base)[:8]}
        self.assertEqual(paired({k: base[k] for k in few}, few)["verdict"], "undecided")

    def test_constant_difference(self):
        base = {str(i): float(i) for i in range(40)}
        same = paired(base, dict(base))
        self.assertEqual(
            (same["verdict"], same["z"], same["pairs_needed"]), ("identical", None, None)
        )
        self.assertEqual(paired(base, {k: v + 1 for k, v in base.items()})["verdict"], "better")

    def test_unmatched_seeds(self):
        out = paired({"1": 1.0, "2": 1.0, "3": 1.0}, {"2": 2.0, "3": 4.0, "4": 9.0})
        self.assertEqual((out["pairs"], out["unmatched"]), (2, 2))
        self.assertAlmostEqual(out["difference"], 2)
        with self.assertRaises(ValueError):
            paired({"1": 1.0, "2": 1.0}, {"3": 1.0, "4": 1.0})

    def test_cli(self):
        base, cand = (
            self.write("1,1\n2,1\n3,1\n"),
            self.write(LOG.replace("100", "1").replace("107", "2").replace("114", "3")),
        )
        run = subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(ROOT / "run.py"), "paired", base, cand],
            capture_output=True,
            text=True,
        )
        out = json.loads(run.stdout)
        self.assertEqual(
            (run.returncode, out["candidate"], out["failed"]),
            (0, cand, {"baseline": 0, "candidate": 1}),
        )
        bad = subprocess.run(
            [
                sys.executable,
                "-I",
                "-S",
                "-B",
                str(ROOT / "run.py"),
                "paired",
                base,
                base,
                "--target",
                "-1",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()
