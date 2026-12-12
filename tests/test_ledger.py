import unittest

from apthq.ledger import order_ledger


def submit(oid="b", symbol="A", side="buy", qty=5, limit=100):
    return {
        "type": "submit",
        "order_id": oid,
        "symbol": symbol,
        "side": side,
        "quantity": qty,
        "limit": limit,
    }


def fill(fid="f", oid="b", qty=2, price=99):
    return {"type": "fill", "order_id": oid, "fill_id": fid, "quantity": qty, "price": price}


def event(kind, oid="b", **fields):
    return {"type": kind, "order_id": oid, **fields}


class LedgerTests(unittest.TestCase):
    def test_shared_cash(self):
        orders = [submit(), submit("b2", "B", qty=2, limit=50)]
        out = order_ledger(601, orders, fee_bps=10)
        self.assertEqual(out["reserved_cash"], 600.6)
        self.assertEqual(out["available_cash"], 0.4)
        self.assertEqual(out["open_orders"], 2)
        with self.assertRaisesRegex(ValueError, "cash"):
            order_ledger(600, orders, fee_bps=10)

    def test_partial_buy_price_improvement(self):
        out = order_ledger(1000, [submit(), fill()], fee_bps=10)
        self.assertEqual(out["reserved_cash"], 300.3)
        self.assertEqual(out["available_cash"], 501.502)
        self.assertEqual(out["cash"], 801.802)
        self.assertEqual(out["available_units"], {"A": 2})
        self.assertEqual(out["fees"], 0.198)

    def test_pending_then_ack(self):
        path = [submit(), event("cancel"), fill()]
        pending = order_ledger(501, path, fee_bps=10)
        self.assertEqual(pending["pending_cancels"], 1)
        self.assertEqual(pending["reserved_cash"], 300.3)
        with self.assertRaisesRegex(ValueError, "cash"):
            order_ledger(501, path + [submit("b2", "B", qty=1)], fee_bps=10)
        done = order_ledger(501, path + [event("cancel_ack")], fee_bps=10)
        self.assertEqual(done["reserved_cash"], 0)
        self.assertEqual(done["cancelled_orders"], 1)
        self.assertEqual(done["holdings"]["A"], 2)
        self.assertEqual(done["pending_cancels"], 0)

    def test_sell_inventory_and_rejection(self):
        initial = {"A": 8}
        path = [submit(side="sell"), fill(price=104), event("cancel"), event("cancel_reject")]
        out = order_ledger(0, path, initial, sell_fee_bps=20)
        self.assertEqual(out["cash"], 207.584)
        self.assertEqual(out["reserved_units"]["A"], 3)
        self.assertEqual(out["available_units"]["A"], 3)
        self.assertEqual(out["cancel_rejections"], 1)
        self.assertEqual(out["pending_cancels"], 0)
        self.assertEqual(out["open_orders"], 1)
        self.assertEqual(initial, {"A": 8})
        with self.assertRaisesRegex(ValueError, "units"):
            order_ledger(0, path + [submit("s", "A", "sell", 4)], initial)
        closed = order_ledger(0, path + [event("reject")], initial)
        self.assertEqual(closed["rejected_orders"], 1)
        self.assertEqual(closed["available_units"]["A"], 6)
        self.assertEqual(closed["reserved_units"]["A"], 0)

    def test_round_trip_asymmetric_fees(self):
        path = [
            submit(),
            fill(qty=5, price=100),
            submit("s", "A", "sell"),
            fill("f2", "s", 5, 101),
        ]
        out = order_ledger(501, path, fee_bps=10, sell_fee_bps=20)
        self.assertEqual(out["fees"], 1.51)
        self.assertEqual(out["cash"], 504.49)
        self.assertEqual(out["turnover"], 1005)
        self.assertEqual(out["open_orders"], 0)
        self.assertEqual(out["filled_orders"], 2)
        self.assertEqual(out["holdings"]["A"], 0)
        out = order_ledger(500, path, fee_bps=30, buy_fee_bps=0, sell_fee_bps=0)
        self.assertEqual(out["cash"], 505)

    def test_duplicate_and_conflicting_fills(self):
        path = [submit(), fill(), fill(price=99.0), fill("f2", qty=3), fill()]
        out = order_ledger(501, path)
        self.assertEqual(out["fills"], 2)
        self.assertEqual(out["duplicate_fills"], 2)
        self.assertEqual(out["cash"], 6)
        for conflict in (fill(oid="c"), fill(qty=1), fill(price=98)):
            with self.assertRaisesRegex(ValueError, "conflicting"):
                order_ledger(501, path + [conflict])

    def test_full_fill_wins_cancel_race(self):
        path = [submit(), event("cancel"), fill(qty=5), event("cancel_ack")]
        out = order_ledger(500, path)
        self.assertEqual(out["filled_orders"], 1)
        self.assertEqual(out["cancelled_orders"], 0)
        self.assertEqual(out["late_cancel_replies"], 1)
        self.assertEqual(out["reserved_cash"], 0)
        self.assertEqual(out["available_units"]["A"], 5)

    def test_cancel_retries(self):
        path = [submit(), event("cancel"), event("cancel_reject")]
        with self.assertRaises(ValueError):
            order_ledger(500, path + [event("cancel")])
        path.append(event("cancel", cancel_id="retry"))
        with self.assertRaisesRegex(ValueError, "unmatched"):
            order_ledger(500, path + [event("cancel_ack")])
        done = order_ledger(500, path + [event("cancel_ack", cancel_id="retry")])
        self.assertEqual(done["open_orders"], 0)
        self.assertEqual(done["available_cash"], 500)

    def test_no_rounding_dust(self):
        buys = [submit(qty=3, limit=0.1)] + [fill(str(i), qty=1, price=0.1) for i in range(3)]
        out = order_ledger(0.3003, buys, fee_bps=10)
        self.assertEqual(out["cash"], 0)
        self.assertEqual(out["reserved_cash"], 0)
        self.assertEqual(out["fees"], 0.0003)

    def test_bad_events(self):
        for path in (
            [submit(), submit()],
            [submit(), event("reject"), submit()],
            [submit(), event("cancel_ack")],
            [submit(), event("cancel"), event("cancel")],
            [submit(), event("cancel"), event("cancel_ack"), fill()],
            [fill()],
            [submit(), fill(qty=6)],
            [submit(), fill(price=101)],
            [submit(side="sell"), fill(price=99)],
            [submit(qty=True)],
            [event("unknown")],
            [submit(), event("reject", price=9)],
            [submit(oid="")],
            [submit(limit=float("nan"))],
        ):
            with self.subTest(path=path), self.assertRaises(ValueError):
                order_ledger(500, path, {"A": 5})
        for opts in (
            {"holdings": {"X": -1}},
            {"fee_bps": 10000},
            {"sell_fee_bps": -1},
            {"holdings": {str(i): 0 for i in range(129)}},
        ):
            with self.assertRaises(ValueError):
                order_ledger(0, [], **opts)
        with self.assertRaises(ValueError):
            order_ledger(0, [{}] * 10001)
