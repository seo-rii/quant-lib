import unittest

from apthq.data import as_of
from examples.dated_equities import example, releases, screen


class EquityClockTests(unittest.TestCase):
    def test_filing_delay_and_later_correction(self):
        sessions = [20240301, 20240304, 20240305, 20240306]
        first = dict(issuer="I", period=20231231, filed=20240302, score=3, accession="x")
        newer = dict(first, filed=20240305, score=-8, accession="y")
        original = releases(sessions, [first])
        both = releases(sessions, [first, newer])
        self.assertEqual(as_of(both, 20240301), {})
        self.assertEqual(as_of(both, 20240304)["I"]["value"], 3)
        self.assertEqual(as_of(both, 20240305), as_of(original, 20240305))
        self.assertEqual(as_of(both, 20240306)["I"]["value"], -8)
        delayed = releases(sessions, [first, newer], delay=1)
        self.assertEqual(as_of(delayed, 20240304), {})
        self.assertEqual(as_of(delayed, 20240305)["I"]["accession"], "x")
        self.assertEqual(len(delayed), 1)

    def test_pending_or_removed_security_cannot_reuse_old_quotes(self):
        result = example()
        self.assertEqual(result["scored"], [("A", 0.08, "first"), ("B", 0.0, "zero")])
        self.assertEqual(result["missing"], ["C"])
        self.assertEqual(result["duplicate_classes"], ["A2"])
        self.assertEqual(result["unavailable"], ["E"])
        self.assertEqual(result["excluded"], ["D"])
        self.assertLess(result["decision"], result["first_possible_fill"])

    def test_reused_symbol_does_not_inherit_a_filing(self):
        fresh = dict(symbol="A", issuer="NEW", event_time=4, available_at=4,
                     value=10, member=True, tradable=True)
        old = dict(fresh, issuer="OLD", event_time=1, available_at=1)
        report = dict(symbol="OLD", event_time=1, available_at=2, value=55, accession="x")
        self.assertEqual(screen([old, fresh], [report], 4)["missing"], ["A"])
        self.assertEqual(screen([old, fresh], [report], 5)["unavailable"], ["A"])

    def test_invalid_clocks_fail(self):
        with self.assertRaises(ValueError):
            releases([4, 4], [])
        with self.assertRaises(ValueError):
            releases([1, 2], [dict(period=2, filed=1)])
        with self.assertRaises(ValueError):
            releases([1, 2], [], delay=-1)
