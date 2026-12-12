import math
import unittest

from apthq import pairs


class ChangeTests(unittest.TestCase):
    def test_weak_break_and_fixed_seeds(self):
        base = pairs.synthetic_pair("cointegrated", 300, 13)
        broken = pairs.synthetic_pair("break", 300, 13)
        weak = pairs.synthetic_pair("weak_break", 300, 13)
        self.assertEqual(weak["x"], base["x"])
        self.assertEqual(weak["y"][:150], base["y"][:150])
        for y, b, w in zip(base["y"], broken["y"], weak["y"]):
            self.assertAlmostEqual(math.log(w / y), 0.25 * math.log(b / y))

    def test_one_sided_state_and_strict_alarm(self):
        from apthq.change import CUSUM, cusum

        values = [0.5, 1.5, 1.5, 1.5, -5]
        out = cusum(values, 2)
        self.assertEqual(out["first_alarm"], 3)
        self.assertEqual(out["maximum"], 4.5)
        state = CUSUM(2)
        for x in values:
            state.update(x)
        self.assertEqual(state.first_alarm, 3)
        self.assertEqual(state.plus, 0)
        self.assertEqual(state.minus, 4.5)
        self.assertIsNone(cusum([1.0] * 4, 2)["first_alarm"])
        with self.assertRaises(ValueError):
            CUSUM(0)
        with self.assertRaises(ValueError):
            state.update(math.nan)

    def test_causal_alarm_and_separate_stop(self):
        from apthq.change import pair_alarm, stop_on_alarm

        d = pairs.synthetic_pair("break", 300, 1)
        out = pair_alarm(**d, formation=120, threshold=5)
        alarm = out["first_alarm"]
        self.assertGreaterEqual(alarm, 120)
        prefix = pair_alarm(d["y"][: alarm + 1], d["x"][: alarm + 1], 120, 5)
        self.assertEqual(prefix["first_alarm"], alarm)
        self.assertEqual(prefix["phi"], out["phi"])
        targets = [[1, -1] for _ in range(300)]
        result = stop_on_alarm(targets, alarm)
        self.assertEqual(result[:alarm], targets[:alarm])
        self.assertTrue(all(row == [0, 0] for row in result[alarm:]))
        self.assertEqual(targets[-1], [1, -1])
        self.assertEqual(stop_on_alarm(targets, None), targets)
        self.assertEqual(pair_alarm(**d, formation=120, threshold=5, prewhiten=False)["phi"], 0)

    def test_calibration_and_repeatability(self):
        from examples.change_lab import run

        a = run(20)
        self.assertEqual(a, run(20))
        self.assertEqual(a["trials"], 20)
        self.assertEqual(a["calibration"]["rank"], 20)
        for row in a["trading"].values():
            self.assertEqual(row["wins"] + row["losses"] + row["ties"], 20)


class ResponseTests(unittest.TestCase):
    def test_actions_start_at_alarm_and_never_change_past_targets(self):
        from apthq.change import alarm_policies

        data = pairs.synthetic_pair("break", 300, seed=20000)
        report = alarm_policies(
            **data, formation=120, threshold=38.511602783372275, taper=4, refit=32
        )
        at = report["alarm"]["first_alarm"]
        self.assertGreaterEqual(at, 150)
        paths = report["targets"]
        self.assertEqual(set(paths), {"continue", "no_entry", "taper", "exit", "reform"})
        for row in paths.values():
            self.assertEqual(row[:at], paths["continue"][:at])
        self.assertTrue(all(v == [0, 0] for v in paths["reform"][at : at + 33]))
        self.assertTrue(all(v == [0, 0] for v in paths["taper"][at + 3 :]))
        for t in range(at, len(data["x"])):
            self.assertLessEqual(abs(paths["no_entry"][t][0]), abs(paths["no_entry"][t - 1][0]))
        prefix = {k: v[:210] for k, v in data.items()}
        short = alarm_policies(
            **prefix, formation=120, threshold=38.511602783372275, taper=4, refit=32
        )
        for name in paths:
            self.assertEqual(short["targets"][name], paths[name][:210])
        quiet = alarm_policies(**data, formation=120, threshold=1e12)
        self.assertTrue(
            all(x == quiet["targets"]["continue"] for x in quiet["targets"].values())
        )
