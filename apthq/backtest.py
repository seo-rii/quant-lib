"""Weight-based replay on synchronous close prices, separate from the official judge."""

import math

from .metrics import _numbers, performance


def replay(
    prices,
    targets,
    *,
    lag=1,
    fee_bps=0.0,
    slippage_bps=0.0,
    borrow_bps=0.0,
    gross_limit=1.0,
    long_only=False,
    liquidate=True,
    periods=1,
    band=0.0,
):
    """Time-major matrices. Target[t-lag] trades at price[t] before t -> t+1.

    All trade notionals are fractions of equity just before execution.
    Turnover includes drift and any terminal close. Bankrupt paths stay at zero.
    """
    if type(lag) is not int or lag < 0:
        raise ValueError("lag must be a nonnegative integer")
    if min(_numbers([fee_bps, slippage_bps, borrow_bps, gross_limit, band])) < 0:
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
        or (long_only and min(row) < 0)
        or math.fsum(map(abs, row)) > gross_limit + 1e-12
        for row in path
    ):
        raise ValueError("invalid weight dimension, short or gross exposure")
    cost = (fee_bps + slippage_bps) / 10000
    zero = [0.0] * size
    before = zero
    equity, changes, turnover, exposures = [1.0], [], [], []
    paid = financing = 0.0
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
        if trade <= band and sum(map(abs, before)) <= gross_limit:
            goal, trade = before, 0.0
        carry = borrow_bps / 10000 * math.fsum(max(-x, 0) for x in goal)
        after = [x * (q / p) for x, p, q in zip(goal, market[t], market[t + 1])]
        pnl = math.fsum(y - x for x, y in zip(goal, after))
        if liquidate and t == n - 2:
            trade += math.fsum(map(abs, after))
        change = max(-1.0, pnl - cost * trade - carry)
        if not math.isfinite(pnl) or not math.isfinite(trade):
            raise ValueError("non-finite path")
        paid += equity[-1] * trade * cost
        financing += equity[-1] * carry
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
        trading_cost=paid,
        borrow_cost=financing,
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
