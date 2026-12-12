"""Single-series strategies. Output[i] is a target after seeing close[i]."""

# Original implementations. Public web references read 2026-12-12:
# Moskowitz, Ooi & Pedersen, https://doi.org/10.1016/j.jfineco.2011.11.003
# Moreira & Muir, https://www.nber.org/papers/w22208
# ChartSchool, https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/
# technical-indicators/macd-moving-average-convergence-divergence-oscillator
# See indicators.py for further indicator references. These are adaptations.

import math
from typing import Iterable

from .indicators import (
    EMA,
    RSI,
    Donchian,
    RollingStats,
    _indicator_number,
    _indicator_pair,
    _indicator_prices,
    _indicator_window,
    kama,
    zscore,
)


def _signal_sign(value: float) -> float:
    return 1.0 if value > 0 else -1.0 if value < 0 else 0.0


def momentum(prices: Iterable[float], window: int = 20, threshold: float = 0.0) -> list[float]:
    """Sign of trailing simple return outside a symmetric decimal dead band."""
    _indicator_window(window)
    threshold = _indicator_number(threshold, "threshold")
    if threshold < 0:
        raise ValueError("threshold must be nonnegative")
    prices = _indicator_prices(prices)
    out = [0.0] * len(prices)
    for i in range(window, len(prices)):
        old = prices[i - window]
        move = prices[i] - old
        if abs(move) > threshold * old:
            out[i] = _signal_sign(move)
    return out


def breakout(prices: Iterable[float], window: int = 20) -> list[float]:
    """Hold the latest strict breakout direction of the prior close channel."""
    channel = Donchian(window)
    position = 0.0
    out = []
    for price in _indicator_prices(prices):
        bounds = channel.update(price)
        if bounds:
            low, high = bounds
            if price > high:
                position = 1.0
            elif price < low:
                position = -1.0
        out.append(position)
    return out


def _signal_fade(scores, lower, upper, center, exit_band=0.0):
    # Sign convention: a positive score means an unusually high reading.
    position = 0.0
    out = []
    for score in scores:
        if score is not None:
            if score <= lower:
                position = 1.0
            elif score >= upper:
                position = -1.0
            elif position * (score - center) >= -exit_band:
                position = 0.0
        out.append(position)
    return out


def reversion(
    prices: Iterable[float], window: int = 20, entry: float = 2.0, exit: float = 0.5
) -> list[float]:
    """Fade a trailing price z-score, exiting toward the center or reversing."""
    _indicator_window(window, 2)
    entry = _indicator_number(entry, "entry")
    exit = _indicator_number(exit, "exit")
    if not 0 <= exit < entry:
        raise ValueError("require 0 <= exit < entry")
    scores = zscore(_indicator_prices(prices), window)
    return _signal_fade(scores, -entry, entry, 0.0, exit)


def trend(prices: Iterable[float], fast: int = 10, slow: int = 30) -> list[float]:
    """Sign of fast EMA minus slow EMA."""
    _indicator_pair(fast, slow)
    short, long = EMA(fast), EMA(slow)
    out = []
    for price in _indicator_prices(prices):
        a, b = short.update(price), long.update(price)
        out.append(0.0 if b is None else _signal_sign(a - b))
    return out


def rsi_reversion(
    prices: Iterable[float], window: int = 14, lower: float = 30.0, upper: float = 70.0
) -> list[float]:
    """Fade Wilder RSI extremes and exit at or beyond the 50 centerline."""
    lower = _indicator_number(lower, "lower")
    upper = _indicator_number(upper, "upper")
    if not 0 <= lower < 50 < upper <= 100:
        raise ValueError("require 0 <= lower < 50 < upper <= 100")
    scores = map(RSI(window).update, _indicator_prices(prices))
    return _signal_fade(scores, lower, upper, 50.0)


def macd(
    prices: Iterable[float], fast: int = 12, slow: int = 26, smooth: int = 9
) -> list[float]:
    """Sign of the MACD histogram. Smoothing starts at the first valid EMA pair."""
    _indicator_pair(fast, slow)
    short, long, line = EMA(fast), EMA(slow), EMA(smooth)
    out = []
    for price in _indicator_prices(prices):
        a, b = short.update(price), long.update(price)
        if b is None:
            out.append(0.0)
            continue
        spread = a - b
        average = line.update(spread)
        out.append(0.0 if average is None else _signal_sign(spread - average))
    return out


def vol_momentum(
    prices: Iterable[float], window: int = 20, risk_window: int = 20, target: float = 0.01
) -> list[float]:
    """Cap momentum exposure at target / realized per-bar log volatility."""
    _indicator_window(window)
    stats = RollingStats(_indicator_window(risk_window, 2))
    target = _indicator_number(target, "target")
    if target <= 0:
        raise ValueError("target must be positive")
    prices = _indicator_prices(prices)
    out = [0.0] * len(prices)
    for i in range(1, len(prices)):
        pair = stats.update(math.log(prices[i]) - math.log(prices[i - 1]))
        if i >= window and pair is not None:
            sd = pair[1]
            direction = _signal_sign(prices[i] - prices[i - window])
            out[i] = direction * (target / sd if sd > target else 1.0)
    return out


def regression_trend(
    prices: Iterable[float], window: int = 20, min_r2: float = 0.25
) -> list[float]:
    """Slope sign for trailing log-price OLS windows meeting an R² threshold."""
    stats = RollingStats(_indicator_window(window, 2))
    min_r2 = _indicator_number(min_r2, "min_r2")
    if not 0 <= min_r2 <= 1:
        raise ValueError("min_r2 must be in [0, 1]")
    out = []
    for price in _indicator_prices(prices):
        stats.update(math.log(price))
        fit = stats.regression()
        out.append(_signal_sign(fit[0]) if fit and fit[1] >= min_r2 else 0.0)
    return out


def adaptive_trend(
    prices: Iterable[float], window: int = 10, fast: int = 2, slow: int = 30
) -> list[float]:
    """Direction of the latest change in Kaufman's adaptive moving average."""
    line = kama(prices, window, fast, slow)
    out = [0.0] * len(line)
    for i in range(window, len(line)):
        out[i] = _signal_sign(line[i] - line[i - 1])
    return out


def ensemble(prices: Iterable[float], window: int = 20) -> list[float]:
    """Equal blend of momentum, close breakout and regression trend."""
    _indicator_window(window, 2)
    prices = _indicator_prices(prices)
    out = [0.0] * len(prices)
    if len(prices) <= window:
        return out
    first = momentum(prices, window)
    second = breakout(prices, window)
    third = regression_trend(prices, window)
    for i in range(window, len(prices)):
        out[i] = (first[i] + second[i] + third[i]) / 3.0
    return out


def cash(prices: Iterable[float]) -> list[float]:
    """Explicit no-trade policy, eligible from the first close, zero cash yield."""
    return [0.0] * len(_indicator_prices(prices))


STRATEGIES = {
    fn.__name__: fn
    for fn in (
        momentum,
        breakout,
        reversion,
        trend,
        rsi_reversion,
        macd,
        vol_momentum,
        regression_trend,
        adaptive_trend,
        ensemble,
        cash,
    )
}


def signal(name: str, prices: Iterable[float], **params) -> list[float]:
    """Evaluate a registered strategy, returning signed unit-capped targets."""
    if not isinstance(name, str) or name not in STRATEGIES:
        raise ValueError("unknown strategy, choose from " + ", ".join(STRATEGIES))
    try:
        return STRATEGIES[name](prices, **params)
    except TypeError as exc:
        raise ValueError(f"invalid arguments for {name}: {exc}") from exc


def first_valid_decision(name: str, **params) -> int:
    """Earliest zero-based decision with a full history, even for a flat target."""
    signal(name, [], **params)  # Validate parameters without observing any prices.
    if name == "cash":
        return 0
    if name == "trend":
        return params.get("slow", 30) - 1
    if name == "macd":
        return params.get("slow", 26) + params.get("smooth", 9) - 2
    if name == "rsi_reversion":
        return params.get("window", 14)
    if name == "adaptive_trend":
        return params.get("window", 10)
    window = params.get("window", 20)
    if name == "vol_momentum":
        return max(window, params.get("risk_window", 20))
    if name in ("reversion", "regression_trend"):
        return window - 1
    if name in ("momentum", "breakout", "ensemble"):
        return window
    raise ValueError("strategy has no readiness rule")
