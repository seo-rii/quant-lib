# Porting between Python and C++
[한국어](contracts.ko.md) · [Index](../README.md)

|Policy|Python|C++|
|---|---|---|
|EMA seed|first window SMA, earlier None|`Ema` uses the first observation, `SeededEma` matches Python|
|Reversion reference|includes current bar|previous window by default, `include_current=true` matches Python|
|Momentum dead band|`threshold`|`Momentum(lag, threshold)`, default 0|
|Quote plan prices|any tick, decimal arithmetic|integer ticks, `long double`|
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

To match the Python EMA use `SeededEma`, or feed only the window mean into a new C++ Ema, then the subsequent prices. When g++ is present, [`tests/test_cpp_parity.py`](../tests/test_cpp_parity.py) compiles [`cpp/parity.cpp`](../cpp/parity.cpp) and compares `SeededEma`, `Momentum`, `Reversion`, `fair_value` and `quote_plan` with Python on identical inputs. Convert tick values back to cash with tick size and multiplier. Convert unfilled VWAP to missing before averaging. Test identical conventions on shared inputs. For random methods supply the same draws or compare distributions, since generators can differ. [C++ source](../cpp/apthq.hpp) · [Python](../apthq/indicators.py)

## Reproduce numerical boundaries

| Fixture | Python | C++ |
|---|---|---|
| Three-close channel, 10, 11, 12, 12 | 0, strict tie | 0 |
| Last value read as 12.0000000000000001 | 0 on binary64 | 1 with a 64-bit significand when read directly into `long double` |
| Integer ticks 1000, 1100, 1200, 1201 | 1 | 1 |
| Ahead 29, cancellation 100 × 29/100, then trade 1 | fills 1 with `cancel_ratio=[29,100]` | fills 1 with `book_cancel_ratio(100,100,29,100)` |
| Ahead 1, two unit cancellations × 1/2, then trade 1 | event 0, carry 1 | default 0, carry 1 |

Both breakouts compare with the prior window and preserve the previous side on equality. The fourth decimal value rounds to 12 on CPython binary64. Linux GNU C++17 and C++20 in our test used `std::numeric_limits<apthq::Real>::digits == 64` and preserved the difference with the literal `12.0000000000000001L`. If `long double` has 53 significant bits or the value passes through `double` first, the difference can disappear. Convert decimal source text to common integer ticks **before** any float conversion and keep tick counts exactly representable in both signal engines, for example within 2⁵³. Compare [Python cases](../tests/test_execution_edges.py) with [C++ cases](../cpp/test.cpp).

Python sizes target inventory using decimal representations for equity, weight, touch prices and cash. At 50,000 equity and cash, 0.29 weight and 99/101 quotes, both lots 1 and 5 give 145 units. C++ `target_order` takes an integer goal directly. Supply 145 with sufficient position and order caps. Its separate `cash_order` still models costs in floating point. For queue cancellations, transmitting integer n and d avoids dependence on whether the platform rounds 100 × 0.29 to exactly 29.

## Resolve the C++ header before bundling

With a standalone line `#include "apthq.hpp"`, `python3 -m apthq bundle` first checks for `apthq.hpp` **next to the entry file**. If present, this local file overrides [cpp/apthq.hpp](../cpp/apthq.hpp). Otherwise the bundled source uses the repository header. Inspect the chosen file before bundling. Record its path and content hash along with the compiler flags, target and generated source hash. A stale adjacent header can change results even at the same repository revision.
