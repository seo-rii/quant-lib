"""Causal indicators. Each batch output is aligned to its input, with None during warmup."""

# Pre-event reference reading via public web, 2026-12-12. Independent Python code.
# ChartSchool, https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/
# technical-overlays/{moving-averages-simple-and-exponential,bollinger-bands,
# price-channels,kaufmans-adaptive-moving-average-kama}
# technical-indicators/{relative-strength-index-rsi,average-true-range-atr}

import math
from collections import deque
from typing import Iterable, Optional


def _indicator_number(value, name="value") -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            if math.isfinite(value):
                return float(value)
        except OverflowError:
            pass
    raise ValueError(f"{name} must be a finite number")


def _indicator_price(value) -> float:
    value = _indicator_number(value, "price")
    if value <= 0:
        raise ValueError("prices must be positive")
    return value


def _indicator_prices(prices: Iterable[float]) -> list[float]:
    if isinstance(prices, (str, bytes, dict, set, frozenset)):
        raise ValueError("prices must be an ordered numeric series")
    try:
        return [_indicator_price(x) for x in prices]
    except TypeError as exc:
        raise ValueError("prices must be an ordered numeric series") from exc


def _indicator_window(window, minimum=1) -> int:
    if type(window) is not int or not minimum <= window <= 2**31 - 1:
        raise ValueError(f"window must be an integer in [{minimum}, 2147483647]")
    return window


def _indicator_pair(fast, slow):
    if _indicator_window(fast) >= _indicator_window(slow):
        raise ValueError("fast must be smaller than slow")


class RollingStats:
    """Rolling population moments and OLS against bar index. Amortized O(1) per update."""

    def __init__(self, window: int):
        self.window = _indicator_window(window)
        self._front = []
        self._back = []
        self._moments = None

    @staticmethod
    def _push(stack, value, direction):
        # Each stack retains its prefix moments. Moving the back stack to the
        # front reverses insertion order, so new observations are prepended.
        n = len(stack)
        if not n:
            stack.append((value, value, 0.0, 0.0))
            return
        _, mean, m2, xy = stack[-1]
        delta = value - mean
        mean += delta / (n + 1)
        m2 += delta * (value - mean)
        xy += direction * delta * n / 2.0
        stack.append((value, mean, m2, xy))

    def update(self, value: float) -> Optional[tuple[float, float]]:
        """Return (mean, standard deviation) including this observation when ready."""
        value = _indicator_number(value)
        if len(self._front) + len(self._back) == self.window:
            if not self._front:
                while self._back:
                    self._push(self._front, self._back.pop()[0], -1)
            self._front.pop()
        self._push(self._back, value, 1)
        a, b = len(self._front), len(self._back)
        if a + b < self.window:
            return None
        _, mean, m2, xy = self._back[-1]
        if a:
            # Between-block contribution to centered sum(x*y): the distance
            # between the mean time indices of adjacent blocks is (a+b)/2.
            _, left, m2_left, xy_left = self._front[-1]
            delta = mean - left
            mean = left + delta * b / self.window
            m2 += m2_left + delta * delta * (a * b / self.window)
            xy += xy_left + delta * a * b / 2.0
        if not all(map(math.isfinite, (mean, m2, xy))):
            raise ValueError("rolling moments overflowed, rescale the observations")
        self._moments = m2, xy
        return mean, math.sqrt(max(0.0, m2) / self.window)

    def regression(self) -> Optional[tuple[float, float]]:
        """Return (slope per bar, R²). Flat and one-point windows give (0, 0)."""
        if self._moments is None:
            return None
        m2, xy = self._moments
        n = self.window
        if m2 <= 0 or n == 1:
            return 0.0, 0.0
        xx = n * (n * n - 1) / 12.0
        slope = xy / xx
        return slope, min(1.0, slope * xy / m2)


class EMA:
    """Exponential average with arithmetic seed and alpha = 2/(window+1)."""

    def __init__(self, window: int):
        self.window = _indicator_window(window)
        self._count = 0
        self._average = 0.0
        self._alpha = 2.0 / (window + 1)

    def update(self, value: float) -> Optional[float]:
        value = _indicator_number(value)
        self._count += 1
        weight = 1.0 / self._count if self._count <= self.window else self._alpha
        if weight == 1.0:
            self._average = value
        else:
            self._average += weight * (value - self._average)
        if not math.isfinite(self._average):
            raise ValueError("EMA overflowed, rescale the observations")
        return self._average if self._count >= self.window else None


class RSI:
    """Wilder RSI. The first valid reading needs window price changes."""

    def __init__(self, window: int = 14):
        self.window = _indicator_window(window)
        self._last = None
        self._gain = self._loss = 0.0
        self._count = 0

    def update(self, price: float) -> Optional[float]:
        price = _indicator_price(price)
        previous, self._last = self._last, price
        if previous is None:
            return None
        change = price - previous
        self._count = min(self.window, self._count + 1)
        self._gain += (max(change, 0.0) - self._gain) / self._count
        self._loss += (max(-change, 0.0) - self._loss) / self._count
        if self._count < self.window:
            return None
        total = self._gain + self._loss
        return 50.0 if total == 0 else 100.0 * (self._gain / total)


class Donchian:
    """Prior close channel with monotone queues, excluding the incoming close."""

    def __init__(self, window: int):
        self.window = _indicator_window(window)
        self._low = deque()
        self._high = deque()
        self._count = 0

    def update(self, price: float) -> Optional[tuple[float, float]]:
        price = _indicator_price(price)
        i = self._count
        bounds = None
        if i >= self.window:
            bounds = self._low[0][1], self._high[0][1]
            for queue in (self._low, self._high):
                if queue[0][0] == i - self.window:
                    queue.popleft()
        while self._low and self._low[-1][1] >= price:
            self._low.pop()
        while self._high and self._high[-1][1] <= price:
            self._high.pop()
        self._low.append((i, price))
        self._high.append((i, price))
        self._count += 1
        return bounds


def sma(values: Iterable[float], window: int = 20) -> list[Optional[float]]:
    """Simple trailing average."""
    stats = RollingStats(window)
    return [pair[0] if pair else None for pair in map(stats.update, values)]


def ema(values: Iterable[float], window: int = 20) -> list[Optional[float]]:
    """Arithmetic-seeded exponential average."""
    return list(map(EMA(window).update, values))


def rolling_std(values: Iterable[float], window: int = 20) -> list[Optional[float]]:
    """Trailing population standard deviation."""
    stats = RollingStats(window)
    return [pair[1] if pair else None for pair in map(stats.update, values)]


def zscore(values: Iterable[float], window: int = 20) -> list[Optional[float]]:
    """Current deviation in trailing population sigmas. A flat window maps to 0."""
    stats = RollingStats(window)
    out = []
    for value in values:
        pair = stats.update(value)
        if pair is None:
            out.append(None)
        else:
            mean, sd = pair
            out.append((value - mean) / sd if sd else 0.0)
    return out


def bollinger(
    values: Iterable[float], window: int = 20, width: float = 2.0
) -> list[Optional[tuple[float, float, float]]]:
    """Return (lower band, mean, upper band) using population standard deviation."""
    width = _indicator_number(width, "width")
    if width < 0:
        raise ValueError("width must be nonnegative")
    out = []
    for pair in map(RollingStats(window).update, values):
        if pair is None:
            out.append(None)
        else:
            mean, sd = pair
            lo, hi = mean - width * sd, mean + width * sd
            if not (math.isfinite(lo) and math.isfinite(hi)):
                raise ValueError("band overflowed, rescale or reduce width")
            out.append((lo, mean, hi))
    return out


def rolling_regression(
    values: Iterable[float], window: int = 20
) -> list[Optional[tuple[float, float]]]:
    """OLS of values on equally spaced bar numbers, including an intercept."""
    stats = RollingStats(window)
    out = []
    for x in values:
        stats.update(x)
        out.append(stats.regression())
    return out


def rsi(prices: Iterable[float], window: int = 14) -> list[Optional[float]]:
    """Wilder relative strength index on a 0-100 scale."""
    return list(map(RSI(window).update, prices))


def donchian(prices: Iterable[float], window: int = 20) -> list[Optional[tuple[float, float]]]:
    """Prior window of closes as (low, high)."""
    return list(map(Donchian(window).update, prices))


def kama(
    prices: Iterable[float], window: int = 10, fast: int = 2, slow: int = 30
) -> list[Optional[float]]:
    """Kaufman adaptive moving average with a window-price mean as seed."""
    _indicator_pair(fast, slow)
    path = RollingStats(window)
    prices = _indicator_prices(prices)
    out = [None] * len(prices)
    if len(prices) < window:
        return out
    fast_rate, slow_rate = 2.0 / (fast + 1), 2.0 / (slow + 1)
    level = prices[0]
    for i in range(1, len(prices)):
        pair = path.update(abs(prices[i] - prices[i - 1]))
        if i < window:
            level += (prices[i] - level) / (i + 1)
        else:
            travel = pair[0]
            net = abs(prices[i] - prices[i - window]) / window
            efficiency = min(1.0, net / travel) if travel else 0.0
            rate = (slow_rate + efficiency * (fast_rate - slow_rate)) ** 2
            level += rate * (prices[i] - level)
        if i >= window - 1:
            out[i] = level
    if window == 1:
        out[0] = prices[0]
    return out


def atr(
    high: Iterable[float], low: Iterable[float], close: Iterable[float], window: int = 14
) -> list[Optional[float]]:
    """Wilder average true range in price units, seeded by the mean true range."""
    _indicator_window(window)
    high, low, close = map(_indicator_prices, (high, low, close))
    if not len(high) == len(low) == len(close):
        raise ValueError("high, low, close must have equal lengths")
    out = []
    level = 0.0
    for i, (hi, lo, last) in enumerate(zip(high, low, close)):
        if not lo <= last <= hi:
            raise ValueError("each bar requires low <= close <= high")
        prev = close[i - 1] if i else last
        true_range = max(hi, prev) - min(lo, prev)
        level += (true_range - level) / min(i + 1, window)
        out.append(level if i + 1 >= window else None)
    return out
