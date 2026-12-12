"""Long-only, immediate settlement ledger for one offline, ordered event session.

Original pre-event implementation. Local quant study notes, chapters 8 (execution
and operations) and 18 (market data and trading systems), motivated partial fills,
event deduplication, stale IDs and explicit reservation invariants.
"""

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


def order_ledger(
    initial_cash, events, holdings=None, fee_bps=0.0, buy_fee_bps=None, sell_fee_bps=None
):
    """Reserve per-order resources before applying ordered, externally supplied fills.

    Every call replays a complete session from the supplied balances. Unknown or
    conflicting events stop replay. A pending cancellation does not release resources.
    """
    if not isinstance(events, (list, tuple)) or len(events) > 10000:
        raise ValueError("need a sequence of up to 10000 events")
    if holdings is None:
        holdings = {}
    if not isinstance(holdings, dict) or len(holdings) > 128:
        raise ValueError("supply holdings for up to 128 symbols")
    units = {_ledger_id(k): _ledger_units(q, 0) for k, q in holdings.items()}
    locked = {k: 0 for k in units}
    cash = _ledger_amount(initial_cash)
    base = _ledger_rate(fee_bps)
    buy_fee = base if buy_fee_bps is None else _ledger_rate(buy_fee_bps)
    sell_fee = base if sell_fee_bps is None else _ledger_rate(sell_fee_bps)
    reserved = fees = turnover = Fraction(0)
    live, fills, pending, raced = {}, {}, {}, {}
    seen, requests = set(), {}
    filled = cancelled = rejected = refused = duplicates = late = 0

    for i, event in enumerate(events):
        if not isinstance(event, dict):
            raise ValueError(f"event {i} must be an object")
        kind = event.get("type")
        oid = _ledger_id(event.get("order_id"))
        fields = {"type", "order_id"}
        if kind == "submit":
            fields.update(("symbol", "quantity", "side", "limit"))
        elif kind == "fill":
            fields.update(("fill_id", "quantity", "price"))
        elif kind in ("cancel", "cancel_ack", "cancel_reject"):
            if "cancel_id" in event:
                fields.add("cancel_id")
        elif kind != "reject":
            raise ValueError(f"unknown event type at event {i}")
        if event.keys() != fields:
            raise ValueError(f"unexpected or missing fields for {kind} at event {i}")

        if kind == "submit":
            if oid in seen:
                raise ValueError(f"order ID already used at event {i}")
            symbol = _ledger_id(event["symbol"])
            side = event["side"]
            if side not in ("buy", "sell"):
                raise ValueError(f"invalid side at event {i}")
            qty = _ledger_units(event["quantity"])
            limit = _ledger_amount(event["limit"], True)
            if symbol not in units:
                if len(units) >= 128:
                    raise ValueError("too many distinct symbols")
                units[symbol] = locked[symbol] = 0
            if side == "buy":
                cost = qty * limit * (1 + buy_fee)
                if cost > cash - reserved:
                    raise ValueError(f"insufficient available cash at event {i}")
                reserved += cost
            else:
                if qty > units[symbol] - locked[symbol]:
                    raise ValueError(f"insufficient available units at event {i}")
                locked[symbol] += qty
            seen.add(oid)
            live[oid] = (symbol, side, qty, limit)
            continue

        if kind == "fill":
            fid = _ledger_id(event["fill_id"])
            qty = _ledger_units(event["quantity"])
            price = _ledger_amount(event["price"], True)
            signature = (oid, qty, price)
            if fid in fills:
                if fills[fid] != signature:
                    raise ValueError(f"conflicting fill ID at event {i}")
                duplicates += 1
                continue

        if kind in ("cancel", "cancel_ack", "cancel_reject"):
            cid = _ledger_id(event["cancel_id"]) if "cancel_id" in event else None
            if kind != "cancel" and oid in raced and raced[oid] == cid:
                del raced[oid]
                late += 1
                continue

        if oid not in live:
            raise ValueError(f"unknown or closed order at event {i}")
        symbol, side, remaining, limit = live[oid]
        if kind == "cancel":
            if oid in pending or (oid in requests and (cid is None or cid in requests[oid])):
                raise ValueError(f"duplicate or pending cancellation at event {i}")
            pending[oid] = cid
            requests.setdefault(oid, set()).add(cid)
            continue

        if kind in ("cancel_ack", "cancel_reject"):
            if oid not in pending or pending[oid] != cid:
                raise ValueError(f"unmatched cancellation reply at event {i}")
            del pending[oid]
            if kind == "cancel_reject":
                refused += 1
                continue

        # A fill consumes its own units. An acknowledged cancellation or
        # exchange rejection releases only the outstanding unfilled balance.
        release = qty if kind == "fill" else remaining
        if release > remaining:
            raise ValueError(f"overfill at event {i}")
        if side == "buy":
            reserved -= release * limit * (1 + buy_fee)
        else:
            locked[symbol] -= release
        if kind == "fill":
            if (side == "buy" and price > limit) or (side == "sell" and price < limit):
                raise ValueError(f"fill outside limit at event {i}")
            value = qty * price
            fee = value * (buy_fee if side == "buy" else sell_fee)
            turnover += value
            fees += fee
            cash += (value if side == "sell" else -value) - fee
            units[symbol] += qty if side == "buy" else -qty
            fills[fid] = signature
            if qty < remaining:
                live[oid] = (symbol, side, remaining - qty, limit)
                continue
            filled += 1
        elif kind == "reject":
            rejected += 1
        else:
            cancelled += 1
        del live[oid]
        if oid in pending:
            raced[oid] = pending.pop(oid)

    return {
        "cash": float(cash),
        "reserved_cash": float(reserved),
        "available_cash": float(cash - reserved),
        "holdings": units,
        "reserved_units": locked,
        "available_units": {k: q - locked[k] for k, q in units.items()},
        "fees": float(fees),
        "turnover": float(turnover),
        "submitted": len(seen),
        "open_orders": len(live),
        "pending_cancels": len(pending),
        "filled_orders": filled,
        "cancelled_orders": cancelled,
        "rejected_orders": rejected,
        "cancel_rejections": refused,
        "fills": len(fills),
        "duplicate_fills": duplicates,
        "late_cancel_replies": late,
    }
