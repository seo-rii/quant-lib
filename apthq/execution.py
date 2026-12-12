"""Discrete order helpers. Book rows are [price, units] from best to worst.
Adapted independently after reading these pre-event public web sources:
Cont, Kukanov & Stoikov https://arxiv.org/abs/1011.6402
Avellaneda & Stoikov https://math.nyu.edu/~avellane/HighFrequencyTrading.pdf
"""

import math
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal

from .metrics import _numbers


def _book_side(levels, bid):
    last = None
    for px, units in levels:
        if _numbers([px])[0] <= 0 or type(units) is not int or units <= 0:
            raise ValueError("need positive price and positive integer depth")
        if last is not None and (px >= last if bid else px <= last):
            raise ValueError("expected strict best-to-worst order")
        last = px


def book_features(bids, asks, previous=None):
    """Depth imbalance, top weighted mid, and optional event order flow imbalance.

    previous is [bid, bid_size, ask, ask_size] at the preceding observation.
    """
    _book_side(bids, True)
    _book_side(asks, False)
    if not bids or not asks or bids[0][0] >= asks[0][0]:
        raise ValueError("two nonempty uncrossed sides required")
    (b, x), (a, y) = bids[0], asks[0]
    buy, sell = sum(q for _, q in bids), sum(q for _, q in asks)
    mid = (a + b) / 2
    flow = None
    if previous is not None:
        b0, x0, a0, y0 = previous
        _book_side([(b0, x0)], True)
        _book_side([(a0, y0)], False)
        if b0 >= a0:
            raise ValueError("crossed previous quote")
        flow = (b >= b0) * x - (b <= b0) * x0 - (a <= a0) * y + (a >= a0) * y0
    return {
        "mid": mid,
        "spread": a - b,
        "spread_bps": (a - b) / mid * 10000,
        "weighted_mid": (a * x + b * y) / (x + y),
        "top_imbalance": (x - y) / (x + y),
        "depth_imbalance": (buy - sell) / (buy + sell),
        "ofi": flow,
    }


def sweep(levels, quantity, limit=None, fee_bps=0.0):
    """Positive quantity consumes asks, negative consumes bids. Unfilled units cancel."""
    if type(quantity) is not int or not quantity or _numbers([fee_bps])[0] < 0:
        raise ValueError("nonzero signed integer quantity and nonnegative fee required")
    if limit is not None and _numbers([limit])[0] <= 0:
        raise ValueError("limit must be positive")
    sign = 1 if quantity > 0 else -1
    _book_side(levels, sign < 0)
    left, notional, fills = abs(quantity), 0.0, []
    for price, available in levels:
        if not left or (limit is not None and sign * (price - limit) > 0):
            break
        take = min(left, available)
        left -= take
        notional += price * take
        fills.append([price, sign * take])
    filled = abs(quantity) - left
    fee = notional * fee_bps / 10000
    return {
        "filled": sign * filled,
        "remaining": sign * left,
        "vwap": notional / filled if filled else None,
        "fee": fee,
        "cash_delta": -sign * notional - fee,
        "fills": fills,
    }


def maker_quote(
    mid, inventory, sigma, horizon, gamma, intensity, tick, inventory_limit, edge=0.0
):
    """Inventory skew with exponential fill approximation. Sigma is absolute price/sqrt(time)."""
    if (
        min(_numbers([mid, gamma, intensity, tick, inventory_limit])) <= 0
        or min(_numbers([sigma, horizon])) < 0
    ):
        raise ValueError("positive market parameters and nonnegative sigma/horizon required")
    _numbers([inventory, edge])
    risk = gamma * sigma**2 * horizon
    fair = mid + edge - inventory * risk
    width = risk / 2 + math.log1p(gamma / intensity) / gamma
    quantum = Decimal(str(tick))

    def rounded(price, mode):
        return float((Decimal(str(price)) / quantum).to_integral_value(rounding=mode) * quantum)

    bid = rounded(fair - width, ROUND_FLOOR)
    ask = rounded(fair + width, ROUND_CEILING)
    return {
        "reservation": fair,
        "half_spread": width,
        "bid": bid if inventory < inventory_limit and bid > 0 else None,
        "ask": ask if inventory > -inventory_limit and ask > 0 else None,
    }


def target_order(
    equity, cash, position, weight, bid, ask, max_units, lot=1, fee_bps=0.0, allow_short=False
):
    """One signed order at the touch. No open orders, cash borrowing or impact."""
    if any(type(x) is not int for x in (position, lot, max_units)) or lot <= 0 or max_units < 0:
        raise ValueError("integer position, positive lot and nonnegative unit limit required")
    if (
        min(_numbers([equity, bid, ask])) <= 0
        or bid >= ask
        or min(_numbers([cash, fee_bps])) < 0
    ):
        raise ValueError("need positive equity and uncrossed quotes, nonnegative cash/fees")
    if abs(_numbers([weight])[0]) > 1 or (not allow_short and min(weight, position) < 0):
        raise ValueError("invalid weight or short")
    if abs(position) > max_units:
        raise ValueError("initial position exceeds limit")
    target = max(-max_units, min(max_units, math.trunc(equity * weight / ((ask + bid) / 2))))
    delta = target - position
    if delta > 0:
        delta = min(delta, math.floor(cash / (ask * (1 + fee_bps / 10000))))
    units = (1 if delta >= 0 else -1) * (abs(delta) // lot) * lot
    return {
        "quantity": units,
        "limit": (ask if units > 0 else bid) if units else None,
        "if_filled": position + units,
    }


def schedule(quantity, volumes):
    """Integer slices by largest remainder. Equal volumes give a TWAP schedule."""
    if type(quantity) is not int:
        raise ValueError("signed integer quantity required")
    if not volumes or any(type(x) is not int or x < 0 for x in volumes) or not sum(volumes):
        raise ValueError("need integer expected volumes >= 0 with positive sum")
    total = sum(volumes)
    parts = [divmod(abs(quantity) * v, total) for v in volumes]
    units = [x for x, _ in parts]
    for i in sorted(range(len(parts)), key=lambda i: -parts[i][1])[
        : abs(quantity) - sum(units)
    ]:
        units[i] += 1
    return units if quantity >= 0 else [-x for x in units]


def replay_book(snapshots, targets, cash, max_units, lag=1, fee_bps=0.0, allow_short=False):
    """Immediate-or-cancel execution of delayed target inventory on fresh depth.

    Time-ordered dicts contain bids and asks. Each target has integer units
    and an optional limit submitted alongside it. Mark at mid, no forced exit.
    """
    if type(max_units) is not int or max_units < 0 or type(lag) is not int or lag < 0:
        raise ValueError("nonnegative integer max_units and lag required")
    if not snapshots or len(snapshots) != len(targets):
        raise ValueError("need one target for every snapshot")
    if _numbers([cash])[0] <= 0 or not 0 <= _numbers([fee_bps])[0] < 10000:
        raise ValueError("positive cash and fee in [0,10000) bps required")
    for order in targets:
        q = order["units"]
        if type(q) is not int or abs(q) > max_units or (q < 0 and not allow_short):
            raise ValueError("invalid target inventory")
        if "limit" in order and _numbers([order["limit"]])[0] <= 0:
            raise ValueError("positive limit required")
    position, fees, requested, traded = 0, 0.0, 0, 0
    equity, trades = [cash], []
    for t, book in enumerate(snapshots):
        bids, asks = book["bids"], book["asks"]
        mid = book_features(bids, asks)["mid"]
        if t >= lag:
            instruction = targets[t - lag]
            delta = instruction["units"] - position
            if delta:
                fill = sweep(
                    asks if delta > 0 else bids, delta, instruction.get("limit"), fee_bps
                )
                if cash + fill["cash_delta"] < -1e-10:
                    raise ValueError("insufficient cash for fills at event %d" % t)
                cash += fill["cash_delta"]
                position += fill["filled"]
                requested += abs(delta)
                traded += abs(fill["filled"])
                fees += fill["fee"]
                trades.append({"event": t, "requested": delta, "position": position, **fill})
        equity.append(cash + position * mid)
        if equity[-1] <= 0:
            raise ValueError("insolvent at event %d" % t)
    return {
        "cash": cash,
        "position": position,
        "fees": fees,
        "requested": requested,
        "traded": traded,
        "equity": equity,
        "trades": trades,
    }
