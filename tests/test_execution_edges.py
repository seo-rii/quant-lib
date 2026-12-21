"""Regression fixtures paired with cpp/test.cpp, exact_edges()."""

import math
import unittest

from apthq.execution import quote_plan, replay_book, target_order
from apthq.making import book_forecast, competing_events, passive_replay
from apthq.pricing import position_size
from apthq.signals import breakout


class QuantityTests(unittest.TestCase):
    def test_exact_weight_and_truncate_short_toward_zero(self):
        for lot, below in [(1, 144), (5, 140)]:
            for w, expected in [
                (math.nextafter(0.29, 0), below),
                (0.29, 145),
                (math.nextafter(0.29, 1), 145),
            ]:
                for side in [1, -1]:
                    o = target_order(
                        50000, 50000, 0, side * w, 99, 101, 200, lot=lot, allow_short=True
                    )
                    self.assertEqual(o["quantity"], side * expected)

    def test_cash_exact_fee_and_one_float_either_side(self):
        for fee, cost in [(0, 0.3), (10, 0.3003), (0.5, 0.300015)]:
            for cash, qty in [
                (math.nextafter(cost, 0), 2),
                (cost, 3),
                (math.nextafter(cost, 1), 3),
            ]:
                o = target_order(1, cash, 0, 1, 0.09, 0.10, 100, fee_bps=fee)
                self.assertEqual(o["quantity"], qty)
                book = [dict(bids=[[0.09, 5]], asks=[[0.10, 5]])]
                if cash < cost:
                    with self.assertRaises(ValueError):
                        replay_book(book, [dict(units=3)], cash, 10, lag=0, fee_bps=fee)
                else:
                    out = replay_book(book, [dict(units=3)], cash, 10, lag=0, fee_bps=fee)
                    self.assertGreaterEqual(out["cash"], 0)
                    if cash == cost:
                        self.assertEqual(out["cash"], 0)

    def test_position_size_price_subtraction_and_risk(self):
        self.assertEqual(position_size(1, 0.2, 0.1, 0.3)["units"], 3)
        self.assertEqual(position_size(1, 0.2, 0.1, math.nextafter(0.3, 0))["units"], 2)
        self.assertEqual(position_size(50000, 300, 200, 0.29, lot=5)["units"], 145)
        self.assertEqual(position_size(1, 0.2, 0.1, 0.3009, fee_bps=10)["units"], 3)

    def test_breakout_exact_ties_and_binary_precision(self):
        for final in [12, float("12.0000000000000001")]:
            self.assertEqual(breakout([10, 11, 12, final], 3), [0] * 4)
        self.assertEqual(breakout([1000, 1100, 1200, 1201], 3)[-1], 1)


class QuotePlanTests(unittest.TestCase):
    def test_reject_off_grid_prices_on_either_side_at_any_depth(self):
        for bids, asks in (
            ([[98.5, 1]], []),
            ([], [[101.5, 1]]),
            ([[99, 1], [98.5, 1]], [[101, 1]]),
            ([[99, 1]], [[101, 1], [101.5, 1]]),
        ):
            with self.subTest(bids=bids, asks=asks), self.assertRaisesRegex(ValueError, "tick"):
                quote_plan(bids, asks, 100, 0, 10)

    def test_decimal_ticks_allow_a_fair_value_between_ticks(self):
        plan = quote_plan([[99.8, 1]], [[100.2, 1]], 100.05, 0, 10, make_edge=0.05, tick=0.1)
        self.assertEqual((plan["bid"]["price"], plan["ask"]["price"]), (99.9, 100.1))
        with self.assertRaisesRegex(ValueError, "tick"):
            quote_plan([[99.85, 1]], [[100.2, 1]], 100.05, 0, 10, tick=0.1)


def replay_cancels(ahead, quantities, **options):
    events = [dict(kind="place", id="q", side="buy", mid=101, price=100, units=1, ahead=ahead)]
    events.extend(
        dict(kind="reduce", side="buy", mid=101, price=100, units=n) for n in quantities
    )
    events.append(dict(kind="trade", side="buy", mid=101, price=100, units=1))
    return passive_replay(events, 1, **options)["filled_units"]


class CancellationTests(unittest.TestCase):
    def test_exact_decimal_and_ratio_boundary(self):
        self.assertEqual(replay_cancels(29, [100], cancel_fraction=0.29), 1)
        self.assertEqual(replay_cancels(29, [100], cancel_fraction=math.nextafter(0.29, 0)), 0)
        self.assertEqual(replay_cancels(29, [100], cancel_ratio=[29, 100]), 1)
        large = 2**63 - 1
        self.assertEqual(replay_cancels(large - 1, [large], cancel_ratio=[large - 1, large]), 1)

    def test_split_vs_merged_by_policy(self):
        for policy, split in [("event", 0), ("carry", 1)]:
            params = dict(cancel_ratio=[1, 2], cancel_policy=policy)
            self.assertEqual(replay_cancels(1, [1, 1], **params), split)
            self.assertEqual(replay_cancels(1, [2], **params), 1)

    def test_credit_does_not_leak_across_orders(self):
        p = dict(kind="place", id="a", side="buy", mid=101, price=100, units=1, ahead=1)
        reduction = dict(kind="reduce", side="buy", mid=101, price=100, units=1)
        events = [
            p,
            reduction,
            dict(kind="cancel", id="a", mid=101),
            dict(p, id="b"),
            reduction,
            dict(reduction, kind="trade"),
        ]
        out = passive_replay(events, 1, cancel_fraction=0.5, cancel_policy="carry")
        self.assertEqual(out["filled_units"], 0)

    def test_invalid_cancel_options(self):
        for opts in [
            dict(cancel_ratio=[1, 0]),
            dict(cancel_ratio=[2, 1]),
            dict(cancel_ratio=[True, 1]),
            dict(cancel_ratio=[1, 2], cancel_fraction=0.5),
            dict(cancel_policy="nearest"),
        ]:
            with self.assertRaises(ValueError):
                replay_cancels(1, [1], **opts)


def quotes():
    mids = [100, 101, 100, 101, 102, 103, 102, 103]
    return [
        dict(
            bid=m - 1,
            ask=m + 1,
            bid_size=(3 if i % 2 == 0 else 1),
            ask_size=(1 if i % 2 == 0 else 3),
        )
        for i, m in enumerate(mids)
    ]


class BookForecastTests(unittest.TestCase):
    def test_same_rows_different_clocks_and_friction(self):
        d = book_forecast(quotes(), train=4, bins=2, shrinkage=0, lag=1, fee_bps=1)
        self.assertEqual(d["training_labels"], 3)
        self.assertEqual([p["index"] for p in d["predictions"]], [4, 5])
        self.assertEqual([p["train_count"] for p in d["predictions"]], [2, 1])
        base, w, c = [d["models"][k] for k in ["mid", "weighted", "conditional"]]
        self.assertEqual((base["mae"], w["mae"], c["mae"]), (1, 0.5, 0))
        self.assertEqual(
            (base["direction_count"], w["direction_count"], c["direction_count"]), (0, 2, 2)
        )
        self.assertEqual(c["direction_accuracy"], 1)
        self.assertEqual(c["trades"], 2)
        self.assertAlmostEqual(c["fees"], 0.041)
        self.assertAlmostEqual(c["net"], -6.041)
        self.assertEqual(base["net"], 0)

    def test_prefix_frozen_unseen_and_shrinkage(self):
        rows = quotes()
        d = book_forecast(rows, 4, bins=2, shrinkage=2, prior="zero")
        self.assertAlmostEqual(d["predictions"][0]["conditional"], 102.5)
        rows[-1].update(bid=200, ask=202)
        rows[4].update(bid=100, ask=104)
        unseen = book_forecast(rows, 4, bins=2)
        self.assertEqual(unseen["training_labels"], 3)
        self.assertEqual(unseen["predictions"][0]["train_count"], 0)
        self.assertAlmostEqual(unseen["predictions"][0]["conditional"], 102 + 1 / 3)
        self.assertEqual(unseen["states"][0]["count"] + unseen["states"][1]["count"], 3)

    def test_invalid_grid_or_book(self):
        for opts in [
            dict(train=7),
            dict(tick=0.3),
            dict(horizon=4),
            dict(lag=-1),
            dict(prior="later"),
            dict(shrinkage=-1),
            dict(bins=True),
        ]:
            with self.assertRaises(ValueError):
                book_forecast(quotes(), **{"train": 4, **opts})
        bad = quotes()
        bad[0]["bid_size"] = 0
        with self.assertRaises(ValueError):
            book_forecast(bad, 4)


class CompetingTests(unittest.TestCase):
    def test_censoring_risk_sets_and_markout_costs(self):
        rows = [
            dict(step=1, event="fill", markout=2),
            dict(step=1, event="censored"),
            dict(step=2, event="cancel_ack"),
            dict(step=2, event="move"),
        ]
        d = competing_events(rows, 3, cost_per_fill=0.5, cost_per_order=0.1)
        self.assertEqual([r["at_risk"] for r in d["curve"]], [4, 2, 0])
        self.assertEqual(d["incidence"], dict(fill=0.25, cancel_ack=0.375, move=0.375))
        self.assertEqual(d["survival"], 0)
        self.assertAlmostEqual(d["expected_value"], 0.275)
        for r in d["curve"]:
            self.assertAlmostEqual(sum(r["incidence"].values()) + r["survival"], 1)

    def test_horizon_missing_outcomes_and_no_support(self):
        rows = [dict(step=1, event="fill"), dict(step=3, event="fill", markout=1)]
        d = competing_events(rows, 2)
        self.assertEqual(d["fill_probability"], 0.5)
        self.assertEqual(d["missing_markouts"], 1)
        self.assertIsNone(d["expected_value"])
        censored = competing_events([dict(step=1, event="censored")], 2)
        self.assertFalse(censored["estimable"])
        self.assertIsNone(censored["fill_probability"])
        self.assertIsNone(censored["expected_value"])
        no_fill = competing_events([dict(step=2, event="cancel_ack")], 2, cost_per_order=0.1)
        self.assertEqual(no_fill["expected_value"], -0.1)

    def test_invalid_competitors(self):
        for row in [
            dict(step=0, event="fill"),
            dict(step=1, event="cancel"),
            dict(step=1, event="move", markout=1),
            dict(step=True, event="fill"),
        ]:
            with self.assertRaises(ValueError):
                competing_events([row], 2)
