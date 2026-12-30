from datetime import date
from math import exp
import unittest

from examples.equity_signals import buffered, example, log_components, reports


class EquitySignalTests(unittest.TestCase):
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
