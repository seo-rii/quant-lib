# Passive execution and adverse selection

[한국어](making.ko.md) · [Replay](../apthq/making.py) · [Tests](../tests/test_making.py) · [Quote calculation](calculators.en.md)

Use `passive_replay` for a single instrument when the data distinguish trades from external cancellations at specific prices. For aggressive orders that consume the displayed book immediately, use `replay_book`. A sequence of midpoints alone cannot tell you which orders filled.

## Work through a fill

```python
from apthq.making import passive_replay

events = [
    {
        "kind": "place",
        "mid": 100,
        "id": "b",
        "side": "buy",
        "price": 99,
        "units": 3,
        "ahead": 4,
    },
    {"kind": "reduce", "mid": 100, "side": "buy", "price": 99, "units": 3},
    {"kind": "trade", "mid": 100, "side": "buy", "price": 99, "units": 5},
    {"kind": "mark", "mid": 97},
    {"kind": "cancel", "mid": 98, "id": "b"},
]
r = passive_replay(events, inventory_limit=3, cancel_fraction=0.5, horizons=[1, 2])
assert (r["filled_units"], r["cancelled_units"]) == (2, 1)
assert r["fills"][0]["spread_capture"] == 1
assert r["markouts"] == {"1": -2, "2": -1}
assert r["pnl"] == -2
```

At price 99 there are four units ahead. Of three external cancellations we attribute one to the front of the queue. A trade for five clears the remaining three ahead and fills two of our units. The last unit rests until cancellation. The fill initially captures one price unit per unit bought. One event later the midpoint is 97, two below the fill price. At the final mark we have cash −198 and inventory worth 196. This is a loss of two before fees, even though the order earned a positive spread at execution.

## Event contract

Pass a chronological list of dictionaries. Every event has `kind` and a finite positive `mid`. Input position is the event clock. Use identical price units across the sequence, preferably integer ticks.

| kind | Additional inputs | Effect |
|---|---|---|
| `place` | `id`, `side`, `price`, `units`, `ahead` | Enter a resting buy below mid or sell above mid. Supply a unique nonempty string ID, positive integer units and nonnegative integer quantity already ahead. Allow one active order per side and price. |
| `trade` | `side`, `price`, `units` | Report positive traded units on the **resting** side. A sell hitting a bid is `side="buy"`. At the matching level, consume ahead first and fill up to our remaining units. By default only trades at exactly that price count. With `trade_through=True` a print at a worse price is taken to have passed our better-priced orders on that side first. Starting from the best price, each consumes its queue ahead and then fills at its own price. The historical record held no such order, so these fills are an assumption. |
| `reduce` | `side`, `price`, `units` | By default remove up to floor(units × cancel_fraction) from external quantity ahead. This never creates a fill. |
| `cancel` | `id` | Remove the unfilled remainder of an active order. Replacement requires a fresh ID and queue estimate. |
| `mark` | — | Update valuation only. |

At placement, current position plus all outstanding buy units must stay at or below `inventory_limit`. Position minus all outstanding sell units must stay at or above its negative. This accounts for either side filling in isolation. Invalid events or limit breaches raise `ValueError`. Preprocess duplicate market messages and apply any venue latency before replay.

## Accounting and diagnostics

- Start flat at `initial_cash=0`. Positive `maker_bps` charges a fee on executed notional, negative values give a rebate. Final `pnl` is cash plus position × last mid minus initial cash. Inventory is marked without a forced close. Model funding, margin, hidden liquidity and close-out costs separately.
- Compare `placed_units`, `filled_units` and `cancelled_units` with `remaining` in `open_orders`. Each outstanding order also reports `ahead`. `fill_ratio` measures filled units divided by placed units. `peak_inventory` is maximum absolute position.
- Each record in `fills` identifies its zero-based `event`, order `id`, side, price and units. For sign s = +1 on buys and −1 on sells, `spread_capture` is s × (mid at fill − price). `markout` at horizon h is s × (mid at event + h − price). Both are per unit before fees. Default `horizons=(1, 5)` counts all events including placements and cancellations.
- Use distinct positive integer horizons. Output keys are strings. Missing future observations produce `None`. `markouts` weights only available observations by filled units for each horizon. Check the corresponding denominator in `markout_units`. Use future mids solely for evaluation. Compare identical order flow with `cancel_fraction` 0 (default), 0.5 and 1 to measure sensitivity to queue assumptions.
- CLI and MCP expose `passive_replay` with the same arguments, up to 10,000 events and 16 horizons. They show the last ten fills and open orders with total counts `fills_count` and `open_orders_count`. Inspect the schema with `python3 -m apthq list passive_replay`. Use the Python function for the full ledger.

## Local references

The implementation cites the local *Quant* chapter 15, sections 6–8 on order books and market making. Other sources include the archived captions of Udemy Business course 4292024, *Cryptocurrency Algorithmic Trading with Python and Binance*, lessons 029 and 084 on limit orders and cancellation, and the local `kaist/quant/docs/08_execution_and_operations.md` sections on order lifecycle and partial fills. The queue assumptions and markout definitions above are explicit choices for this simulator.

### Integer hedging

For an ETF/futures pair, `hedge_order(34, 100, 100, future_multiplier=10, filled=-2)` from `apthq.making` targets −3.4 contracts continuously, rounds to −3 and requests one sale. Current residual exposure is 1,400 in cash units and would be 400 after a full fill. The calculation uses spot units × spot multiplier × spot × beta plus actual futures contracts × future × future multiplier. Use the same currency. Nearest integer ties go to even. The absolute contract limit and a cash-exposure no-trade band constrain the adjustment. Recompute from confirmed fills. This simple hedge ignores basis changes, interest and margin. MCP uses the same name.

## Choose the markout clock

`passive_replay(..., clock="event")` retains the all-event index. With `clock="market"`, the h-th subsequent trade, external reduction or mark counts, even at another level. Own placements and cancellations never advance this clock. With `clock="timestamp"`, supply finite nondecreasing numeric `timestamp` values on **every** event. Use a consistent time unit and positive integer horizons. Take the first **market update** at or after fill time + h, resolving ties by input order. A sparse feed can overshoot the requested time. See each fill's `markout_event` for the actual row.

In the example above, the cancellation is the second event after the fill. On the market clock only one update remains, so the two-unit fill has no second mark. If timestamps are [0, 1, 2, 4, 5], horizon 2 uses the mark at time 4. Horizon 3 has no qualifying market update. `censored_units` counts missing units at each horizon. Inspect this alongside `markout_units` to spot selection at session ends. Missing observations are excluded from the average. The [signed midpoint markout](https://quantmemo.com/concepts/markout-analysis) is retrospective and has no effect on queue priority or balances.

## Fit a quote arrival rate and check quantity

```python
from apthq.making import post_only_quote, quote_calibration

fit = quote_calibration(
    [
        {"distance": 0, "exposure": 10, "fills": 4},
        {"distance": 1, "exposure": 10, "fills": 2},
        {"distance": 2, "exposure": 10, "fills": 0},
    ]
)
assert fit["status"] == "ok" and round(fit["intensity"], 4) == 1.2382
q = post_only_quote(
    99, 101, 99, 101, tick=1, position=2, inventory_limit=5, quantity=3, pending_buy=2
)
assert (q["bid_units"], q["ask_units"]) == (1, 3)
```

The [Avellaneda–Stoikov model](https://math.nyu.edu/~avellane/HighFrequencyTrading.pdf) motivates λ(d) = A exp(−kd). In `maker_quote`, **intensity means the distance decay k**, in inverse price units. A is the zero-distance arrival rate per time unit. Use absolute price volatility per square root of that time unit for `sigma`, e.g. 0.4 currency units per √minute with `horizon` in minutes. Convert return volatility to a local price scale before use.

Use only earlier observations. Measure live exposure from acceptance until a fill, cancellation acknowledgement, expiry or observation cutoff. Split intervals when distance to mid changes. For a first-fill model, stop at the first execution. For recurrent fills, continue with the remaining quantity and count executions consistently. Keep zero-fill exposure, including right-censored intervals. Separate sides, size and queue conditions when appropriate. Each row supplies a nonnegative distance, positive duration and nonnegative integer event count. Python accepts up to 10,000 rows and CLI/MCP up to 4,096. Exposures must be between 10⁻¹² and 10¹², with distances and counts at most 10¹². Rescale if distances differ from the minimum by a positive amount below 10⁻¹².

The Poisson mean is exposure × λ(d), equivalent to a [log exposure offset](https://www.statsmodels.org/stable/generated/statsmodels.discrete.discrete_model.Poisson.html). For each candidate k, A is total fills divided by Σ exposure × exp(−kd). Bisection matches the model and observed fill-weighted distances. Use a positive k only after checking stability on subsequent periods. `no_fills`, `single_distance` and `unbounded_decay` return no finite estimate of k. A flat or rising fitted rate gives `flat_boundary` and k = 0. If extrapolation to distance zero overflows, only `log_amplitude` is available. The fit assumes comparable exposures with a stable conditional intensity.

`post_only_quote(bid, ask, best_bid, best_ask, tick, position, inventory_limit, quantity, pending_buy=0, pending_sell=0)` checks a single snapshot. In Python, supply an absent side as `None`. Prices must be positive tick multiples. Locked or crossed books or own quotes raise an error. Bids reaching the best ask and asks reaching the best bid are suppressed. In the example, 5 − 2 − 2 leaves one additional buy. Include all outstanding orders, even pending cancellations. Recheck the book at arrival, including self-cross risk. [Post-only execution rules](https://help.coinbase.com/en/coinbase/trading-and-funding/advanced-trade/order-types) depend on the venue. A price inside the spread can pass this check while the stricter midpoint convention in `passive_replay` rejects it.

## Cancellation credit and split messages

Use a decimal `cancel_fraction=0.29` or supply `cancel_ratio=[29,100]` with the default zero fraction. The ratio requires two integers 0 ≤ n ≤ d ≤ 2⁶³−1 with d positive. Python evaluates the decimal spelling as an exact fraction. At 29 units ahead, a 100-unit reduction removes 29 and the next one-unit trade fills one. For reproducible [C++ comparisons](contracts.en.md), pass the same integer ratio in both languages.

- `cancel_policy="event"` floors each reduction independently. At one unit ahead with n/d = 1/2, cancelling two units in one message removes one. Two single-unit messages remove none.
- `cancel_policy="carry"` divides (units × n + previous remainder) by d, removes the quotient up to current depth and keeps the remainder for that resting order. In the example either message split removes one. Remainders expire when the queue ahead is exhausted or the order is removed. `open_orders` shows `cancel_remainder` in units of the reduced denominator in `cancel_ratio`.

## Predict a fixed-horizon midpoint

```python
from apthq.making import book_forecast

quotes = [
    dict(
        bid=m - 1,
        ask=m + 1,
        bid_size=(3 if i % 2 == 0 else 1),
        ask_size=(1 if i % 2 == 0 else 3),
    )
    for i, m in enumerate([100, 101, 100, 101, 102, 103, 102, 103])
]
report = book_forecast(quotes, train=4, bins=2, shrinkage=0, lag=1, fee_bps=1)
models = report["models"]
assert [models[k]["mae"] for k in ("mid", "weighted", "conditional")] == [1, 0.5, 0]
assert models["conditional"]["direction_accuracy"] == 1
assert abs(models["conditional"]["net"] + 6.041) < 1e-10
```

`book_forecast(quotes, train, tick=1, horizon=1, bins=5, shrinkage=10, prior="global", lag=1, fee_bps=0)` uses at most 10,000 ordered best quotes in Python. Supply positive tick-aligned bid and ask, positive integer sizes x and y and up to 100 bins. The state is spread in ticks and floor(bins × x/(x+y)). Each row in `states` shows count, mean change and shrunk forecast. Only decisions with i + horizon < train enter fitting. For count n and shrinkage λ, weight the state mean by n/(n+λ) and the global mean by λ/(n+λ). Use `prior="zero"` to shrink to zero. An unseen state uses the prior, even when λ is zero.

Freeze this table. Score current mid, size-weighted mid and mid plus estimated change on **identical decision rows** from train through N − 1 − lag − horizon. The target is the mid at i + horizon, including unchanged prices. Compare with [Gould and Bonart's next price movement](https://arxiv.org/abs/1512.03492) and [Stoikov's limiting expected mid](https://doi.org/10.2139/ssrn.2970694), which use different targets.

MAE includes all decisions. Directional accuracy divides correct signs by nonzero forecasts of change. A flat realized price counts as a miss for a nonzero prediction. Independently trade one unit in each forecast direction at i + lag and reverse at i + lag + horizon. Buys pay the ask and sales receive the bid. Each side pays `fee_bps`. Overlapping trades are separate diagnostics with no portfolio or capital limits. In the example, the conditional signal predicts both directions correctly, yet two delayed round trips lose 6 plus 0.041 in fees. This small fixture checks timing and spread costs.

## Micro-price adjustment table

```python
import random

from apthq.making import micro_price

rng = random.Random(4)
bid, quotes = 1000, []
for _ in range(4000):
    x, y = rng.randrange(1, 40), rng.randrange(1, 40)
    quotes.append({"bid": bid, "ask": bid + 1, "bid_size": x, "ask_size": y})
    if rng.random() < 0.3:
        bid += 1 if rng.random() < x / (x + y) else -1
table = micro_price(quotes)
low, high = table["states"][0], table["states"][-1]
assert low["adjustment"] < 0 < high["adjustment"]
assert abs(low["adjustment"] + high["adjustment"]) < 1e-9
```

`micro_price(quotes, tick=1, bins=5, max_spread=3, terms=6)` takes 2–10,000 best quotes in the `book_forecast` format (2,048 in the tool). A state is the spread in ticks and the bin of the bid share x/(x+y). Transitions touching a spread above `max_spread` ticks are dropped. Count transitions with an unchanged mid as Q, transitions with a changed mid as R₂ and the expected change as R₁K. Solve G₁ = (I − Q)⁻¹R₁K and B = (I − Q)⁻¹R₂, then `adjustment` = G₁ + BG₁ + … up to `terms` terms. `first_adjustment` is G₁. `last_term` is the largest absolute value of the final term, so a value near zero means convergence. Every transition is also counted with the bin index reflected and the sign flipped, so bins i and bins − 1 − i differ only in sign. Add `adjustment` to the mid.

The table is fitted on the whole sample, so scoring it on the same rows is optimistic. Fit on an earlier part and apply it later, or read it next to the out-of-sample comparison in `book_forecast`. [Stoikov (2018)](https://ideas.repec.org/a/taf/quantf/v18y2018i12p1959-1966.html) reports that this estimator predicts short-term prices better than the mid and the weighted mid. Only the abstract was read and the paper's tables were not reproduced. Values in rarely visited states are noisy, so check `count`. A visited state that never leads to a mid change raises an error.

An unchanged mid leaves the next move unknown. If the destination state has no outgoing transition after spread filtering and mirroring, `micro_price` raises `ValueError`. A final transition that changes the mid still contributes its observed move to `first_adjustment`. If its destination has no outgoing transition, the recursion stops there.

## Estimate first-event probabilities

```python
from apthq.making import competing_events

episodes = [
    {"step": 1, "event": "fill", "markout": 2},
    {"step": 1, "event": "censored"},
    {"step": 2, "event": "cancel_ack"},
    {"step": 2, "event": "move"},
]
r = competing_events(episodes, horizon=2, cost_per_fill=0.5, cost_per_order=0.1)
assert [row["at_risk"] for row in r["curve"]] == [4, 2]
assert r["incidence"] == {"fill": 0.25, "cancel_ack": 0.375, "move": 0.375}
assert abs(r["expected_value"] - 0.275) < 1e-10
```

`competing_events(observations, horizon, cost_per_fill=0, cost_per_order=0)` takes one record per resting episode, at most 10,000 in Python. Record the **first** fill, cancellation acknowledgement or defined price move, or the last fully observed step if right-censored. Steps start at one. Cap the horizon at 512. Resolve ties within an episode by the exchange sequence. A cancellation request leaves the order exposed until acknowledgement. A partial fill ends this first-fill experiment. A price move ends the experiment only if that is the chosen policy. A still-live remainder or continued quoting needs a new state model.

At step t, let Y be orders still observed at the start and dⱼ the count for cause j. Add S(t−1)dⱼ/Y to each cause's cumulative incidence. Multiply survival S by 1 − Σdⱼ/Y. Remove censors after events at that step. The [competing-risk estimator](https://pmc.ncbi.nlm.nih.gov/articles/PMC6287714/) requires adequate follow-up and independent censoring conditional on the chosen group. Future events remain at risk through the horizon. If observation support vanishes while survival is positive, later estimates are unavailable.

Use signed per-unit markouts at the same clock and horizon for all fills. For one unit, estimated value = fill incidence × (mean observed fill markout − cost per fill) − cost per order. In the example, 0.25 × (2 − 0.5) − 0.1 = 0.275. Missing fill markouts suppress the value. This arithmetic mean assumes observed marks represent the relevant fill population. Compare groups with similar follow-up and quoting policies. A change in cancellation rules can change every probability. [Regression cases](../tests/test_execution_edges.py) cover censoring, split messages and delayed losses.
