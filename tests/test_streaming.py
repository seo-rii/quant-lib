import json
import math
import unittest
from copy import deepcopy

from apthq.ledger import OrderLedger, order_ledger
from apthq.making import passive_replay, post_only_quote, quote_calibration


def event(kind, oid="b", **fields):
    return {"type": kind, "order_id": oid, **fields}


def submit(oid="b", symbol="A", side="buy", quantity=4, limit=0.1):
    return event("submit", oid, symbol=symbol, side=side, quantity=quantity, limit=limit)


def fill(fid="f", quantity=1, price=0.09, oid="b"):
    return event("fill", oid, fill_id=fid, quantity=quantity, price=price)


def correction(fid="c", ref="f", price=0.08, oid="b"):
    return event("correct_fill", oid, fill_id=fid, ref_fill_id=ref, price=price)


class StreamingTests(unittest.TestCase):
    def assert_atomic_failure(self, ledger, attempt):
        before = ledger.snapshot()
        with self.assertRaises(ValueError):
            ledger.apply(attempt)
        self.assertEqual(ledger.snapshot(), before)

    def test_batch_stream_checkpoint_parity_every_prefix(self):
        config = dict(initial_cash=0.4004, holdings={"B": 2}, buy_fee_bps=10, sell_fee_bps=5)
        events = [
            submit(),
            event("cancel"),
            fill(),
            event("cancel_reject"),
            event("cancel", cancel_id="r"),
            fill("f2", 3, 0.1),
            event("cancel_ack", cancel_id="r"),
            fill(),
            correction(),
            correction(),
            submit("s", "B", "sell", 2),
            fill("s1", 1, 0.11, "s"),
            event("cancel", "s"),
            event("reject", "s"),
            event("cancel_reject", "s"),
            correction("s2", "s1", 0.12, "s"),
        ]
        original = deepcopy(events)
        ledger = OrderLedger(**config)
        for i, change in enumerate(events):
            expected = order_ledger(events=events[: i + 1], **config)
            self.assertEqual(ledger.apply(change), expected)
            checkpoint = json.loads(json.dumps(ledger.snapshot()))
            ledger = OrderLedger.restore(checkpoint)
            self.assertEqual(ledger.summary(), expected)
            self.assertEqual(ledger.snapshot(), checkpoint)
        out = ledger.summary()
        self.assertEqual(out["cash"], 0.13996)
        self.assertEqual(out["turnover"], 0.5)
        self.assertEqual(out["fees"], 0.00044)
        self.assertEqual(out["holdings"], {"A": 4, "B": 1})
        self.assertEqual(out["late_cancel_replies"], 2)
        self.assertEqual(out["duplicate_fills"], 2)
        self.assertEqual(out["corrected_fills"], 2)
        self.assertEqual(events, original)

    def test_invalid_event_never_changes_state(self):
        ledger = OrderLedger(0.4004, fee_bps=10)
        ledger.apply(submit())
        ledger.apply(event("cancel", cancel_id="r"))
        for bad in (
            submit("b2", "B"),
            submit("s", "C", "sell"),
            submit(),
            event("cancel"),
            event("cancel_ack"),
            event("cancel_reject", cancel_id="no"),
            fill(price=0.11),
            fill(quantity=5),
            fill(quantity=True),
            correction(),
            fill(price=float("nan")),
            dict(fill(), extra=True),
            [],
            {},
        ):
            self.assert_atomic_failure(ledger, bad)
        ledger.apply(fill())
        self.assertEqual(ledger.summary()["reserved_cash"], 0.3003)
        self.assertEqual(ledger.summary()["pending_cancels"], 1)
        self.assert_atomic_failure(ledger, fill(price=0.1))
        self.assert_atomic_failure(ledger, correction("f"))
        ledger.apply(event("cancel_ack", cancel_id="r"))
        self.assertEqual(ledger.summary()["reserved_cash"], 0)
        self.assert_atomic_failure(ledger, fill("late"))
        self.assert_atomic_failure(ledger, event("cancel_ack", cancel_id="r"))

    def test_correction_chain_preserves_fill_identity_and_reserved_cash(self):
        ledger = OrderLedger(0.1)
        ledger.apply(submit(quantity=1))
        ledger.apply(fill())
        ledger.apply(submit("next", quantity=1, limit=0.01))
        self.assert_atomic_failure(ledger, correction(price=0.1))
        self.assert_atomic_failure(ledger, correction(price=0.2))
        self.assert_atomic_failure(ledger, correction(oid="next"))
        ledger.apply(correction())
        ledger = OrderLedger.restore(ledger.snapshot())
        self.assert_atomic_failure(ledger, correction("c2"))
        self.assert_atomic_failure(ledger, correction(price=0.07))
        ledger.apply(correction("c2", "c", 0.085))
        for repeated in [fill(), correction(), correction("c2", "c", 0.085)]:
            out = ledger.apply(repeated)
            self.assertEqual(out["cash"], 0.015)
            self.assertEqual(out["available_cash"], 0.005)
            self.assertEqual(out["fills"], 1)
            self.assertEqual(out["holdings"], {"A": 1})

    def test_exact_money_and_detached_checkpoint(self):
        ledger = OrderLedger(0.4004, fee_bps=10)
        ledger.apply(submit())
        detached = ledger.snapshot()
        restored = OrderLedger.restore(detached)
        detached["state"]["orders"]["b"][2] = 0
        detached["state"]["units"]["A"] = 99
        with self.assertRaises(ValueError):
            OrderLedger.restore(detached)
        for obj in (ledger, restored):
            obj.summary()["holdings"]["A"] = 999
            for i in range(4):
                obj.apply(fill(str(i), price=0.1))
            self.assertEqual(obj.summary()["cash"], 0)
            self.assertEqual(obj.summary()["holdings"], {"A": 4})
            self.assertEqual(obj.summary()["reserved_cash"], 0)
        self.assertEqual(ledger.snapshot(), restored.snapshot())

    def test_session_limit_survives_restore(self):
        ledger = OrderLedger(1)
        ledger.apply(submit())
        for _ in range(9999):
            ledger.apply(fill())
        self.assert_atomic_failure(OrderLedger.restore(ledger.snapshot()), fill())


def clock_events():
    return [
        {
            "kind": "place",
            "id": "b",
            "mid": 100,
            "side": "buy",
            "price": 99,
            "units": 3,
            "ahead": 0,
            "timestamp": 0,
        },
        {"kind": "trade", "mid": 100, "side": "buy", "price": 99, "units": 2, "timestamp": 1},
        {"kind": "cancel", "id": "b", "mid": 103, "timestamp": 2},
        {"kind": "reduce", "mid": 101, "side": "buy", "price": 99, "units": 1, "timestamp": 3},
        {"kind": "mark", "mid": 98, "timestamp": 7},
        {"kind": "mark", "mid": 97, "timestamp": 7},
    ]


class MarkoutTests(unittest.TestCase):
    def test_clock_and_censoring(self):
        events = clock_events()
        original = deepcopy(events)
        out = passive_replay(events, 3, horizons=[1, 2, 6, 7])
        self.assertEqual(out["markout_clock"], "event")
        self.assertEqual(out["markouts"], {"1": 4, "2": 2, "6": None, "7": None})
        market = passive_replay(events, 3, horizons=[1, 2], clock="market")
        self.assertEqual(market["markouts"], {"1": 2, "2": -1})
        timed = passive_replay(events, 3, horizons=[1, 2, 3, 6, 7], clock="timestamp")
        self.assertEqual(
            timed["fills"][0]["markout_event"], {"1": 3, "2": 3, "3": 4, "6": 4, "7": None}
        )
        self.assertEqual(timed["markouts"], {"1": 2, "2": 2, "3": -1, "6": -1, "7": None})
        self.assertEqual(timed["censored_units"], {"1": 0, "2": 0, "3": 0, "6": 0, "7": 2})
        for key in ("cash", "position", "fees", "pnl", "placed_units", "filled_units"):
            self.assertEqual(timed[key], out[key])
            self.assertEqual(market[key], out[key])
        self.assertEqual(events, original)

    def test_timestamp_order_and_precision(self):
        for bad in [None, -1, float("nan"), True]:
            events = clock_events()
            events[2]["timestamp"] = bad
            with self.assertRaises(ValueError):
                passive_replay(events, 3, clock="timestamp")
        with self.assertRaises(ValueError):
            passive_replay(clock_events(), 3, clock="local")
        events = clock_events()
        for row in events:
            row["timestamp"] += 10**18
        out = passive_replay(events, 3, clock="timestamp", horizons=[3])
        self.assertEqual(out["markouts"]["3"], -1)


class QuoteTests(unittest.TestCase):
    def test_offset_recovers_rate_and_includes_zeros(self):
        rows = [
            {"distance": 0, "exposure": 4, "fills": 8},
            {"distance": 1, "exposure": 3, "fills": 3},
            {"distance": 2, "exposure": 2, "fills": 1},
        ]
        model = quote_calibration(rows)
        self.assertAlmostEqual(model["intensity"], math.log(2))
        self.assertAlmostEqual(model["amplitude"], 2)
        rows.append({"distance": 2, "exposure": 10, "fills": 0})
        adjusted = quote_calibration(rows)
        self.assertEqual(adjusted["exposure"], 19)
        self.assertEqual(adjusted["no_fill_observations"], 1)
        self.assertGreater(adjusted["intensity"], model["intensity"])

    def test_boundaries_and_validation(self):
        near = {"distance": 0, "exposure": 5, "fills": 2}
        far = {"distance": 1, "exposure": 5, "fills": 0}
        for rows, status in [
            ([near], "single_distance"),
            ([far], "no_fills"),
            ([near, far], "unbounded_decay"),
        ]:
            out = quote_calibration(rows)
            self.assertEqual(out["status"], status)
            self.assertIsNone(out["intensity"])
        flat = quote_calibration([near, dict(far, fills=4)])
        self.assertEqual(flat["status"], "flat_boundary")
        self.assertEqual(flat["intensity"], 0)
        for bad in [
            [],
            [dict(near, fills=True)],
            [dict(near, exposure=0)],
            [dict(near, distance=-1)],
            [{}],
            [near] * 10001,
        ]:
            with self.assertRaises(ValueError):
                quote_calibration(bad)

    def test_post_only_tick_lock_and_pending_orders(self):
        quote = post_only_quote(99, 101, 99, 101, 1, 2, 5, 3, pending_buy=2)
        self.assertEqual(quote, {"bid": 99, "bid_units": 1, "ask": 101, "ask_units": 3})
        dropped = post_only_quote(101, 102, 99, 101, 1, -2, 5, 3, pending_sell=3)
        self.assertIsNone(dropped["bid"])
        self.assertIsNone(dropped["ask"])
        self.assertEqual(post_only_quote(0.3, None, 0.3, 0.4, 0.1, 0, 2, 3)["bid_units"], 2)
        for args in [
            (101, 101, 99, 101, 1, 0, 5, 1),
            (99.5, 101, 99, 101, 1, 0, 5, 1),
            (99, 101, 101, 101, 1, 0, 5, 1),
            (99, 101, 99, 101, 1, 4, 5, 1, 2),
        ]:
            with self.assertRaises(ValueError):
                post_only_quote(*args)
