import json
import math
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from apthq.paired import compare_files, paired, read_scores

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
        self.assertEqual(
            read_scores(self.write("\ufeff\nseed, score\n01, 0\n")), ({"1": 0.0}, [])
        )

    def test_valid_zeros_and_failures_with_oracle(self):
        log = (
            "Market 1 (seed 10): score 0, final cash 0.8, perfect-information score 1\n"
            "Market 2 (seed 20): score 0, perfect-information score 2\n"
            "Market 2 (seed 20): Day 0: timeout\n"
        )
        self.assertEqual(read_scores(self.write(log)), ({"10": 0.0, "20": 0.0}, ["20"]))

    def test_rejects_ambiguous_files(self):
        twice = "Market 1 (seed 5): score 1.0\nMarket 1 (seed 5): score 2.0\n"
        for text in (
            "",
            twice,
            "Average score: 3\n",
            "1,2\n1,3\n",
            "1,nan\n",
            "1,2\n001,2\n",
            "1,,2\n",
            "1,2,\n",
            "seed,score\n1,2\nbroken\n",
            "Market 1 (seed 10): perfect-information score 99.0\n",
            "Market 1 (seed 10): score 0.000000000, final cash 1.0\nMarket 1 (seed 10): Day 0: error\n",
            "Market 1 (seed 10): score 2\nMarket 2 (seed 10): score 2\n",
            "Market 1 (seed 10): score 2\nMarket 2 (seed 20): score\n",
            "Market 1 (seed 10): score 2\nMarket 2 (seed 20):\n",
            "Market 1 (seed 10): score 2\nMarket 2 (seed 20): score 0, final cash\n",
            "Market 1 (seed 10): score 2\nMarket 2 (seed 20): score nan\n",
            "Market 1 (seed 10): score 0, final cash nan\n",
            "Market 1 (seed 10): score 2\nFailed markets: 1\n",
            "Market 1 (seed 10): score 2\n11,5\n",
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

    def test_minimum_pairs_also_applies_to_constant_gains(self):
        base = {i: 0 for i in range(29)}
        same_gain = paired(base, {i: 1 for i in base})
        self.assertEqual(same_gain["verdict"], "undecided")
        self.assertIsNone(same_gain["pairs_needed"])
        self.assertEqual(paired(base, base)["verdict"], "undecided")
        small_noise = paired(base, {i: 100 + i for i in base})
        self.assertEqual(small_noise["pairs_needed"], 30)

    def test_power_calculation_is_scale_independent(self):
        base = {i: 0.0 for i in range(40)}
        for scale in (1.0, 1e-200, 1e200):
            cand = {i: (1 if i % 2 else -1) * scale for i in base}
            self.assertIsNone(paired(base, cand)["pairs_needed"])
            self.assertEqual(paired(base, cand, target=0.1 * scale)["pairs_needed"], 806)

    def test_nonfinite_comparisons(self):
        for bad in (math.nan, math.inf, -math.inf, True):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                paired({1: 0.0, 2: bad}, {1: 0.0, 2: 3.0})
            with self.subTest(target=bad), self.assertRaises(ValueError):
                paired({1: 0.0, 2: 0.0}, {1: 1.0, 2: 3.0}, target=bad)
        with self.assertRaises(ValueError):
            paired({1: -1e308, 2: 2.0}, {1: 1e308, 2: 3.0})

    def test_failures_and_unmatched_rows_prevent_selection(self):
        base = self.write("".join(f"{i},1\n" for i in range(40)))
        candidate = "".join(f"Market {i + 1} (seed {i}): score 10\n" for i in range(39))
        incomplete = compare_files(base, self.write(candidate))
        self.assertEqual((incomplete["unmatched"], incomplete["verdict"]), (1, "undecided"))
        failed = compare_files(base, self.write(candidate + "Market 40 (seed 39): score 0\n"))
        self.assertEqual((failed["failed"]["candidate"], failed["verdict"]), (1, "undecided"))
        self.assertAlmostEqual(failed["candidate_mean"], 9.75)
        legal = compare_files(
            base,
            self.write(candidate + "Market 40 (seed 39): score 0.000000000, final cash 0.4\n"),
        )
        self.assertEqual((legal["failed"]["candidate"], legal["verdict"]), (0, "better"))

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
