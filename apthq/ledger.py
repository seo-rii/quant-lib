"""Long-only, immediate settlement ledger for one offline, ordered event session.

Original implementation. Local quant study notes, chapters 8 (execution
and operations) and 18 (market data and trading systems), motivated partial fills,
event deduplication, stale IDs and explicit reservation invariants.
"""

import hashlib
import json
import math
from fractions import Fraction


def _ledger_id(value):
    if not isinstance(value, str) or not value.strip() or len(value) > 256:
        raise ValueError("IDs and symbols need 1..256 characters and cannot be blank")
    return value


def _ledger_units(value, minimum=1):
    if type(value) is not int or not minimum <= value <= 10**12:
        raise ValueError("invalid integer units, maximum 10^12 per input")
    return value


def _ledger_amount(value, positive=False):
    # Capture the input decimal spelling, including nonintegral bps. Keep exact
    # accounting until the summary so releasing the final unit leaves no dust.
    if type(value) not in (int, float) or not 0 <= value <= 1e30 or not math.isfinite(value):
        raise ValueError("need a nonnegative finite amount up to 1e30")
    if positive and not value:
        raise ValueError("price must be positive")
    return Fraction(str(value))


def _ledger_rate(bps):
    rate = _ledger_amount(bps) / 10000
    if rate >= 1:
        raise ValueError("fee must be in [0,10000) bps")
    return rate


def _ledger_digest(state):
    data = json.dumps(state, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode()).hexdigest()


class OrderLedger:
    """Single-writer, long-only ledger. Each accepted event is one atomic transition.

    The cancel race and price corrections draw on the online FIX order state model.
    https://www.fixtrading.org/wp-content/uploads/download-manager-files/FIX-Latest-as-of-EP284-Order-State-Changes.pdf
    """

    def __init__(
        self, initial_cash, holdings=None, fee_bps=0.0, buy_fee_bps=None, sell_fee_bps=None
    ):
        holdings = {} if holdings is None else holdings
        if not isinstance(holdings, dict) or len(holdings) > 128:
            raise ValueError("supply holdings for up to 128 symbols")
        self._units = {_ledger_id(k): _ledger_units(q, 0) for k, q in holdings.items()}
        self._locked = {k: 0 for k in self._units}
        self._cash = _ledger_amount(initial_cash)
        base = _ledger_rate(fee_bps)
        self._buy = base if buy_fee_bps is None else _ledger_rate(buy_fee_bps)
        self._sell = base if sell_fee_bps is None else _ledger_rate(sell_fee_bps)
        self._reserved = self._fees = self._turnover = Fraction(0)
        self._orders, self._fills, self._pending, self._raced = {}, {}, {}, {}
        self._requests, self._superseded = set(), set()
        self._count = 0
        self._stats = {
            "open_orders": 0,
            "filled_orders": 0,
            "cancelled_orders": 0,
            "rejected_orders": 0,
            "cancel_rejections": 0,
            "fills": 0,
            "duplicate_fills": 0,
            "late_cancel_replies": 0,
            "corrected_fills": 0,
        }

    def apply(self, event):
        """Validate and apply one event. A rejected event leaves all state unchanged."""
        if self._count >= 10000:
            raise ValueError("maximum 10000 events per session")
        if not isinstance(event, dict):
            raise ValueError("expected an event object")
        kind = event.get("type")
        oid = _ledger_id(event.get("order_id"))
        fields = {"type", "order_id"}
        if kind == "submit":
            fields.update(("symbol", "quantity", "side", "limit"))
        elif kind == "fill":
            fields.update(("fill_id", "quantity", "price"))
        elif kind == "correct_fill":
            fields.update(("fill_id", "ref_fill_id", "price"))
        elif kind in ("cancel", "cancel_ack", "cancel_reject"):
            if "cancel_id" in event:
                fields.add("cancel_id")
        elif kind != "reject":
            raise ValueError("unknown event type")
        if event.keys() != fields:
            raise ValueError(f"unexpected or missing fields for {kind}")

        if kind == "submit":
            self._submit(oid, event)
        elif kind in ("fill", "correct_fill"):
            self._fill(oid, event)
        else:
            self._cancel(oid, event)
        self._count += 1
        return self.summary()

    def _submit(self, oid, event):
        if oid in self._orders:
            raise ValueError("order ID already used")
        symbol = _ledger_id(event["symbol"])
        side = event["side"]
        if side not in ("buy", "sell"):
            raise ValueError("invalid side")
        qty = _ledger_units(event["quantity"])
        limit = _ledger_amount(event["limit"], True)
        if symbol not in self._units and len(self._units) >= 128:
            raise ValueError("too many distinct symbols")
        if side == "buy":
            cost = qty * limit * (1 + self._buy)
            if cost > self._cash - self._reserved:
                raise ValueError("insufficient available cash")
            self._reserved += cost
            self._units.setdefault(symbol, 0)
            self._locked.setdefault(symbol, 0)
        else:
            if qty > self._units.get(symbol, 0) - self._locked.get(symbol, 0):
                raise ValueError("insufficient available units")
            self._locked[symbol] += qty
        self._orders[oid] = (symbol, side, qty, limit)
        self._stats["open_orders"] += 1

    def _live(self, oid):
        if oid not in self._orders or not self._orders[oid][2]:
            raise ValueError("unknown or closed order")
        return self._orders[oid]

    def _release(self, oid, qty, reason):
        symbol, side, remaining, limit = self._orders[oid]
        if side == "buy":
            self._reserved -= qty * limit * (1 + self._buy)
        else:
            self._locked[symbol] -= qty
        self._orders[oid] = (symbol, side, remaining - qty, limit)
        if qty == remaining:
            self._stats["open_orders"] -= 1
            self._stats[reason] += 1
            if oid in self._pending:
                self._raced[oid] = self._pending.pop(oid)

    def _cancel(self, oid, event):
        kind = event["type"]
        cid = _ledger_id(event["cancel_id"]) if "cancel_id" in event else None
        if (
            kind in ("cancel_ack", "cancel_reject")
            and oid in self._raced
            and self._raced[oid] == cid
        ):
            del self._raced[oid]
            self._stats["late_cancel_replies"] += 1
            return
        remaining = self._live(oid)[2]
        if kind == "reject":
            self._release(oid, remaining, "rejected_orders")
        elif kind == "cancel":
            if oid in self._pending or (oid, cid) in self._requests:
                raise ValueError("duplicate or pending cancellation")
            # The anonymous ID is a sentinel for any previous cancellation.
            self._requests.add((oid, None))
            self._requests.add((oid, cid))
            self._pending[oid] = cid
        else:
            if oid not in self._pending or self._pending[oid] != cid:
                raise ValueError("unmatched cancellation reply")
            del self._pending[oid]
            if kind == "cancel_reject":
                self._stats["cancel_rejections"] += 1
            else:
                self._release(oid, remaining, "cancelled_orders")

    def _fill(self, oid, event):
        fid = _ledger_id(event["fill_id"])
        price = _ledger_amount(event["price"], True)
        ref = None
        if event["type"] == "correct_fill":
            ref = _ledger_id(event["ref_fill_id"])
            if ref not in self._fills or self._fills[ref][0] != oid:
                raise ValueError("unknown correction reference")
            _, qty, old_price, _ = self._fills[ref]
        else:
            qty = _ledger_units(event["quantity"])
            old_price = Fraction(0)
        signature = (oid, qty, price, ref)
        if fid in self._fills:
            if self._fills[fid] != signature:
                raise ValueError("conflicting fill ID")
            self._stats["duplicate_fills"] += 1
            return
        if ref in self._superseded:
            raise ValueError("stale correction reference")
        symbol, side, remaining, limit = self._orders[oid] if ref else self._live(oid)
        if not ref and qty > remaining:
            raise ValueError("overfill")
        if (side == "buy" and price > limit) or (side == "sell" and price < limit):
            raise ValueError("fill outside limit")
        value = qty * (price - old_price)
        fee = value * (self._buy if side == "buy" else self._sell)
        change = (value if side == "sell" else -value) - fee
        # A price correction can reclaim already-spent cash. Reject before
        # changing any fields, including the ID and reservation registers.
        if ref and self._cash + change < self._reserved:
            raise ValueError("insufficient available cash for correction")
        if ref:
            self._superseded.add(ref)
            self._stats["corrected_fills"] += 1
        else:
            self._release(oid, qty, "filled_orders")
            self._units[symbol] += qty if side == "buy" else -qty
            self._stats["fills"] += 1
        self._turnover += value
        self._fees += fee
        self._cash += change
        self._fills[fid] = signature

    def summary(self):
        """Return detached balances and counts, converting money to float here only."""
        return {
            "cash": float(self._cash),
            "reserved_cash": float(self._reserved),
            "available_cash": float(self._cash - self._reserved),
            "holdings": self._units.copy(),
            "reserved_units": self._locked.copy(),
            "available_units": {k: q - self._locked[k] for k, q in self._units.items()},
            "fees": float(self._fees),
            "turnover": float(self._turnover),
            "submitted": len(self._orders),
            "pending_cancels": len(self._pending),
            **self._stats,
        }

    def snapshot(self):
        """Detached, versioned JSON state for trusted local checkpoints."""
        state = {
            "version": 1,
            "count": self._count,
            "stats": self._stats.copy(),
            "cash": str(self._cash),
            "reserved": str(self._reserved),
            "fees": str(self._fees),
            "turnover": str(self._turnover),
            "buy": str(self._buy),
            "sell": str(self._sell),
            "units": self._units.copy(),
            "locked": self._locked.copy(),
            "pending": self._pending.copy(),
            "raced": self._raced.copy(),
            "requests": sorted([o, c] for o, c in self._requests if c is not None),
            "requested": sorted(o for o, c in self._requests if c is None),
            "orders": {o: [s, d, q, str(p)] for o, (s, d, q, p) in self._orders.items()},
            "fills": {f: [o, q, str(p), r] for f, (o, q, p, r) in self._fills.items()},
        }
        return {"state": state, "sha256": _ledger_digest(state)}

    @classmethod
    def restore(cls, snapshot):
        """Resume a trusted local snapshot without replaying any events."""
        try:
            s = snapshot["state"]
            if s["version"] != 1 or _ledger_digest(s) != snapshot["sha256"]:
                raise ValueError("incorrect version or checksum")
            obj = cls(0)
            obj._count, obj._stats = s["count"], s["stats"].copy()
            obj._cash, obj._reserved = Fraction(s["cash"]), Fraction(s["reserved"])
            obj._fees, obj._turnover = Fraction(s["fees"]), Fraction(s["turnover"])
            obj._buy, obj._sell = Fraction(s["buy"]), Fraction(s["sell"])
            obj._units, obj._locked = s["units"].copy(), s["locked"].copy()
            obj._pending, obj._raced = s["pending"].copy(), s["raced"].copy()
            obj._requests = {(o, c) for o, c in s["requests"]}
            obj._requests.update((o, None) for o in s["requested"])
            obj._orders = {o: (k, d, q, Fraction(p)) for o, (k, d, q, p) in s["orders"].items()}
            obj._fills = {f: (o, q, Fraction(p), r) for f, (o, q, p, r) in s["fills"].items()}
            obj._superseded = {r for _, _, _, r in obj._fills.values() if r is not None}
        except (AttributeError, KeyError, TypeError, ValueError, ZeroDivisionError) as exc:
            raise ValueError("invalid ledger checkpoint") from exc
        return obj


def order_ledger(
    initial_cash, events, holdings=None, fee_bps=0.0, buy_fee_bps=None, sell_fee_bps=None
):
    """Batch interface over the same transition used by OrderLedger.apply."""
    if not isinstance(events, (list, tuple)) or len(events) > 10000:
        raise ValueError("need a sequence of up to 10000 events")
    ledger = OrderLedger(initial_cash, holdings, fee_bps, buy_fee_bps, sell_fee_bps)
    for i, event in enumerate(events):
        try:
            ledger.apply(event)
        except ValueError as exc:
            raise ValueError(f"{exc} at event {i}") from exc
    return ledger.summary()
