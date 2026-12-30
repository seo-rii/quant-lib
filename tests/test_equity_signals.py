from datetime import date
from math import exp
import unittest

from examples.equity_signals import buffered, example, exit_mark, joint_targets, log_components, reports
from examples.equity_signals import staggered_wealth


class EquitySignalTests(unittest.TestCase):
    def test_idle_cash_and_drift_without_daily_transfers(self):
        self.assertEqual(example()["staggered_wealth"], [1., 1.5, 1.])
        paths = [[1., 0., -.5], [0., 0.]]
        self.assertEqual(staggered_wealth([0, 1], paths), [1., 1.5, 1.5, 1.])
        self.assertEqual(staggered_wealth([0, 1], paths, rebase=2), [1., .75])
        self.assertEqual(staggered_wealth([1, 0], paths[::-1]), [1., 1.5, 1.5, 1.])

    def test_launch_offsets_and_common_horizon_are_checked(self):
        for starts, paths in [([], []), ([0], []), ([-1], [[0.]]), ([True], [[0.]]),
                              ([0], [[]]), ([0], [[-1.]]), ([0], [[float("nan")]]),
                              ([0, 0], [[0.], [0.]]), ([0, 1], [[0.], [0.]])]:
            with self.assertRaises(ValueError):
                staggered_wealth(starts, paths)
        for cut in (1, 3, 2.):
            with self.assertRaises(ValueError):
                staggered_wealth([0, 1], [[0.]*3, [0.]*2], rebase=cut)

    def test_net_targets_keep_canceled_slots_in_cash(self):
        goals, cash = example()["net_targets_and_cash"]
        self.assertEqual(goals, {"X": .5, "Z": .2})
        self.assertAlmostEqual(cash, .3)
        _, cash = joint_targets([.6,.4], [dict(X=.5, Y=.25),dict(X=.5, Z=.5)], [set(),set()])
        self.assertAlmostEqual(cash, .15)
        for bad in ([1.1], [-1.], [float("nan")], []):
            with self.assertRaises(ValueError):
                joint_targets(bad, [dict(X=1.)], [set()])
        with self.assertRaises(ValueError):
            joint_targets([1.], [dict(X=1.1)], [set()])

    def test_exit_mark_applies_one_raw_payout_ratio(self):
        self.assertAlmostEqual(example()["payout_mark"], 90.)
        self.assertAlmostEqual(exit_mark(10., 5., 0.), 0.)
        with self.assertRaises(ValueError):
            exit_mark(10., 5., 1., shares=2.)
        with self.assertRaises(ValueError):
            exit_mark(10., float("nan"), 2.)

    def test_release_counts_people_on_the_correct_sessions(self):
        result = example()
        self.assertEqual(result["known_monday"], 1)
        self.assertEqual(result["known_tuesday"], 2)
        days = [date(2024, 3, d) for d in (1, 4, 5, 6)]
        sale = dict(issuer="I", owner="O1", trade=days[0], filed=days[1], code="S")
        self.assertEqual(reports(days, [sale], days[1], 1), {})
        self.assertEqual(reports(days, [sale], days[2], 1), {("I", "S"): 1})
        self.assertEqual(reports(days, [sale], days[3], 1), {})
        self.assertEqual(reports(days, [sale], days[3], 1, 1), {("I", "S"): 1})
        with self.assertRaises(ValueError):
            reports(days, [dict(sale, trade=days[2])], days[2], 1)
        with self.assertRaises(ValueError):
            reports(days, [sale], days[0], 1, 2)
        with self.assertRaises(ValueError):
            reports(days, [sale], days[1], 2)
        stale = dict(sale, filed=date(2024, 1, 10), trade=date(2024, 1, 9))
        self.assertEqual(reports(days, [stale], days[1], 1), {})

    def test_removal_and_missing_scores_erase_priority(self):
        result = example()
        self.assertEqual(result["continuous"], ["A", "B"])
        self.assertEqual(result["removed_and_back"], ["B", "C"])
        scores = dict(A=None, B=0., C=float("nan"))
        self.assertEqual(buffered(scores, ["A", "C"], scores, 2), ["B"])
        self.assertEqual(buffered(dict(A=1., B=3., C=2.), ["A"], ["A"], 1), ["B"])

    def test_ties_only_change_the_order_of_equals(self):
        scores = dict(A=3., B=2., C=2., D=1.)
        answers = set()
        for seed in range(10):
            chosen = buffered(scores, [], [], 2, seed=seed)
            shuffled = dict(reversed(list(scores.items())))
            self.assertEqual(chosen, buffered(shuffled, [], [], 2, seed=seed))
            self.assertEqual(chosen[0], "A")
            answers.add(chosen[1])
        self.assertEqual(answers, {"B", "C"})

    def test_split_basis_and_missing_quotes(self):
        self.assertAlmostEqual(example()["split_day"]["residual"], 0.)
        self.assertAlmostEqual(exp(sum(log_components(100., 105., 51., 55.).values())), 1.05)
        with self.assertRaises(ValueError):
            log_components(100., 105., 0., 55.)
