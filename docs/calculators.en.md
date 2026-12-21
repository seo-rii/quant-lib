# Execution and calculators

[한국어](calculators.ko.md) · [Execution](../apthq/execution.py) · [Pricing](../apthq/pricing.py) · [JSON requests](../examples/calls.json)

## Observe, decide, reconcile

```python
from apthq.execution import book_features, target_order, sweep, replay_book

bids, asks = [[99, 6], [98, 3]], [[101, 2], [102, 3]]
features = book_features(bids, asks, previous=[99, 3, 102, 5])
assert features["weighted_mid"] == 100.5 and features["ofi"] == 1
order = target_order(1000, 1000, 0, 0.5, 99, 101, max_units=6)
fill = sweep(asks, order["quantity"], order["limit"], fee_bps=2)
assert fill["filled"] == 2 and fill["remaining"] == 3

books = [{"bids": bids, "asks": asks} for _ in range(3)]
orders = [{"units": 5, "limit": 101}, {"units": 0}, {"units": 0}]
ledger = replay_book(books, orders, cash=1000, max_units=6, lag=1)
assert ledger["position"] == 0 and ledger["cash"] == 996
```

Each level is [positive price, positive integer units]. Sort bids strictly descending, asks ascending, best bid below best ask. At top prices b,a and sizes x,y, weighted mid is (ax+by)/(x+y). Imbalance is (x−y)/(x+y). Depth imbalance aggregates all submitted levels. Following [Cont, Kukanov and Stoikov](https://arxiv.org/abs/1011.6402), `book_features` compares to the previous best quote. Equal bid prices contribute the depth change, a better bid adds new size and a worse bid removes old size. Asks reverse the sign. Sparse snapshots omit intervening events.

- `target_order` rounds the midpoint-based position toward zero, enforces the unit cap, limits buys by cash including fees, then rounds the order toward zero by lot. The limit is the touch. Set `allow_short=True` explicitly for shorts. Account for existing orders and short collateral separately.
- `sweep` consumes asks for buys and bids for sells up to an inclusive limit. It returns signed fills and residual, volume-weighted average price, commission and cash delta. No fill gives null VWAP. The caller must provide fresh levels. The function does not mutate depth.
- `replay_book` starts flat. Each instruction gives **desired units** and optionally a limit. After the delay the order is desired minus actual holdings. Unfilled residual expires. The next instruction is compared with actual fills. Excessive inventory, unaffordable execution and insolvency raise errors. Mark each event at the midpoint without forced liquidation. No resting queue, impact, financing or matching priority is simulated. MCP `book_replay` returns an abbreviated ledger.
- `schedule(quantity, volumes)` apportions integer units by largest remainder. Equal nonzero weights approximate TWAP. Forecast weights approximate VWAP participation. Use only volume forecasts available at decision time.

## Inventory-aware quotes

`maker_quote` adapts the reservation-price intuition of [Avellaneda and Stoikov](https://math.nyu.edu/~avellane/HighFrequencyTrading.pdf). Supply absolute volatility σ in price per square root of the horizon unit, positive risk aversion γ, positive exponential fill decay k as `intensity` and remaining time τ. Let A = γσ²τ. Reservation = mid + edge − inventory × A. Half spread = A/2 + log(1+γ/k)/γ. Round bids down and asks up to `tick`. Suppress the side increasing exposure at the inventory bound. Cap **quantity** separately and check marketability against the live simulated book. The heuristic does not predict queue fills.

## Orders around a fair value

`fair_value(bids, asks, min_units=1)` derives four reference prices from one book. `mid` averages the touch and `weighted_mid` weights it by top size. `wall_mid` averages the largest resting level on each side, nearest the touch on ties. `filtered_mid` averages the best level per side holding at least `min_units` and is null when a side has none. Use the [book forecast comparison](making.en.md) to see which one explains later prices.

`quote_plan(bids, asks, fair, position, limit, take_edge=0, make_edge=1, tick=1, skew=0, clear=None, quote_size=None)` builds an ordered list. Every bid and ask at every level must be an exact multiple of `tick`. An off-grid price raises `ValueError` before any orders are planned. The reference is fair − skew × position and may fall between ticks.

1. **take** — hit opposite levels, nearest first, that beat the reference by at least `take_edge` and by more than zero.
2. **clear** — with `clear` set and expected inventory beyond it after step 1, unwind the excess at levels at or above fair for sells, at or below for buys. Skew is not applied here.
3. **make** — round the reference minus or plus `make_edge` to the tick on the safe side. A rounded price equal to the reference moves one tick away. If the best same-side level rests behind that price, step only one tick ahead of it. If that level sits at or ahead of the price, the quote stays at the price. Stay at least one tick away from the remaining opposite quotes.

Total buys never exceed limit − position and total sells never exceed limit + position, so any combination of fills keeps inventory inside `position_range`. `quote_size` caps each resting order. Price comparisons use exact decimals. Either side of the book may be empty. Fill probability, queue position, fees and other open orders are ignored. Where orders persist across steps, check outstanding quantity with [post_only_quote](making.en.md).

```python
from apthq.execution import fair_value, quote_plan

assert fair_value([[9998, 3], [9996, 25]], [[10002, 4], [10004, 25]])["wall_mid"] == 10000
plan = quote_plan([[10001, 5], [9996, 25]], [[10004, 25]], fair=10000, position=45, limit=50)
assert [(o["kind"], o["side"], o["price"], o["quantity"]) for o in plan["orders"]] == [
    ("take", "sell", 10001, 5),
    ("make", "buy", 9997.0, 5),
    ("make", "sell", 10003.0, 90),
]
```

The take, clear and make steps and the wall reference generalize the [public Frankfurt Hedgehogs write-up](https://github.com/HendrikMS/imc-prosperity-3). None of its product-specific numbers are used.

## Pricing and risk budget

```python
from apthq.pricing import black_scholes, implied_vol, kelly, position_size

quote = black_scholes(100, 100, 1, 0.05, 0.2)
assert round(quote["price"], 4) == 10.4506
assert abs(implied_vol(quote["price"], 100, 100, 1, 0.05) - 0.2) < 1e-8
assert position_size(10000, 100, 95, 0.01, lot=3, fee_bps=10)["units"] == 18
assert round(kelly(0.6, 1)["weight"], 3) == 0.1
```

[European Black–Scholes–Merton](https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.BlackScholes.DividendsGreeks.html) assumes continuous rates and dividend yields, constant volatility and no early exercise. Enter decimals, years and positive spot, strike, time and volatility. Choose `kind="call"` or `"put"`. Delta and gamma refer to spot, theta is per calendar year, vega and rho are per 1.0 absolute volatility and rate change. Divide the latter two by 100 for one percentage point. `implied_vol` combines Newton steps with bisection on the open bracket (1e−8, 10) and returns one number. It rejects endpoint prices including numerically indistinguishable deep intrinsic values.

`position_size` divides equity × risk_fraction by absolute entry-to-stop distance plus fees at both prices, rounded down to valid lots. Check notional against cash independently. Gaps can exceed the assumed loss. For a binary wager `kelly` computes p−(1−p)/payoff then clips the fractional result to [0, cap]. The default fraction is 0.5. See [Busseti, Ryu and Boyd](https://www.web.stanford.edu/~boyd/papers/kelly.html) for a richer constrained treatment. This simplified formula assumes fixed odds and an estimated probability, and offers no drawdown guarantee. All examples are illustrative simulated calculations.

## Inspect implied volatility and derivatives

```python
from apthq.pricing import iv_diagnostics
from apthq.options import greek_check

iv = iv_diagnostics(10.45, 100, 100, 1, 0.05)
assert iv["converged"] and abs(iv["residual"]) < 1e-10
assert round(iv["vol"], 6) == 0.199984
check = greek_check(100, 100, 1, 0.05, 0.2)
assert max(check["absolute_error"].values()) < 1e-6
```

`iv_diagnostics(price, spot, strike, years, rate, kind="call", dividend=0, price_tol=1e-10, vol_tol=1e-10, max_iter=128)` starts at 0.2. After evaluating the price it tightens the volatility bracket. A [Newton update](https://www.interactivebrokers.com/campus/ibkr-quant-news/implied-volatility-formulation-computation-and-robust-numerical-methods/) subtracts the signed pricing error divided by vega. Bisect when vega vanishes, the candidate leaves the open bracket, or the previous Newton step failed to reduce the absolute error by a factor of four. The bracket endpoints themselves are excluded from the initial price test. Both tolerances must be positive and the iteration cap must be 1–256.

- `residual` is model premium minus input premium in price units. `vega` is price change per unit of annualized volatility. The example reprices to 10.45 with vega about 37.52. When vega is small, a tiny price discrepancy can correspond to a large volatility difference. Recompute with bid and ask separately to check sensitivity.
- `iterations` counts trial prices after the initial bracket check. It equals one plus `newton_steps` plus `bisections`. `bracket_width` is the remaining search interval in volatility units. A precise price match may stop the solver while the bracket is still wide.
- `exact_price` means equality in floating-point arithmetic. `price_tolerance` requires both a small residual and a local volatility correction within tolerance. `bracket_tolerance` means the volatility interval is narrow. Check `price_within_tolerance` separately. `max_iterations`, `machine_precision` and `flat_price` set `converged=False`. `vol_resolution` is the volatility change caused by one unit in the last place of the quote, ulp(price)/vega. Above 1e−6 the stop reason becomes `flat_price`. No finite bracket can establish reliable IV when quoted time value rounds away.

[`greek_check(spot, strike, years, rate, vol, kind="call", dividend=0, step=0.01)`](../apthq/options.py) reprices both sides of each perturbation. Spot, volatility and years use relative steps. The rate step is absolute. Use 0 < step < 0.5. Delta, vega and rho use central differences. Theta reverses the sign of the time-to-expiry derivative. Gamma uses [P(S+h) − 2P(S) + P(S−h)]/h². [Richardson extrapolation](https://ece.uwaterloo.ca/~dwharder/NumericalAnalysis/12Differentiation/richardson/complete.html) combines the `coarse` and `fine` differences as (4D(h/2) − D(h))/3. Compare `absolute_error` with the analytic Greeks over several step sizes. Cancellation can dominate tiny perturbations, particularly for gamma and near expiry.

Use [exposure-based quote calibration](making.en.md) before applying inventory limits, [integer execution schedules](costs.en.md) for capacity constraints and [tree or Asian pricing](derivatives.en.md) for different exercise or payoff conventions. Suggested reading from the supplied list includes B9, chapters 3, 4.1 and 8.1–8.2 on numerical methods.

## Quantity at an exact boundary

```python
import math
from apthq.execution import target_order
from apthq.pricing import position_size

for lot in (1, 5):
    order = target_order(50000, 50000, 0, 0.29, 99, 101, 200, lot=lot)
    assert order["quantity"] == 145
assert target_order(1, 0.30, 0, 1, 0.09, 0.10, 100)["quantity"] == 3
below = math.nextafter(0.3003, 0.0)
assert target_order(1, below, 0, 1, 0.09, 0.10, 100, fee_bps=10)["quantity"] == 2
assert target_order(1, 0.3003, 0, 1, 0.09, 0.10, 100, fee_bps=10)["quantity"] == 3
assert position_size(1, 0.2, 0.1, 0.3)["units"] == 3
```

For `target_order`, truncate equity × weight / mid toward zero before the position cap. Subtract current inventory, limit a buy by floor(cash / [ask × (1 + fee_bps/10,000)]) and truncate the order toward zero by lot. With shorts enabled, the target at weight −0.29 is −145 in the first example. The lot constraint applies to the order delta. `position_size` uses the loss at the stop including entry and exit fees.

Both helpers convert each finite input using `Fraction(str(x))` **before** computing prices or ratios. The calculation treats the API's decimal representation as exact. Earlier float conversions can already have removed information, so pass integer ticks and minor currency units where possible. There is no blanket epsilon. In the second case, 0.3003 buys three units at 0.10 with 10 bp fees. The immediately smaller float buys two. `replay_book` retains exact cash changes between fills and rejects a negative balance. Public money summaries and equity marks use floats. See [boundary tests](../tests/test_execution_edges.py) and the [C++ comparison](contracts.en.md).
