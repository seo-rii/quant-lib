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

## Pricing and risk budget

```python
from apthq.pricing import black_scholes, implied_vol, kelly, position_size

quote = black_scholes(100, 100, 1, 0.05, 0.2)
assert round(quote["price"], 4) == 10.4506
assert abs(implied_vol(quote["price"], 100, 100, 1, 0.05) - 0.2) < 1e-8
assert position_size(10000, 100, 95, 0.01, lot=3, fee_bps=10)["units"] == 18
assert round(kelly(0.6, 1)["weight"], 3) == 0.1
```

[European Black–Scholes–Merton](https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.BlackScholes.DividendsGreeks.html) assumes continuous rates and dividend yields, constant volatility and no early exercise. Enter decimals, years and positive spot, strike, time and volatility. Choose `kind="call"` or `"put"`. Delta and gamma refer to spot, theta is per calendar year, vega and rho are per 1.0 absolute volatility and rate change. Divide the latter two by 100 for one percentage point. Implied volatility bisects 64 times on the open bracket (1e−8, 10). It rejects endpoint prices including numerically indistinguishable deep intrinsic values.

`position_size` divides equity × risk_fraction by absolute entry-to-stop distance plus fees at both prices, rounded down to valid lots. Check notional against cash independently. Gaps can exceed the assumed loss. For a binary wager `kelly` computes p−(1−p)/payoff then clips the fractional result to [0, cap]. The default fraction is 0.5. See [Busseti, Ryu and Boyd](https://www.web.stanford.edu/~boyd/papers/kelly.html) for a richer constrained treatment. This simplified formula assumes fixed odds and an estimated probability, and offers no drawdown guarantee. All examples are illustrative simulated calculations.
