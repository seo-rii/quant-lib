# Porting between Python and C++
[한국어](contracts.ko.md) · [Index](../README.md)

|Policy|Python|C++|
|---|---|---|
|EMA seed|first window SMA, earlier None|first observation|
|Reversion reference|includes current bar|previous window|
|Volatility sizing|log returns, population SD|simple returns, sample SD|
|Passive trade input|resting side|signed aggressor|
|No fill VWAP|None|0|
|Ledger|multi-asset cash and unit reservation|single asset, borrowing possible|
|Prices|currency|integer ticks for book operations|
|Ruin|weight replay stays at 0|Performance needs positive equity|

```python
from apthq.indicators import ema

assert ema([1, 2, 3, 4], 3) == [None, None, 2, 3]
cpp = [1.0]
for x in [2, 3, 4]:
    cpp.append(0.5 * x + 0.5 * cpp[-1])
assert cpp == [1, 1.5, 2.25, 3.125]


def aggressor(resting, size):
    return -size if resting == "buy" else size


assert aggressor("buy", 3) == -3
```

To match the Python EMA feed only the window mean into a new C++ Ema, then the subsequent prices. Convert tick values back to cash with tick size and multiplier. Convert unfilled VWAP to missing before averaging. Test identical conventions on shared inputs. For random methods supply the same draws or compare distributions, since generators can differ. [C++ source](../cpp/apthq.hpp) · [Python](../apthq/indicators.py)
