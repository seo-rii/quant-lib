"""Weight-based simulation on synchronous close prices.

Study of local Quant chapter 6 and the public market impact discussion
https://arxiv.org/abs/1412.2152 motivates a configurable square-root stress scenario.
"""

import math

from .metrics import _numbers, performance


def _cost_vector(value, width):
    values = value if isinstance(value, (list, tuple)) else [value] * width
    if len(values) != width:
        raise ValueError("need one cost parameter per asset or a scalar")
    return _numbers(values)


def _cost_params(
    width, fee_bps, buy_fee_bps, sell_fee_bps, slippage_bps, impact_bps_at_adv, adv
):
    buy = fee_bps if buy_fee_bps is None else buy_fee_bps
    sell = fee_bps if sell_fee_bps is None else sell_fee_bps
    if min(_numbers([fee_bps, buy, sell, slippage_bps])) < 0:
        raise ValueError("negative trading costs")
    rates = _cost_vector(impact_bps_at_adv, width)
    liquidity = _cost_vector(adv, width)
    if min(rates) < 0 or min(liquidity) <= 0:
        raise ValueError("need nonnegative impact and positive ADV")
    return buy / 10000, sell / 10000, rates, liquidity


def _fill_cost(orders, equity, params):
    buy, sell, rates, liquidity = params
    fee = impact = 0.0
    for i, order in enumerate(orders):
        amount = abs(order)
        fee += amount * (buy if order > 0 else sell)
        if rates[i] and amount:
            ratio = amount * equity / liquidity[i]
            # A full-position ADV ratio may overflow even when its root is finite.
            root = (
                math.sqrt(ratio)
                if math.isfinite(ratio)
                else math.sqrt(amount) * math.sqrt(equity) / math.sqrt(liquidity[i])
            )
            impact += amount * (rates[i] / 10000) * root
    return fee, impact


def _trim_fraction(before, held, limit, equity, params, slippage_bps):
    """Smallest proportional sale or cover that meets the post-cost gross limit."""
    fee, impact = _fill_cost((-x for x in before), equity, params)
    # Closing fraction f costs f times the full linear costs and f**1.5 times
    # the full impact. Rearrange held * (1 - f) <= limit * (1 - costs).
    excess = held - limit
    linear = held - limit * (fee + held * (slippage_bps / 10000))
    curved = limit * impact
    if not math.isfinite(linear) or not math.isfinite(curved):
        raise ValueError("non-finite trim costs")
    if linear <= 0:
        return 1.0
    if not curved:
        return min(1.0, excess / linear)

    # f * (linear - curved * sqrt(f)) is concave. Search only its rising
    # part, since even a feasible partial sale may cost too much at full size.
    low = 0.0
    high = min(1.0, (2 / 3) * linear / curved) ** 2
    if high * (linear - curved * math.sqrt(high)) < excess:
        # No solvent trim exists. Close and let replay account for bankruptcy.
        return 1.0
    while math.nextafter(low, high) < high:
        mid = (low + high) / 2
        if mid * (linear - curved * math.sqrt(mid)) >= excess:
            high = mid
        else:
            low = mid
    return high


def trade_cost(
    notional,
    fee_bps=0.0,
    buy_fee_bps=None,
    sell_fee_bps=None,
    slippage_bps=0.0,
    impact_bps_at_adv=0.0,
    adv=1.0,
):
    """One signed order. Supply ADV and order value in matching currency units."""
    params = _cost_params(
        1, fee_bps, buy_fee_bps, sell_fee_bps, slippage_bps, impact_bps_at_adv, adv
    )
    fee, impact = _fill_cost(_numbers([notional]), 1.0, params)
    slip = abs(notional) * (slippage_bps / 10000)
    cost = fee + impact + slip
    _numbers([cost, -notional - cost, abs(notional) / params[3][0]])
    return {
        "fee_cost": fee,
        "impact_cost": impact,
        "slippage_cost": slip,
        "trading_cost": cost,
        "cash_change": -notional - cost,
        "adv_fraction": abs(notional) / params[3][0],
    }


def replay(
    prices,
    targets,
    *,
    lag=1,
    fee_bps=0.0,
    slippage_bps=0.0,
    borrow_bps=0.0,
    financing_bps=0.0,
    gross_limit=1.0,
    long_only=False,
    liquidate=True,
    periods=1,
    band=0.0,
    buy_fee_bps=None,
    sell_fee_bps=None,
    impact_bps_at_adv=0.0,
    adv=1.0,
):
    """Time-major matrices. Target[t-lag] trades at price[t] before t -> t+1.

    All trade notionals are fractions of equity just before execution.
    ADV is measured in initial capital units. Turnover includes drift and any terminal close. Bankrupt paths stay at zero.
    """
    if type(lag) is not int or lag < 0:
        raise ValueError("lag must be a nonnegative integer")
    if min(_numbers([fee_bps, slippage_bps, borrow_bps, financing_bps, gross_limit, band])) < 0:
        raise ValueError("costs, band and gross_limit must be nonnegative")
    market = [_numbers(row) for row in prices]
    path = [_numbers(row) for row in targets]
    n = len(market)
    if n < 2 or len(path) != n:
        raise ValueError("supply equal-length matrices with at least two rows")
    size = len(market[0])
    if any(len(row) != size or min(row) <= 0 for row in market):
        raise ValueError("expected rectangular positive prices")
    if any(
        len(row) != size
        or (long_only and min(row) < -1e-12)
        or math.fsum(map(abs, row)) > gross_limit + 1e-12
        for row in path
    ):
        raise ValueError("invalid weight dimension, short or gross exposure")
    if long_only:
        # Rounding dust from summed sleeves is not a short position.
        path = [[max(0.0, x) for x in row] for row in path]
    params = _cost_params(
        size, fee_bps, buy_fee_bps, sell_fee_bps, slippage_bps, impact_bps_at_adv, adv
    )
    zero = [0.0] * size
    before = zero
    equity, changes, turnover, exposures = [1.0], [], [], []
    fees = slip = impact = financing = funding = 0.0
    bankrupt = None
    for t in range(n - 1):
        if bankrupt is not None:
            changes.append(0.0)
            equity.append(0.0)
            turnover.append(0.0)
            exposures.append(zero)
            continue
        goal = path[t - lag] if t >= lag else zero
        trade = math.fsum(abs(x - y) for x, y in zip(goal, before))
        if trade <= band:
            held = math.fsum(map(abs, before))
            if held <= gross_limit + 1e-12:
                goal, trade = before, 0.0
            else:
                trim = _trim_fraction(
                    before, held, gross_limit, equity[-1], params, slippage_bps
                )
                goal = [x * (1 - trim) for x in before]
                trade = math.fsum(abs(x - y) for x, y in zip(goal, before))
        commission, moving = _fill_cost(
            (x - y for x, y in zip(goal, before)), equity[-1], params
        )
        carry = borrow_bps / 10000 * math.fsum(max(-x, 0) for x in goal)
        # Net exposure above one is bought with borrowed cash.
        interest = financing_bps / 10000 * max(0.0, math.fsum(goal) - 1)
        after = [x * (q / p) for x, p, q in zip(goal, market[t], market[t + 1])]
        pnl = math.fsum(y - x for x, y in zip(goal, after))
        if liquidate and t == n - 2:
            trade += math.fsum(map(abs, after))
            close_fee, close_impact = _fill_cost((-x for x in after), equity[-1], params)
            commission += close_fee
            moving += close_impact
        spread = trade * (slippage_bps / 10000)
        expense = commission + moving + spread
        if not math.isfinite(expense + carry + interest):
            raise ValueError("non-finite costs")
        change = max(-1.0, pnl - expense - carry - interest)
        if not math.isfinite(pnl) or not math.isfinite(trade):
            raise ValueError("non-finite path")
        fees += equity[-1] * commission
        impact += equity[-1] * moving
        slip += equity[-1] * spread
        financing += equity[-1] * carry
        funding += equity[-1] * interest
        changes.append(change)
        equity.append(equity[-1] * (1 + change))
        exposures.append(goal)
        turnover.append(trade)
        if equity[-1] == 0:
            bankrupt = t + 1
        else:
            before = [x / (1 + change) for x in after]
    stats = performance(changes, periods)
    stats.update(
        turnover=math.fsum(turnover),
        trade_bars=sum(x > 1e-12 for x in turnover),
        trading_cost=fees + slip + impact,
        fee_cost=fees,
        slippage_cost=slip,
        impact_cost=impact,
        borrow_cost=financing,
        financing_cost=funding,
        bankrupt_at=bankrupt,
    )
    return {
        "stats": stats,
        "equity": equity,
        "returns": changes,
        "turnover": turnover,
        "weights": exposures,
    }


def backtest(prices, targets, **options):
    """Single-asset convenience wrapper. For multiple assets use replay()."""
    return replay(([x] for x in prices), ([y] for y in targets), **options)
