# Causal signals from completed bars

[한국어](technical.ko.md) · [Source](../apthq/technical.py) · [Tests](../tests/test_technical.py)

Feed aligned arrays in increasing time order with positive low ≤ close ≤ high and nonnegative volume. Outputs are decisions available **after** each bar closes. Allow for execution latency when turning signals into trades. These examples use illustrative parameters.

```python
from apthq.technical import trend_filter, atr_trailing, confirmed_pivots, volume_filter

p = [10, 11, 12, 13, 14, 15]
h, low = [x + 1 for x in p], [x - 1 for x in p]
v = [1, 3, 1, 2, 2, 2]
w = trend_filter(h, low, p, v, window=2, confirm=2)
assert w == [0, 0, 0, 1, 1, 1]
print(atr_trailing(h, low, p, w, window=2))
assert confirmed_pivots([10, 13, 12, 11], [8, 9, 8, 7], 1, 2)[3] == (None, 13)
print(volume_filter(p, v, train=3))
```

## Signal timing

- `session_vwap(high, low, close, volume, sessions=None)` accumulates typical price (H+L+C)/3 weighted by volume. Supply nondecreasing integer session IDs to reset at session boundaries. Omission treats the series as one session. Zero volume leaves the average unchanged and gives None before the first positive volume. This bar approximation can differ from trade-level VWAP.
- `adx(high, low, close, window=14)` compares upward high changes to downward low changes. Only the larger positive move survives, ties score zero. Wilder smoothing seeds each series with a mean then uses weight 1/window. From index window the result is (ADX, +DI, −DI). Each DI is 100 times smoothed directional movement divided by smoothed true range. ADX smooths 100 times absolute DI difference divided by the DI sum. Zero denominators give zero. ADX becomes available at 2×window−1. Unavailable rows or ADX values are None.
- `trend_filter(high, low, close, volume, sessions=None, window=14, threshold=25, confirm=5)` requires confirm consecutive closes strictly on one side of VWAP including the current close, matching DI direction and ADX ≥ threshold. It returns +1, −1 or zero. Session changes, ties and zero volume reset the streak. ADX continues across sessions.
- `confirmed_pivots(high, low, left=8, right=8)` emits (support, resistance) at t for a unique low or high at t−right within the last left+right+1 bars. Missing values are None. A level is never backdated. Retain confirmed levels separately if needed.
- `atr_trailing(high, low, close, targets, window=14, multiple=3)` starts flat until ATR is available. Set the initial stop one multiple of ATR away from the entry signal close. Test the old stop against this bar's low for longs and high for shorts before tightening from the new favorable extreme. After a hit, suppress that side until the input turns flat or reverses. This changes desired weights in [−1,1]. It does not assume a fill at the stop or account for order latency.

## Freeze the thresholds

`volume_filter(prices, volume, train, return_q=.9, low_q=.05, high_q=.2)` uses the first train log changes (train ≥ 2) to fit price and volume quantiles by linear interpolation. Exclude volume changes adjacent to zero volume or with absolute log change > 3. Price changes stay intact. No valid training volume change raises an error. The first eligible observation is index train+1. Training weights are zero. Later weights are one except when a positive log return reaches the frozen cutoff and a negative log volume change lies in the inclusive fitted band. This sets weight to zero for that observation. Missing test changes stay long. Inspect valid_training_changes, missing_test_changes and neutral_count. Compare against constant exposure over the identical test window with equal delay and fees.

### Sources

In the local Udemy archive, lessons 48–49, 60 and 64–65 of *Algorithmic Trading Strategies in Python* (5267590) inspired VWAP confirmation, delayed pivots and ATR exits. *Cryptocurrency Algorithmic Trading with Python and Binance* (4292024, 138, 146–147) discusses the price-volume hypothesis and a forward period where it weakened. Our rules and defaults are independent adaptations. [ChartSchool](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-indicators/average-directional-index-adx) describes Wilder's directional movement.
