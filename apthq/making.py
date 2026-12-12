"""Passive price-time replay. Local reading: Quant chapter 15,
Order book and market making, sections 6–8. Original implementation.
"""

import math
from bisect import bisect_left, bisect_right
from fractions import Fraction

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
    clock="event",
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
    if clock not in ("event", "market", "timestamp"):
        raise ValueError("expected event, market or timestamp clock")
    market, times, market_times = [], [], []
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
        if clock == "timestamp":
            time = Fraction(str(_numbers([event.get("timestamp")])[0]))
            if times and time < times[-1]:
                raise ValueError("timestamps must be nondecreasing")
            times.append(time)
        if kind in ("mark", "trade", "reduce"):
            market.append(index)
            if clock == "timestamp":
                market_times.append(time)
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
        fill["markout_event"] = {}
        at = fill["event"]
        next_market = bisect_right(market, at)
        for h in horizons:
            key = str(h)
            future = at + h
            if clock != "event":
                if clock == "timestamp":
                    slot = bisect_left(market_times, times[at] + h, lo=next_market)
                else:
                    slot = next_market + h - 1
                future = market[slot] if slot < len(market) else len(mids)
            fill["markout_event"][key] = future if future < len(mids) else None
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
        "markout_clock": clock,
        "censored_units": {k: filled - n for k, n in counts.items()},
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


def post_only_quote(
    bid,
    ask,
    best_bid,
    best_ask,
    tick,
    position,
    inventory_limit,
    quantity,
    pending_buy=0,
    pending_sell=0,
):
    """Drop marketable prices and reserve worst-case inventory independently per side."""
    _market_units(inventory_limit)
    _market_units(quantity)
    _market_units(pending_buy, 0)
    _market_units(pending_sell, 0)
    if type(position) is not int:
        raise ValueError("integer position required")
    buy_room = inventory_limit - position - pending_buy
    sell_room = inventory_limit + position - pending_sell
    if min(buy_room, sell_room) < 0:
        raise ValueError("existing position and orders breach inventory limit")
    if min(_numbers([best_bid, best_ask, tick])) <= 0 or best_bid >= best_ask:
        raise ValueError("positive tick and uncrossed book required")
    quantum = Fraction(str(tick))
    for price in (best_bid, best_ask, bid, ask):
        if price is not None and (_numbers([price])[0] <= 0 or Fraction(str(price)) % quantum):
            raise ValueError("each quote and touch must be positive and on tick")
    if bid is not None and ask is not None and bid >= ask:
        raise ValueError("own quotes would lock or cross")
    buy = min(quantity, buy_room) if bid is not None and bid < best_ask else 0
    sell = min(quantity, sell_room) if ask is not None and ask > best_bid else 0
    return {
        "bid": bid if buy else None,
        "ask": ask if sell else None,
        "bid_units": buy,
        "ask_units": sell,
    }


def quote_calibration(observations):
    """Poisson fit of A exp(−k distance), weighting every live interval by its duration.

    The exponential form follows Avellaneda & Stoikov, consulted online at
    https://math.nyu.edu/~avellane/HighFrequencyTrading.pdf
    Profile out A and solve the monotone distance score for nonnegative k.
    """
    if not isinstance(observations, (tuple, list)) or not 1 <= len(observations) <= 10000:
        raise ValueError("supply 1..10000 live quote observations")
    rows = []
    for row in observations:
        if not isinstance(row, dict) or row.keys() != {"distance", "exposure", "fills"}:
            raise ValueError("need distance, exposure and fills for every interval")
        d, t = _numbers([row["distance"], row["exposure"]])
        n = _market_units(row["fills"], 0)
        if not 0 <= d <= 1e12 or not 1e-12 <= t <= 1e12 or n > 10**12:
            raise ValueError("distance and fills in [0,1e12], exposure in [1e-12,1e12]")
        rows.append((d, t, n))
    total = sum(n for _, _, n in rows)
    exposure = math.fsum(t for _, t, _ in rows)
    result = {
        "observations": len(rows),
        "no_fill_observations": sum(n == 0 for _, _, n in rows),
        "fills": total,
        "exposure": exposure,
        "amplitude": None,
        "intensity": None,
    }
    if not total:
        return dict(result, status="no_fills", amplitude=0.0)
    # Shifting to the nearest quote avoids exponent underflow in the denominator.
    origin = min(d for d, _, _ in rows)
    shifted = [(d - origin, t, n) for d, t, n in rows]
    span = max(d for d, _, _ in shifted)
    if not span:
        return dict(result, status="single_distance")
    if min(d for d, _, _ in shifted if d) < 1e-12:
        raise ValueError("rescale distances to distinguish them from the nearest quote")
    observed = math.fsum(d * n for d, _, n in shifted) / total
    if not observed:
        return dict(result, status="unbounded_decay")

    def score(k):
        return math.fsum((d - observed) * t * math.exp(-k * d) for d, t, _ in shifted)

    k = 0.0
    if score(0) > 0:
        lo, hi = 0.0, 1.0 / span
        for _ in range(96):
            if score(hi) <= 0:
                break
            hi *= 2
        for _ in range(64):
            k = (lo + hi) * 0.5
            if score(k) > 0:
                lo = k
            else:
                hi = k
        k = (lo + hi) * 0.5
    effective = math.fsum(t * math.exp(-k * d) for d, t, _ in shifted)
    log_a = math.log(total / effective) + k * origin
    try:
        amplitude = math.exp(log_a)
    except OverflowError:
        amplitude = None
    return dict(
        result,
        status="ok" if k else "flat_boundary",
        intensity=k,
        amplitude=amplitude,
        log_amplitude=log_a,
    )
