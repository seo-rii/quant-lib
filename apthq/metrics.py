"""Performance of simple (decimal) interval returns. No annualization by default.
Read during pre-event preparation: Lo, The Statistics of Sharpe Ratios (2002)
https://rpc.cfainstitute.org/research/financial-analysts-journal/2002/the-statistics-of-sharpe-ratios
"""

import math
from statistics import fmean, stdev


def _numbers(values, minimum=1):
    xs = list(values)
    if len(xs) < minimum or any(
        type(x) not in (int, float) or not math.isfinite(x) for x in xs
    ):
        raise ValueError("expected at least %d finite numbers" % minimum)
    return xs


def returns(prices, log=False):
    """Return n-1 close-to-close returns, optionally logarithmic."""
    xs = _numbers(prices, 2)
    if min(xs) <= 0:
        raise ValueError("positive prices required")
    if log:
        return [math.log(b) - math.log(a) for a, b in zip(xs, xs[1:])]
    return [b / a - 1 for a, b in zip(xs, xs[1:])]


def drawdowns(equity):
    """Positive depth below running high. Include the actual initial equity."""
    xs = _numbers(equity)
    if xs[0] <= 0 or min(xs) < 0:
        raise ValueError("equity must start positive and stay nonnegative")
    high, result = xs[0], []
    for value in xs:
        high = max(high, value)
        result.append(1 - value / high)
    return result


def tail_risk(changes, confidence=0.95):
    """Historical loss VaR (nearest rank) and CVaR (exact tail mass)."""
    if not 0 < confidence < 1:
        raise ValueError("confidence must be in (0, 1)")
    losses = sorted((-r for r in _numbers(changes)), reverse=True)
    mass = (1 - confidence) * len(losses)
    if abs(mass - round(mass)) < 1e-12 and round(mass) > 0:
        mass = round(mass)
    k = min(int(mass), len(losses) - 1)
    return {"var": losses[k], "cvar": (math.fsum(losses[:k]) + (mass - k) * losses[k]) / mass}


def performance(changes, periods=1, risk_free=0.0, confidence=0.95):
    """Sharpe uses sample standard deviation and risk-free return per interval."""
    xs = _numbers(changes)
    _numbers([periods, risk_free, confidence])
    if periods <= 0 or min(xs) < -1:
        raise ValueError("positive periods and returns >= -1 required")
    equity, high, worst, duration, underwater = 1.0, 1.0, 0.0, 0, 0
    for change in xs:
        equity *= 1 + change
        if not math.isfinite(equity):
            raise ValueError("equity overflow")
        high = max(high, equity)
        worst = max(worst, 1 - equity / high)
        underwater = 0 if equity >= high else underwater + 1
        duration = max(duration, underwater)
    mean = fmean(xs)
    vol = stdev(xs) if len(xs) > 1 else 0.0
    downside = math.sqrt(fmean(min(0, x - risk_free) ** 2 for x in xs))
    excess = (mean - risk_free) * math.sqrt(periods)
    try:
        growth = equity ** (periods / len(xs)) - 1
    except OverflowError:
        growth = None
    return {
        "bars": len(xs),
        "total_return": equity - 1,
        "compound_rate": growth,
        "mean": mean,
        "volatility": vol * math.sqrt(periods),
        "sharpe": excess / vol if vol else None,
        "sortino": excess / downside if downside else None,
        "max_drawdown": worst,
        "underwater_bars": duration,
        "calmar": growth / worst if worst and growth is not None else None,
        "win_rate": sum(r > 0 for r in xs) / len(xs),
        "worst": min(xs),
        "best": max(xs),
        **tail_risk(xs, confidence),
    }


def diagnostics(prices, periods=1):
    """Lag-1 correlation, sign persistence and arithmetic trend efficiency."""
    xs = _numbers(prices, 3)
    rs = returns(xs)
    a, b = rs[:-1], rs[1:]
    ma, mb = fmean(a), fmean(b)
    denom = math.sqrt(math.fsum((x - ma) ** 2 for x in a) * math.fsum((y - mb) ** 2 for y in b))
    path = math.fsum(abs(y - x) for x, y in zip(xs, xs[1:]))
    return {
        **performance(rs, periods),
        "lag1": math.fsum((x - ma) * (y - mb) for x, y in zip(a, b)) / denom if denom else None,
        "sign_persistence": sum(x * y > 0 for x, y in zip(a, b)) / len(a),
        "flat_bars": rs.count(0.0),
        "efficiency": abs(xs[-1] - xs[0]) / path if path else 0.0,
    }
