# From observations to positions

[한국어](signals.ko.md) · [Strategies](../apthq/signals.py) · [Indicators](../apthq/indicators.py) · [Tests](../tests/test_signals.py)

## Quick experiment

```python
from apthq.signals import signal
from apthq.backtest import backtest

p = [100, 99, 102, 103, 101, 99, 98, 102, 103]
w = signal("breakout", p, window=2)
assert w == [0, 0, 1, 1, -1, -1, -1, 1, 1]
trial = backtest(p, w, lag=1, fee_bps=2)
print(trial["stats"]["total_return"])
```

At offset 2 the price of 102 beats the previous two closes. With a one-bar delay the first long exposure starts at 103 and experiences the fall to 101. The loss in this toy example shows why execution time matters.

Each target is the **desired signed portfolio weight** after observing close `t`. Zero means flat, −1 means fully short. Every function uses only the prefix ending at `t`. Supply finite, strictly positive closes, oldest first, with consistent spacing. Use `int` or `float`. Missing or invalid prices raise `ValueError`. Batch functions return lists aligned with the entire input. Indicators use `None` during warmup, strategies use `0.0`. An empty series returns an empty list.

For a long-only simulation, clamp weights with `[max(x, 0.0) for x in w]`. To use several assets, first normalize the combined portfolio to the stated constraints. Reconcile orders with actual fills, position limits, tick size and fees in your execution model.

## Strategy reference

Call `signal(name, prices, **params)` or import the named function from `apthq.signals` and pass `prices` first. `STRATEGIES` maps each name to its callable. The first index below is zero-based and denotes eligibility, even when the target stays flat. Let `w` denote `window`. All spans are integers between 1 and 2,147,483,647, with `fast < slow` wherever used.

| Name and defaults after prices | First index | Rule and failure mode |
| --- | --- | --- |
| `cash()` | 0 | Deliberately stay flat with zero cash yield. Add this rule explicitly to include the no-trade option. |
| `momentum(window=20, threshold=0.0)` | `w` | Take the sign of the simple return over `w` bars when magnitude exceeds the nonnegative decimal threshold. Oscillation near the threshold increases turnover. |
| `breakout(window=20)` | `w` | Go long above the previous `w` closes, short below them. Hold through ties and inside moves. A false breakout can linger. |
| `reversion(window=20, entry=2.0, exit=0.5)` | `w-1` | Fade a closing price z-score at or beyond ±entry. Exit a long at `z >= -exit` and a short at `z <= exit`. An opposite extreme reverses immediately. Persistent trends can hurt. Require `w >= 2` and `0 <= exit < entry`. |
| `trend(fast=10, slow=30)` | `slow-1` | Sign of fast EMA minus slow EMA. Short spans react faster and can whipsaw. |
| `rsi_reversion(window=14, lower=30.0, upper=70.0)` | `w` | Long at or below lower, short at or above upper, exit across 50 or reverse at the opposite bound. Strong trends can pin RSI. Require `0 <= lower < 50 < upper <= 100`. |
| `macd(fast=12, slow=26, smooth=9)` | `slow+smooth-2` | Sign of EMA spread minus its `smooth`-span EMA. A decelerating rise can trigger a short. Smoothing by one yields zero. |
| `vol_momentum(window=20, risk_window=20, target=0.01)` | `max(w,risk_window)` | Momentum sign times `min(1, target / sd)`. Use the last `risk_window >= 2` log returns and positive per-bar target. At zero volatility use unit sizing. A shock can arrive before risk scales down. |
| `regression_trend(window=20, min_r2=0.25)` | `w-1` | Sign of log-price slope when R² ≥ `min_r2` in [0, 1]. Require `w >= 2`. A high in-window fit says little about future prices. |
| `adaptive_trend(window=10, fast=2, slow=30)` | `w` | Sign of the change in Kaufman's adaptive average. Reduced smoothing lag on directional runs can make reversals abrupt. |
| `ensemble(window=20)` | `w` | Average momentum, breakout and regression trend using the same `w >= 2`. All three can share directional risk. |

`first_valid_decision("momentum", window=4)` returns 4 even if prices never move. With lag one the first possible fill is at index 5 and measuring one return needs prices through index 6. [Research comparisons](research.en.md) distinguish this history requirement from a first nonzero target or first actual trade.

The close participates in the z-score mean and population standard deviation. Consequently the largest attainable absolute z-score is √(w−1). With four bars a threshold of two never fires. Floating-point results near exact ties can depend on rounding. Assess turnover and stability across nearby settings with held-out data, including higher costs and longer delays.

## Indicator reference

Import from `apthq.indicators`. Each function takes one series first unless noted. Generic `values` may be signed. Price functions require positive observations.

| Function | First index | Output at each ready bar |
| --- | --- | --- |
| `sma(values, window=20)` | `w-1` | Trailing mean including the current observation |
| `ema(values, window=20)` | `w-1` | SMA seed followed by exponential updates with α = 2/(w+1) |
| `rolling_std(values, window=20)` | `w-1` | Population standard deviation with divisor `w` |
| `zscore(values, window=20)` | `w-1` | Current deviation divided by population standard deviation, zero for a flat window |
| `bollinger(values, window=20, width=2.0)` | `w-1` | `(mean − width × sd, mean, mean + width × sd)`, width ≥ 0 |
| `rolling_regression(values, window=20)` | `w-1` | OLS with intercept against bar index, `(slope, R²)`. Flat or one-point windows yield `(0, 0)` |
| `rsi(prices, window=14)` | `w` | Wilder-smoothed gains as a percentage of smoothed absolute changes. Use 50 when both gains and losses vanish |
| `donchian(prices, window=20)` | `w` | `(minimum, maximum)` of the preceding `w` closes, excluding the incoming close |
| `kama(prices, window=10, fast=2, slow=30)` | `w-1` | SMA seed. Efficiency is absolute net change divided by total absolute moves over `w` intervals, zero for a flat path. Square the interpolation from slow to fast EMA rate to get the update coefficient |
| `atr(high, low, close, window=14)` | `w-1` | Wilder-smoothed true range in price units. Include the previous close in the high-low span, use high-low alone for the first bar. Supply equal lengths with `low <= close <= high` |

## Incremental decisions

```python
from apthq.indicators import Donchian, EMA, RSI, RollingStats

channel, baseline = Donchian(20), EMA(30)
oscillator, stats = RSI(14), RollingStats(20)
for price in range(100, 142):
    bounds = channel.update(price)
    average = baseline.update(price)
    strength = oscillator.update(price)
    moments = stats.update(price)  # (mean, sd)
    fit = stats.regression()  # (slope, R²), no second update
    if bounds and average is not None and price > max(bounds[1], average):
        print(price, strength, fit)
```

Start fresh objects for independent streams. Each `update` takes amortized O(1) time. EMA and RSI retain constant space. Donchian uses monotone queues. RollingStats combines centered moments from two stacks to avoid subtracting large raw sums or repeatedly downdating a vanishing variance. Both use O(min(bars, window)) storage. Batch algorithms take O(bars) time and up to O(bars) storage. Rescale extreme inputs before computing second moments.

## Design sources

These are independent, simplified implementations. Public pages consulted on 2026-12-12 inform the concepts and formulas, without implying replicated returns.

- [Moskowitz, Ooi & Pedersen, Time series momentum](https://doi.org/10.1016/j.jfineco.2011.11.003) motivates trading the direction of an asset's own past return. Here horizons are arbitrary bars and the signal uses closes.
- [Moreira & Muir, Volatility Managed Portfolios](https://www.nber.org/papers/w22208) motivates reducing exposure at high volatility. Our sizing uses capped inverse standard deviation.
- ChartSchool covers [price channels](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/price-channels), [Bollinger Bands](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/bollinger-bands), [moving averages](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/moving-averages-simple-and-exponential) and [KAMA](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/kaufmans-adaptive-moving-average-kama). The channel here uses closes, and position transitions are local design choices.
- ChartSchool also explains [MACD](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/macd-moving-average-convergence-divergence-oscillator), [RSI](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/relative-strength-index-rsi) and [ATR](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/average-true-range-atr).
