import unittest
from copy import deepcopy

from apthq.making import micro_price, passive_replay
from apthq.tools import call


def place(key="b", side="buy", price=99, units=3, ahead=0):
    return {
        "kind": "place",
        "mid": 100,
        "id": key,
        "side": side,
        "price": price,
        "units": units,
        "ahead": ahead,
    }


def trade(units, side="buy", price=99, mid=100):
    return {"kind": "trade", "mid": mid, "side": side, "price": price, "units": units}


class PassiveReplayTests(unittest.TestCase):
    def test_exact_level_partial_fill_and_cancel(self):
        events = [
            place(ahead=4),
            trade(10, price=98),
            trade(4),
            trade(2),
            {"kind": "cancel", "mid": 100, "id": "b"},
            trade(3),
        ]
        original = deepcopy(events)
        r = passive_replay(events, inventory_limit=3)
        self.assertEqual(events, original)
        self.assertEqual(r["placed_units"], 3)
        self.assertEqual(r["filled_units"], 2)
        self.assertEqual(r["cancelled_units"], 1)
        self.assertAlmostEqual(r["fill_ratio"], 2 / 3)
        self.assertEqual(r["open_orders"], [])
        self.assertEqual([(f["event"], f["id"]) for f in r["fills"]], [(3, "b")])

    def test_only_trades_fill_and_external_cancellation_is_bounded(self):
        reduction = {**trade(3), "kind": "reduce"}
        events = [place(ahead=2), reduction]
        for fraction, ahead in [(0, 2), (0.5, 1), (1, 0)]:
            with self.subTest(fraction=fraction):
                r = passive_replay(events, 3, cancel_fraction=fraction)
                (order,) = r["open_orders"]
                self.assertEqual((order["ahead"], order["remaining"]), (ahead, 3))
                self.assertEqual(r["filled_units"], 0)
                self.assertEqual(r["cancelled_units"], 0)
                after = passive_replay(events + [trade(2)], 3, cancel_fraction=fraction)
                self.assertEqual(after["filled_units"], 2 - ahead)

    def test_signed_fills_fees_and_rebates(self):
        events = [
            place("s", "sell", 101, 2),
            place(units=1),
            trade(5, "sell", 101),
            trade(1),
            {"kind": "mark", "mid": 102},
        ]
        for bps in (10, -2):
            with self.subTest(bps=bps):
                r = passive_replay(events, 2, maker_bps=bps, initial_cash=1000)
                fees = (2 * 101 + 99) * bps / 10000
                self.assertAlmostEqual(r["fees"], fees)
                self.assertAlmostEqual(r["cash"], 1103 - fees)
                self.assertAlmostEqual(r["pnl"], 1 - fees)
                self.assertEqual(r["position"], -1)
                self.assertEqual(r["peak_inventory"], 2)
                self.assertEqual(r["filled_units"], 3)
                self.assertEqual(r["open_orders"], [])
                self.assertEqual(r["fills"][0]["spread_capture"], 1)
                self.assertEqual(r["fills"][0]["markout"]["1"], 1)

    def test_future_mid_is_diagnostic_only(self):
        prefix = [place(), trade(2), {"kind": "mark", "mid": 97}, trade(1)]
        r = passive_replay(prefix, 3, horizons=[1, 3])
        self.assertEqual(r["fills"][0]["spread_capture"], 1)
        self.assertEqual(r["fills"][0]["markout"], {"1": -2, "3": None})
        self.assertEqual(r["markouts"], {"1": -2, "3": None})
        self.assertEqual(r["markout_units"], {"1": 2, "3": 0})
        later = passive_replay(prefix + [{"kind": "mark", "mid": 102}], 3, horizons=[1, 3])
        self.assertAlmostEqual(later["markouts"]["1"], (-2 * 2 + 3) / 3)
        self.assertEqual(later["markouts"]["3"], 3)
        for key in ("cash", "position", "fees", "filled_units", "open_orders"):
            self.assertEqual(r[key], later[key])
        for first, second in zip(r["fills"], later["fills"]):
            for key in ("event", "id", "side", "price", "units", "spread_capture"):
                self.assertEqual(first[key], second[key])

    def test_side_reservations_and_replacement(self):
        events = [place(), place("s", "sell", 101, 3), trade(1)]
        extra_buy = place("b2", price=98, units=1)
        with self.assertRaises(ValueError):
            passive_replay(events + [extra_buy], 3)
        events.append({"kind": "cancel", "mid": 100, "id": "b"})
        r = passive_replay(events + [place("b2", units=2)], 3)
        self.assertEqual({o["id"] for o in r["open_orders"]}, {"s", "b2"})
        self.assertEqual(r["position"], 1)
        self.assertEqual(r["cancelled_units"], 2)
        self.assertEqual(
            r["placed_units"],
            r["filled_units"]
            + r["cancelled_units"]
            + sum(o["remaining"] for o in r["open_orders"]),
        )
        with self.assertRaises(ValueError):
            passive_replay([place("s", "sell", 101, 3), place("s2", "sell", 102, 1)], 3)

    def test_no_orders_and_compact_tool_output(self):
        idle = passive_replay([{"kind": "mark", "mid": 100}], 1)
        self.assertEqual(idle["fill_ratio"], 0)
        self.assertEqual(idle["markouts"], {"1": None, "5": None})
        events = [place(units=12)] + [trade(1) for _ in range(12)]
        result = call("passive_replay", {"events": events, "inventory_limit": 12})
        self.assertEqual(result["fills_count"], 12)
        self.assertEqual(len(result["fills"]), 10)
        self.assertEqual(result["fills"][0]["event"], 3)
        self.assertEqual(result["markout_units"], {"1": 11, "5": 7})

    def test_invalid_orders_and_events(self):
        for events in (
            [place(""), trade(1)],
            [place(ahead=-1)],
            [place(price=101)],
            [place("s", "sell", 99)],
            [place(), place("other")],
            [place(), trade(3), place()],
            [place(), trade(3), {"kind": "cancel", "mid": 100, "id": "b"}],
            [place(), trade(0)],
            [place(), trade(1.5)],
            [place(), trade(1, "bid")],
            [place(), {"kind": "mark"}],
            [place(), {"kind": "mark", "mid": float("nan")}],
            [place(), {"kind": "mark", "mid": 0}],
            [place(), {"kind": "unexpected", "mid": 100}],
        ):
            with self.subTest(events=events), self.assertRaises(ValueError):
                passive_replay(events, 10)

    def test_invalid_options(self):
        for kwargs in (
            {"cancel_fraction": -0.1},
            {"cancel_fraction": 1.1},
            {"maker_bps": float("inf")},
            {"initial_cash": float("nan")},
            {"horizons": [0]},
            {"horizons": [1, 1]},
            {"horizons": [1.5]},
        ):
            with self.subTest(options=kwargs), self.assertRaises(ValueError):
                passive_replay([place()], 3, **kwargs)


class MicroPriceTests(unittest.TestCase):
    @staticmethod
    def quotes(*rows):
        return [dict(bid=b, ask=b + 1, bid_size=x, ask_size=10 - x) for b, x in rows]

    def test_reject_unchanged_mid_ending_without_a_next_transition(self):
        quotes = self.quotes((100, 5), (101, 9), (101, 7))
        for path in (quotes, quotes + [quotes[-1]]):
            with self.subTest(path=path), self.assertRaisesRegex(ValueError, "mid change"):
                micro_price(path)

    def test_terminal_jump_contributes_to_first_adjustment_and_its_mirror(self):
        rows = micro_price(self.quotes((100, 9), (101, 5)))["states"]
        self.assertEqual([(r["bin"], r["adjustment"]) for r in rows], [(0, -1), (4, 1)])

    def test_unchanged_mid_can_reach_a_jump_through_a_mirrored_state(self):
        # Bin 1 leads to bin 0, which has an outgoing jump only via the mirror of bin 4.
        rows = micro_price(self.quotes((100, 9), (101, 3), (101, 1)), terms=1)["states"]
        self.assertEqual(
            [(r["bin"], r["adjustment"]) for r in rows], [(0, -1), (1, -1), (3, 1), (4, 1)]
        )


class HedgeTest(unittest.TestCase):
    def test_integer_hedge(self):
        from apthq.making import hedge_order

        trade = hedge_order(34, 100, 100, future_multiplier=10, filled=-2)
        self.assertEqual(
            (trade["order"], trade["residual"], trade["if_filled_residual"]), (-1, 1400, 400)
        )
        self.assertEqual(hedge_order(34, 100, 100, limit=3)["order"], -3)
        self.assertEqual(hedge_order(1, 100, 100, band=100)["order"], 0)
