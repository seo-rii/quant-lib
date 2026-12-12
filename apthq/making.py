"""Passive price-time replay. Local pre-event reading: Quant chapter 15,
Order book and market making, sections 6–8. Original implementation.
"""

import math

from .metrics import _numbers


def _market_units(units, minimum=1):
    if type(units) is not int or units < minimum:
        raise ValueError("invalid integer quantity")
    return units


def passive_replay(
    events,
    inventory_limit,
    maker_bps=0.0,
    cancel_fraction=0.0,
    horizons=(1, 5),
    initial_cash=0.0,
):
    """Replay one instrument. Events provide the resting side and the current mid.

    One own order per level. A reduce event is external cancellation volume.
    Future mids enter only the final, retrospective markout calculation.
    """
    _market_units(inventory_limit)
    _numbers([maker_bps, cancel_fraction, initial_cash])
    horizons = tuple(_market_units(h) for h in horizons)
    if not 0 <= cancel_fraction <= 1 or len(set(horizons)) != len(horizons) or not events:
        raise ValueError("need events, a cancellation fraction in [0,1] and unique horizons")
    levels, active, seen = {}, {}, set()
    pending = {"buy": 0, "sell": 0}
    fills, mids = [], []
    cash, fees = initial_cash, 0.0
    position = peak = placed = filled = cancelled = 0
    for index, event in enumerate(events):
        if not isinstance(event, dict):
            raise ValueError("expected an event object")
        kind = event.get("kind")
        mid = _numbers([event.get("mid")])[0]
        if mid <= 0:
            raise ValueError("mid must be positive")
        mids.append(mid)
        if kind == "mark":
            continue
        oid = event.get("id")
        if kind in ("place", "cancel") and (not isinstance(oid, str) or not oid):
            raise ValueError("missing order id")
        if kind == "cancel":
            if oid not in active:
                raise ValueError("no live order to cancel")
            order = active.pop(oid)
            del levels[order["side"], order["price"]]
            pending[order["side"]] -= order["remaining"]
            cancelled += order["remaining"]
            continue
        if kind not in ("place", "reduce", "trade"):
            raise ValueError("unknown event kind")
        side = event.get("side")
        price = _numbers([event.get("price")])[0]
        units = _market_units(event.get("units"))
        if side not in ("buy", "sell") or price <= 0:
            raise ValueError("need resting side and positive price")
        sign = 1 if side == "buy" else -1
        level = (side, price)
        if kind == "place":
            if oid in seen or level in levels or sign * (mid - price) <= 0:
                raise ValueError("duplicate id, occupied level or non-passive price")
            if sign * position + pending[side] + units > inventory_limit:
                raise ValueError("inventory limit including outstanding orders")
            ahead = _market_units(event.get("ahead"), 0)
            seen.add(oid)
            pending[side] += units
            placed += units
            active[oid] = levels[level] = {
                "id": oid,
                "side": side,
                "price": price,
                "remaining": units,
                "ahead": ahead,
            }
            continue
        if level not in levels:
            continue
        order = levels[level]
        if kind == "reduce":
            order["ahead"] = max(0, order["ahead"] - math.floor(units * cancel_fraction))
            continue
        before = min(order["ahead"], units)
        order["ahead"] -= before
        take = min(units - before, order["remaining"])
        if not take:
            continue
        order["remaining"] -= take
        pending[side] -= take
        filled += take
        position += sign * take
        peak = max(peak, abs(position))
        fee = take * price * maker_bps / 10000
        fees += fee
        cash -= sign * take * price + fee
        fills.append(
            {
                "id": order["id"],
                "event": index,
                "price": price,
                "side": side,
                "units": take,
                "spread_capture": sign * (mid - price),
            }
        )
        if not order["remaining"]:
            del active[order["id"]], levels[level]
    sums = {str(h): 0.0 for h in horizons}
    counts = {str(h): 0 for h in horizons}
    for fill in fills:
        sign = 1 if fill["side"] == "buy" else -1
        fill["markout"] = {}
        for h in horizons:
            key = str(h)
            future = fill["event"] + h
            value = None
            if future < len(mids):
                value = sign * (mids[future] - fill["price"])
                sums[key] += value * fill["units"]
                counts[key] += fill["units"]
            fill["markout"][key] = value
    return {
        "cash": cash,
        "position": position,
        "fees": fees,
        "pnl": cash + position * mids[-1] - initial_cash,
        "placed_units": placed,
        "filled_units": filled,
        "cancelled_units": cancelled,
        "peak_inventory": peak,
        "fill_ratio": filled / placed if placed else 0.0,
        "open_orders": list(active.values()),
        "fills": fills,
        "markouts": {k: v / counts[k] if counts[k] else None for k, v in sums.items()},
        "markout_units": counts,
    }


def hedge_order(
    spot_units,
    spot,
    future,
    beta=1.0,
    spot_multiplier=1.0,
    future_multiplier=1.0,
    filled=0,
    limit=1000000,
    band=0.0,
):
    """Integer futures hedge. Local quant chapter 15 §4. Residuals use cash exposure."""
    if (
        type(spot_units) is not int
        or type(filled) is not int
        or abs(filled) > _market_units(limit, 0)
    ):
        raise ValueError("invalid integer holdings or limit")
    if (
        min(_numbers([spot, future, spot_multiplier, future_multiplier])) <= 0
        or _numbers([band, beta])[0] < 0
    ):
        raise ValueError("positive prices/multipliers and nonnegative cash band required")
    exposure = spot_units * spot_multiplier * spot * beta
    contract = future * future_multiplier
    target = -exposure / contract
    before = exposure + filled * contract
    desired = filled if abs(before) <= band else max(-limit, min(limit, round(target)))
    return {
        "continuous": target,
        "target": desired,
        "order": desired - filled,
        "residual": before,
        "if_filled_residual": exposure + desired * contract,
    }
