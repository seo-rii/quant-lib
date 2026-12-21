"""Discrete order helpers. Book rows are [price, units] from best to worst.
Adapted independently after reading these public web sources:
Cont, Kukanov & Stoikov https://arxiv.org/abs/1011.6402
Avellaneda & Stoikov https://math.nyu.edu/~avellane/HighFrequencyTrading.pdf
Wall mid and the take, clear, make order generalize the public write-up
https://github.com/HendrikMS/imc-prosperity-3 (README read online, no code copied).
"""

import math
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal
from fractions import Fraction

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


def _execution_money(x):
    # Preserve the decimal value received by the API. Fractions are used
    # internally through settlement, even when public summaries round to float.
    return Fraction(str(x))


def _execution_sweep(levels, quantity, limit, fee_bps):
    """Positive quantity consumes asks, negative consumes bids. Unfilled units cancel."""
    if type(quantity) is not int or not quantity or _numbers([fee_bps])[0] < 0:
        raise ValueError("nonzero signed integer quantity and nonnegative fee required")
    if limit is not None and _numbers([limit])[0] <= 0:
        raise ValueError("limit must be positive")
    sign = 1 if quantity > 0 else -1
    _book_side(levels, sign < 0)
    left, notional, fills = abs(quantity), Fraction(0), []
    for price, available in levels:
        if not left or (limit is not None and sign * (price - limit) > 0):
            break
        take = min(left, available)
        left -= take
        notional += _execution_money(price) * take
        fills.append([price, sign * take])
    filled = abs(quantity) - left
    fee = notional * _execution_money(fee_bps) / 10000
    cash_delta = -sign * notional - fee
    return (
        {
            "filled": sign * filled,
            "remaining": sign * left,
            "vwap": float(notional / filled) if filled else None,
            "fee": float(fee),
            "cash_delta": float(cash_delta),
            "fills": fills,
        },
        cash_delta,
        fee,
    )


def sweep(levels, quantity, limit=None, fee_bps=0.0):
    """Positive quantity consumes asks, negative consumes bids. Unfilled units cancel."""
    return _execution_sweep(levels, quantity, limit, fee_bps)[0]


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
    capital, fraction, buy, sell = map(_execution_money, (equity, weight, ask, bid))
    target = max(-max_units, min(max_units, int(2 * capital * fraction / (buy + sell))))
    delta = target - position
    if delta > 0:
        gross = buy * (1 + _execution_money(fee_bps) / 10000)
        delta = min(delta, _execution_money(cash) // gross)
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
    position, fees, requested, traded = 0, Fraction(0), 0, 0
    equity, trades = [cash], []
    balance = _execution_money(cash)
    for t, book in enumerate(snapshots):
        bids, asks = book["bids"], book["asks"]
        mid = book_features(bids, asks)["mid"]
        if t >= lag:
            instruction = targets[t - lag]
            delta = instruction["units"] - position
            if delta:
                fill, cash_delta, fee = _execution_sweep(
                    asks if delta > 0 else bids, delta, instruction.get("limit"), fee_bps
                )
                if balance + cash_delta < 0:
                    raise ValueError("insufficient cash for fills at event %d" % t)
                balance += cash_delta
                position += fill["filled"]
                requested += abs(delta)
                traded += abs(fill["filled"])
                fees += fee
                trades.append({"event": t, "requested": delta, "position": position, **fill})
        equity.append(float(balance) + position * mid)
        if equity[-1] <= 0:
            raise ValueError("insolvent at event %d" % t)
    return {
        "cash": float(balance),
        "position": position,
        "fees": float(fees),
        "requested": requested,
        "traded": traded,
        "equity": equity,
        "trades": trades,
    }


def fair_value(bids, asks, min_units=1):
    """Reference prices from one book. Rows are [price, units] from best to worst.

    wall_mid averages the largest resting level per side, nearest the touch on ties.
    filtered_mid averages the best level per side holding at least min_units.
    """
    _book_side(bids, True)
    _book_side(asks, False)
    if not bids or not asks or bids[0][0] >= asks[0][0]:
        raise ValueError("two nonempty uncrossed sides required")
    if type(min_units) is not int or min_units < 1:
        raise ValueError("min_units must be a positive integer")
    (b, x), (a, y) = bids[0], asks[0]
    walls = [max(side, key=lambda level: level[1])[0] for side in (bids, asks)]
    kept = [next((px for px, q in side if q >= min_units), None) for side in (bids, asks)]
    return {
        "mid": (a + b) / 2,
        "weighted_mid": (a * x + b * y) / (x + y),
        "wall_bid": walls[0],
        "wall_ask": walls[1],
        "wall_mid": (walls[0] + walls[1]) / 2,
        "filtered_mid": None if None in kept else (kept[0] + kept[1]) / 2,
    }


def _execution_grid(price, tick, mode):
    quantum = Decimal(str(tick))
    return (Decimal(str(price)) / quantum).to_integral_value(rounding=mode) * quantum


def quote_plan(
    bids,
    asks,
    fair,
    position,
    limit,
    take_edge=0.0,
    make_edge=1.0,
    tick=1.0,
    skew=0.0,
    clear=None,
    quote_size=None,
):
    """Take mispriced depth, flatten excess inventory at fair, then quote inside the book.

    Every book price must lie on the tick grid. The reference is fair - skew * position.
    Total buys never exceed limit - position and total sells never exceed limit + position,
    whatever fills. No fill is predicted.
    """
    _book_side(bids, True)
    _book_side(asks, False)
    if bids and asks and bids[0][0] >= asks[0][0]:
        raise ValueError("uncrossed book required")
    if any(type(v) is not int for v in (position, limit)) or limit < 1 or abs(position) > limit:
        raise ValueError("integer position within a positive integer limit required")
    if _numbers([fair])[0] <= 0 or min(_numbers([take_edge, make_edge, skew])) < 0:
        raise ValueError("positive fair value and nonnegative edges and skew required")
    if _numbers([tick])[0] <= 0:
        raise ValueError("tick must be positive")
    step = _execution_money(tick)
    if any(_execution_money(px) % step for side in (bids, asks) for px, _ in side):
        raise ValueError("all bid and ask prices must lie on the tick grid")
    if clear is not None and (type(clear) is not int or not 0 <= clear <= limit):
        raise ValueError("clear must be an integer inventory level in 0..limit")
    if quote_size is not None and (type(quote_size) is not int or quote_size < 1):
        raise ValueError("quote_size must be a positive integer")
    # Decimal arithmetic keeps edge comparisons exact on decimal ticks.
    quantum = Decimal(str(tick))
    center = Decimal(str(fair))
    reference = center - Decimal(str(skew)) * position
    room = {"buy": limit - position, "sell": limit + position}
    book = {"buy": [list(level) for level in asks], "sell": [list(level) for level in bids]}
    orders = []

    def hit(side, kind, anchor, edge, cap):
        sign = 1 if side == "buy" else -1
        for level in book[side]:
            if not level[1]:
                # Already consumed by the take pass. Deeper levels may still qualify.
                continue
            gain = sign * (anchor - Decimal(str(level[0])))
            units = min(level[1], room[side], cap)
            if gain < edge or (kind == "take" and gain <= 0) or units <= 0:
                break
            orders.append({"side": side, "kind": kind, "price": level[0], "quantity": units})
            level[1] -= units
            room[side] -= units
            cap -= units

    for side in ("buy", "sell"):
        hit(side, "take", reference, Decimal(str(take_edge)), room[side])
    expected = position + sum((1 if o["side"] == "buy" else -1) * o["quantity"] for o in orders)
    if clear is not None and expected > clear:
        hit("sell", "clear", center, 0, expected - clear)
    elif clear is not None and expected < -clear:
        hit("buy", "clear", center, 0, -clear - expected)

    def post(side):
        sign = 1 if side == "buy" else -1
        mode = ROUND_FLOOR if sign > 0 else ROUND_CEILING
        price = _execution_grid(reference - sign * Decimal(str(make_edge)), tick, mode)
        if price == reference:
            # A zero edge on a grid reference would put both quotes at one price.
            price -= sign * quantum
        same = [Decimal(str(px)) for px, q in book["sell" if sign > 0 else "buy"] if q > 0]
        other = [Decimal(str(px)) for px, q in book[side] if q > 0]
        # When the best resting level leaves more edge than required, step one tick
        # ahead of it. A level at or beyond the edge price leaves the quote there.
        if same and sign * (price - same[0]) > 0:
            price = same[0] + sign * quantum
        if other:
            inside = _execution_grid(other[0] - sign * quantum, tick, mode)
            price = min(price, inside) if sign > 0 else max(price, inside)
        units = room[side] if quote_size is None else min(room[side], quote_size)
        if units <= 0 or price <= 0:
            return None
        room[side] -= units
        orders.append({"side": side, "kind": "make", "price": float(price), "quantity": units})
        return orders[-1]

    bid, ask = post("buy"), post("sell")
    buys = sum(o["quantity"] for o in orders if o["side"] == "buy")
    sells = sum(o["quantity"] for o in orders if o["side"] == "sell")
    return {
        "reference": float(reference),
        "orders": orders,
        "bid": bid,
        "ask": ask,
        "buy_quantity": buys,
        "sell_quantity": sells,
        "position_range": [position - sells, position + buys],
    }
