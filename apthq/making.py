"""Passive price-time replay. Local reading: Quant chapter 15,
Order book and market making, sections 6–8. Original implementation.
micro_price follows the recursion of Stoikov (2018), located by web search (abstract
only, the paper's tables were not reproduced):
https://ideas.repec.org/a/taf/quantf/v18y2018i12p1959-1966.html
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
    cancel_policy="event",
    cancel_ratio=None,
    trade_through=False,
):
    """Replay one instrument. Events provide the resting side and the current mid.

    One own order per level. A reduce event is external cancellation volume.
    Future mids enter only the final, retrospective markout calculation.
    A trade fills the own order at exactly its price. With trade_through it first
    fills own orders at better prices on that side, each at its own price.
    """
    if type(trade_through) is not bool:
        raise ValueError("trade_through must be boolean")
    _market_units(inventory_limit)
    _numbers([maker_bps, cancel_fraction, initial_cash])
    horizons = tuple(_market_units(h) for h in horizons)
    if not 0 <= cancel_fraction <= 1 or len(set(horizons)) != len(horizons) or not events:
        raise ValueError("need events, a cancellation fraction in [0,1] and unique horizons")
    if clock not in ("event", "market", "timestamp"):
        raise ValueError("expected event, market or timestamp clock")
    if cancel_policy not in ("event", "carry"):
        raise ValueError("expected event or carry cancellation policy")
    if cancel_ratio is None:
        fraction = Fraction(str(cancel_fraction))
    else:
        if (
            cancel_fraction != 0
            or not isinstance(cancel_ratio, (list, tuple))
            or len(cancel_ratio) != 2
            or any(type(x) is not int for x in cancel_ratio)
            or not 0 <= cancel_ratio[0] <= cancel_ratio[1] <= 2**63 - 1
            or not cancel_ratio[1]
        ):
            raise ValueError(
                "use a single cancellation ratio [n,d] with 0 <= n <= d, d positive"
            )
        fraction = Fraction(*cancel_ratio)
    numerator, denominator = fraction.numerator, fraction.denominator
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
            if cancel_policy == "carry":
                active[oid]["cancel_remainder"] = 0
            continue
        if kind == "reduce":
            if level not in levels:
                continue
            order = levels[level]
            credit, rem = divmod(
                units * numerator + order.get("cancel_remainder", 0), denominator
            )
            order["ahead"] = max(0, order["ahead"] - credit)
            if cancel_policy == "carry":
                order["cancel_remainder"] = rem if order["ahead"] else 0
            continue
        if trade_through:
            # Price priority: an aggressor reaching this price passed better own quotes.
            reached = sorted(
                (o for o in active.values() if o["side"] == side),
                key=lambda o: -sign * o["price"],
            )
            reached = [o for o in reached if sign * (o["price"] - price) >= 0]
        else:
            reached = [levels[level]] if level in levels else []
        left = units
        for order in reached:
            before = min(order["ahead"], left)
            order["ahead"] -= before
            if cancel_policy == "carry" and not order["ahead"]:
                order["cancel_remainder"] = 0
            take = min(left - before, order["remaining"])
            left -= before + take
            if not take:
                continue
            own = order["price"]
            order["remaining"] -= take
            pending[side] -= take
            filled += take
            position += sign * take
            peak = max(peak, abs(position))
            fee = take * own * maker_bps / 10000
            fees += fee
            cash -= sign * take * own + fee
            fills.append(
                {
                    "id": order["id"],
                    "event": index,
                    "price": own,
                    "side": side,
                    "units": take,
                    "spread_capture": sign * (mid - own),
                }
            )
            if not order["remaining"]:
                del active[order["id"]], levels[side, own]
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
        "cancel_ratio": [numerator, denominator],
        "cancel_policy": cancel_policy,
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


def book_forecast(
    quotes,
    train,
    tick=1.0,
    horizon=1,
    bins=5,
    shrinkage=10.0,
    prior="global",
    lag=1,
    fee_bps=0.0,
):
    """Freeze spread/imbalance estimates on a prefix and compare the same later rows.

    Fixed-horizon changes include unchanged mids. Trades are separate one-unit
    round trips at the touch, entered after lag and held for horizon observations.
    Context: Gould & Bonart (https://arxiv.org/abs/1512.03492).
    """
    if not isinstance(quotes, (tuple, list)) or not 1 <= len(quotes) <= 10000:
        raise ValueError("supply 1..10000 chronological best quotes")
    for size in (train, horizon, bins):
        _market_units(size)
    _market_units(lag, 0)
    _numbers([tick, shrinkage, fee_bps])
    if (
        train <= horizon
        or train + lag + horizon >= len(quotes)
        or bins > 100
        or tick <= 0
        or shrinkage < 0
        or not 0 <= fee_bps < 10000
        or prior not in ("global", "zero")
    ):
        raise ValueError(
            "invalid clock, bins, tick, fees or shrinkage, or insufficient history"
        )
    quantum = Fraction(str(tick))
    mids, weighted, states = [], [], []
    for row in quotes:
        if not isinstance(row, dict) or row.keys() != {"bid", "ask", "bid_size", "ask_size"}:
            raise ValueError("need bid, ask, bid_size and ask_size")
        bid, ask = _numbers([row["bid"], row["ask"]])
        b, a = Fraction(str(bid)) / quantum, Fraction(str(ask)) / quantum
        if b <= 0 or b >= a or b.denominator != 1 or a.denominator != 1:
            raise ValueError("need a positive uncrossed book on the tick grid")
        x, y = _market_units(row["bid_size"]), _market_units(row["ask_size"])
        states.append((int(a - b), x * bins // (x + y)))
        mids.append(float((a + b) * quantum / 2))
        weighted.append(float((a * x + b * y) * quantum / (x + y)))

    changes = [mids[i + horizon] - mids[i] for i in range(train - horizon)]
    center = math.fsum(changes) / len(changes)
    base = center if prior == "global" else 0.0
    cells = {}
    for i, value in enumerate(changes):
        cells.setdefault(states[i], []).append(value)
    forecasts = {}
    table = []
    for key, values in sorted(cells.items()):
        n = len(values)
        local = math.fsum(values) / n
        forecast = base + (local - base) * (n / (n + shrinkage))
        forecasts[key] = forecast
        table.append(
            {
                "spread_ticks": key[0],
                "bin": key[1],
                "count": n,
                "mean_change": local,
                "forecast_change": forecast,
            }
        )
    predictions = []
    scores = {
        k: {
            "mae": 0.0,
            "direction_count": 0,
            "correct_direction": 0,
            "trades": 0,
            "fees": 0.0,
            "net": 0.0,
        }
        for k in ("mid", "weighted", "conditional")
    }
    for i in range(train, len(mids) - lag - horizon):
        key = states[i]
        mid = mids[i]
        actual = mids[i + horizon]
        guesses = {
            "mid": mid,
            "weighted": weighted[i],
            "conditional": mid + forecasts.get(key, base),
        }
        predictions.append(
            {
                "index": i,
                "spread_ticks": key[0],
                "bin": key[1],
                "train_count": len(cells.get(key, ())),
                "actual": actual,
                **guesses,
            }
        )
        start = quotes[i + lag]
        end = quotes[i + lag + horizon]
        for name, pred in guesses.items():
            metrics = scores[name]
            metrics["mae"] += abs(pred - actual)
            if pred == mid:
                continue
            direction = 1 if pred > mid else -1
            metrics["direction_count"] += 1
            metrics["correct_direction"] += int(direction * (actual - mid) > 0)
            entry = start["ask"] if direction > 0 else start["bid"]
            exit_price = end["bid"] if direction > 0 else end["ask"]
            fee = (entry + exit_price) * fee_bps / 10000
            metrics["trades"] += 1
            metrics["fees"] += fee
            metrics["net"] += direction * (exit_price - entry) - fee
    for metrics in scores.values():
        metrics["mae"] /= len(predictions)
        n = metrics["direction_count"]
        metrics["direction_accuracy"] = metrics["correct_direction"] / n if n else None
        _numbers([metrics["mae"], metrics["fees"], metrics["net"]])
    return {
        "models": scores,
        "training_labels": len(changes),
        "global_change": center,
        "states": table,
        "predictions": predictions,
        "decisions": len(predictions),
    }


def competing_events(observations, horizon, cost_per_fill=0.0, cost_per_order=0.0):
    """First-event cumulative incidence under independent right censoring.

    Time steps begin at one. At a tie, censors leave after the events.
    Online background: https://pmc.ncbi.nlm.nih.gov/articles/PMC6287714/
    """
    if not isinstance(observations, (tuple, list)) or not 1 <= len(observations) <= 10000:
        raise ValueError("supply 1..10000 first-event observations")
    if _market_units(horizon) > 512:
        raise ValueError("horizon cannot exceed 512 steps")
    _numbers([cost_per_fill, cost_per_order])
    causes = ("fill", "cancel_ack", "move")
    buckets = [dict.fromkeys((*causes, "censored"), 0) for _ in range(horizon)]
    missing = 0
    markouts = []
    for row in observations:
        if not isinstance(row, dict) or row.keys() - {"step", "event", "markout"}:
            raise ValueError("need step, event and optional fill markout")
        step = _market_units(row.get("step"))
        event = row.get("event")
        if event not in (*causes, "censored") or ("markout" in row and event != "fill"):
            raise ValueError(
                "expected fill, cancel_ack, move or censored, markouts only on fills"
            )
        if "markout" in row:
            _numbers([row["markout"]])
        if step > horizon:
            continue
        buckets[step - 1][event] += 1
        if event == "fill":
            if "markout" in row:
                markouts.append(row["markout"])
            else:
                missing += 1
    curve = []
    risk = len(observations)
    survival = 1.0
    incidence = dict.fromkeys(causes, 0.0)
    estimable = True
    for step, counts in enumerate(buckets, 1):
        if risk:
            for cause in causes:
                incidence[cause] += survival * counts[cause] / risk
            survival *= (risk - sum(counts[c] for c in causes)) / risk
        elif survival > 0:
            estimable = False
        curve.append(
            {
                "step": step,
                "at_risk": risk,
                "counts": counts,
                "survival": survival if estimable else None,
                "incidence": incidence.copy() if estimable else None,
            }
        )
        risk -= sum(counts.values())
    probability = incidence["fill"] if estimable else None
    mean = math.fsum(markouts) / len(markouts) if markouts else None
    expected = None
    if probability == 0:
        expected = -cost_per_order
    elif estimable and mean is not None and not missing:
        expected = probability * (mean - cost_per_fill) - cost_per_order
        _numbers([expected])
    return {
        "curve": curve,
        "estimable": estimable,
        "survival": curve[-1]["survival"],
        "incidence": curve[-1]["incidence"],
        "fill_probability": probability,
        "mean_markout": mean,
        "observed_markouts": len(markouts),
        "missing_markouts": missing,
        "expected_value": expected,
    }


def micro_price(quotes, tick=1.0, bins=5, max_spread=3, terms=6):
    """Expected mid drift by spread and top-of-book imbalance bin, Stoikov recursion.

    Add `adjustment` to the mid. It sums `terms` rounds of the expected next mid
    change, each started from the state reached after the previous change. Every
    transition is also counted mirrored, so the estimate is antisymmetric.
    This is an in-sample table. Judge it out of sample with book_forecast.
    """
    if not isinstance(quotes, (tuple, list)) or not 2 <= len(quotes) <= 10000:
        raise ValueError("supply 2..10000 chronological best quotes")
    for size in (bins, max_spread, terms):
        _market_units(size)
    if bins > 20 or max_spread > 10 or terms > 64 or _numbers([tick])[0] <= 0:
        raise ValueError("limit bins to 20, max_spread to 10, terms to 64, positive tick")
    quantum = Fraction(str(tick))
    seen = []
    for row in quotes:
        if not isinstance(row, dict) or row.keys() != {"bid", "ask", "bid_size", "ask_size"}:
            raise ValueError("need bid, ask, bid_size and ask_size")
        bid, ask = _numbers([row["bid"], row["ask"]])
        b, a = Fraction(str(bid)) / quantum, Fraction(str(ask)) / quantum
        if b <= 0 or b >= a or b.denominator != 1 or a.denominator != 1:
            raise ValueError("need a positive uncrossed book on the tick grid")
        x, y = _market_units(row["bid_size"]), _market_units(row["ask_size"])
        spread = int(a - b)
        # Mids are kept in half ticks. The mirrored state reflects the bin index.
        share = x * bins // (x + y)
        seen.append((int(a + b), (spread, share), (spread, bins - 1 - share)))
    size = bins * max_spread

    def slot(state):
        return (state[0] - 1) * bins + state[1]

    stay = [[0] * size for _ in range(size)]
    jump = [[0] * size for _ in range(size)]
    drift = [0] * size
    visits = [0] * size
    moved = False
    for (m0, s0, r0), (m1, s1, r1) in zip(seen, seen[1:]):
        if s0[0] > max_spread or s1[0] > max_spread:
            continue
        for start, end, move in ((s0, s1, m1 - m0), (r0, r1, m0 - m1)):
            i, j = slot(start), slot(end)
            visits[i] += 1
            if move:
                jump[i][j] += 1
                drift[i] += move
                moved = True
            else:
                stay[i][j] += 1
    # Mirrored moves can cancel the drift of a state, so test for any jump instead.
    if not moved:
        raise ValueError("the mid never changes within max_spread")
    live = [i for i in range(size) if visits[i]]
    # A terminal jump already contributes to drift. An unchanged mid still needs
    # a next transition, possibly supplied by the mirror of an observed state.
    if any(stay[i][j] and not visits[j] for i in live for j in range(size)):
        raise ValueError("unchanged mid reaches a terminal state before a mid change")
    order = {i: k for k, i in enumerate(live)}
    n = len(live)
    # Solve (I - Q) [G1 | B] = [R1 K | R2] over the visited states.
    system = []
    for i in live:
        row = [(i == j) - stay[i][j] / visits[i] for j in live]
        row += [drift[i] / visits[i]] + [jump[i][j] / visits[i] for j in live]
        system.append(row)
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(system[r][col]))
        if abs(system[pivot][col]) < 1e-12:
            raise ValueError("some visited state never reaches a mid change")
        system[col], system[pivot] = system[pivot], system[col]
        scale = system[col][col]
        system[col] = [v / scale for v in system[col]]
        for r in range(n):
            if r != col and system[r][col]:
                f = system[r][col]
                system[r] = [v - f * w for v, w in zip(system[r], system[col])]
    first = [row[n] for row in system]
    carry = [row[n + 1 :] for row in system]
    total, term = list(first), list(first)
    for _ in range(terms - 1):
        term = [math.fsum(b * t for b, t in zip(row, term)) for row in carry]
        total = [a + b for a, b in zip(total, term)]
    half = float(quantum) / 2
    _numbers(total)
    return {
        "states": [
            {
                "spread_ticks": i // bins + 1,
                "bin": i % bins,
                "count": visits[i],
                "first_adjustment": first[order[i]] * half,
                "adjustment": total[order[i]] * half,
            }
            for i in live
        ],
        "bins": bins,
        "terms": terms,
        "last_term": max(abs(v) for v in term) * half,
        "transitions": sum(visits) // 2,
    }
