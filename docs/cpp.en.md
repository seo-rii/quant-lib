# C++ streaming toolkit

[한국어](cpp.ko.md) · [Header](../cpp/apthq.hpp) · [Example](../cpp/example.cpp) · [Tests](../cpp/test.cpp)

Use one object per instrument and feed observations in chronological order. All functions are local and use only the C++17 standard library. Before connecting a data feed, check the price units, numeric precision, position limits and message format.

## Try it in the repository root

```sh
mkdir -p build
g++ -O2 -std=gnu++17 cpp/test.cpp -o build/test
./build/test
g++ -O2 -std=gnu++17 cpp/example.cpp -o build/example
printf '10 11 12 13 12 10\n' | ./build/example
python3 -m apthq bundle cpp/example.cpp -o build/main.cpp
g++ -O2 -std=gnu++17 build/main.cpp -o build/main
printf '10 11 12 13 12 10\n' | ./build/main
```

The two examples print `0 0 0 1 1 -1`, one target per line. The first three prices establish a channel. At 13 the target switches long, stays long at 12, and flips short at 10. This offline stream reads until EOF. For an interactive stream, flush each response if the sender waits for it before sending the next observation. To bundle a different driver, use the exact line `#include "apthq.hpp"`.

## Build an event loop

The following six prices generate a buy decision on the fourth close. The next book can fill only five units at or below 102. The final event fills the remaining five. For a historical replay, use the depth available at each event and model how your venue fills orders. Compile with `g++ -std=gnu++17 -Icpp` and your file name.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    Breakout strategy(3);
    Ledger account(10000);
    Performance perf(account.cash());
    Units pending = 0;
    for (Real close : {97, 98, 99, 100, 101, 102}) {
        // Synthetic asks at this bar's open. Decisions use the previous close.
        const std::vector<Level> asks{{101, 2}, {102, 3}, {103, 50}};
        if (pending > 0) account.apply(sweep(asks, pending, 102, 10));
        perf.push(account.equity(close));
        const Units goal = 10 * std::max(0, strategy.push(close));
        pending = target_order(account.position(), goal, 10, 10);
        // This short example only simulates buys. Add bids for reductions.
    }
    assert(account.position() == 10 && perf.count() == 6);
    assert(std::abs(account.equity(102) - 10002.984L) < 1e-9L);
}
```

Each fill costs `2 × 101 + 3 × 102 = 508`, plus 0.508 at 10 basis points. The final equity includes the open position at the last close. To measure liquidation value, execute against the available bids and include fees.

## Indicator and signal contracts

Use `apthq::` before each name. `Real` is `long double`. Give positive finite prices except where signed observations are explicitly supported. Invalid parameters throw `std::invalid_argument`. Reconstruct state on a new independent simulation.

| Object | Update and interpretation |
| --- | --- |
| `Window(n)` | `push(x)` stores up to n signed values. `ready()` means full. Query `size()`, `mean()`, `low()`, `high()`, `sd()` for population or `sd(true)` for sample standard deviation. Empty statistics throw. A single sample has zero deviation. `z(x)` returns (x − mean) / population deviation, or zero for a flat window. Query before pushing to exclude the current value. |
| `Ema(span)` | `push(x)` accepts signed values. First observation seeds the average, then α = 2 / (span + 1). |
| `SeededEma(span)` | The Python `ema` convention. The arithmetic mean of the first span values seeds the average, and `push` returns an empty optional before that. |
| `Vwap` | `push(price, volume)` returns an optional cumulative [VWAP](https://ibkrcampus.com/campus/glossary-terms/volume-weighted-average-price-vwap/). Zero volume leaves it unchanged. No value before the first trade. Use `volume()` to check total volume. Reset at session boundaries. |
| `Momentum(lag, threshold=0)` | `push(p)` compares p to the price lag observations earlier and returns the sign. It returns 0 when the absolute simple return is at most threshold, as Python `momentum` does. Earliest signal is on observation lag + 1. Inspired by [time-series momentum](https://www.aqr.com/insights/datasets/time-series-momentum-original-paper-data). |
| `Trend(fast, slow, band_bps=0)` | `push(p)` compares two EMAs after slow observations. Returns zero within a band of ±band_bps / 10000 around the slow EMA. Require fast < slow. |
| `Breakout(n)` | `push(p)` compares against the preceding n closes, applying the [Donchian channel](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/price-channels) timing convention to closes. A strict new high sets +1, a strict new low sets −1. All other prices retain the prior target. |
| `Reversion(n, entry=2, exit=0.5, include_current=false)` | `push(x)` accepts a signed spread or price. With `include_current=true` the z-score uses the n observations including the current one, as Python `reversion` does. The default is as follows. Uses the preceding n observations (n ≥ 2), inspired by [standard deviation bands](https://chartschool.stockcharts.com/table-of-contents/technical-indicators-and-overlays/technical-overlays/bollinger-bands). Short when z ≥ entry, long when z ≤ −entry. Close short at z ≤ exit or long at z ≥ −exit. Opposite entries take priority. Require 0 ≤ exit < entry. |
| `VolTarget(n, target, cap=1)` | `push(p, signal)` uses the latest n simple returns (n ≥ 2) including the current return. Multiply a signal in [−1, 1] by min(cap, target / sample deviation). Supply target as decimal volatility **per bar**. Returns zero with too little data or zero dispersion. [Moreira and Muir](https://www.nber.org/papers/w22208) motivate risk timing. This implementation uses inverse standard deviation. |

Directional targets are −1, 0 or +1, with zero during warm-up. To blend several, push every observation to each strategy, average their outputs, then scale once with `VolTarget`. For example, `risk.push(p, (trend.push(p) + breakout.push(p)) / 2.0L)`. Ensure each object is advanced exactly once per time step. The C++ defaults and signal definitions stand on their own. Verify warm-up, scaling and exit behavior when translating a Python experiment.

`Window` uses two stacks with aggregated moments and extrema. Updates cost amortized O(1), with an occasional O(n) stack transfer. Queries cost O(1). Rolling strategies and momentum use O(n) storage. EMA, trend, VWAP, ledger and performance use O(1) storage. For many instruments, check window sizes against the memory limit.

## Market depth and risk

- `Units` is a signed 64-bit integer. A `Level{ticks, size}` has strictly positive fields. Convert prices to tick integers first. Use consistent tick × unit balances and handle contract multipliers yourself. `Real` uses floating-point arithmetic. Apply any exact integer rounding rules separately.
- `Quote q({99,30},{101,10})` requires bid below ask. `bid()` and `ask()` expose the two levels. Here `spread() = 2`, `mid() = 100`, and [queue imbalance](https://arxiv.org/abs/1512.03492) `imbalance() = (30−10)/(30+10) = 0.5`. `weighted_mid() = mid + spread × imbalance / 2 = 100.5` is a top-of-book estimate.
- `order_flow(prev, now)` gives a single [order flow imbalance](https://arxiv.org/abs/1011.6402) contribution. At unchanged prices it is the change in bid depth minus the change in ask depth. A better bid adds new size and a worse bid subtracts old size. The ask has the opposite sign. Sum over consecutive events. Sparse snapshots may miss events.
- `target_order(current, desired, position_cap, order_cap, lot=1)` clamps the desired position to ±position_cap, then bounds the order size by order_cap and rounds toward zero by lot. Returns a signed quantity. Current position must be within the cap. Account for outstanding orders, cash and short restrictions separately.
- `fair_value(bids, asks, min_units=1)` takes two best-first sides and returns `mid`, `weighted_mid`, the largest level per side as `wall_bid`, `wall_ask` and `wall_mid`, and the optional `filtered_mid` over the best levels holding at least min_units. `quote_plan(bids, asks, fair, position, limit, rule)` is the Python `quote_plan` at tick 1. It takes `QuoteRule{take_edge=0, make_edge=1, skew=0, clear, quote_size}` and returns `QuotePlan{reference, orders, bid, ask, buy_quantity, sell_quantity}`. Each order is `PlanOrder{buy, kind, ticks, quantity}` with `kind` one of `OrderKind::take`, `clear`, `make`. Order and rules follow the [Python description](calculators.en.md). Fair value and edges are `long double`, so use exactly representable values such as integers, 0.5 or 0.125. Python computes in decimal, so a value like 0.1 can differ at a boundary.
  - Available capacity can exceed `INT64_MAX`. With an empty book, `fair=100`, `position=1`, `limit=INT64_MAX` and `quote_size=1`, the plan quotes one unit at 99 and one at 101. `quote_plan` throws `std::invalid_argument` if a final price or either side's total quantity exceeds `INT64_MAX`, or if the reference or raw quote is nonfinite.
- `sweep(levels, quantity, limit=std::nullopt, fee_bps=0)` simulates one immediate-or-cancel order. Use increasing asks for buys (+), decreasing bids for sells (−), unique prices, and an inclusive limit. Scans all levels for validation in O(depth) for nonzero orders. The most negative 64-bit quantity is rejected. The book stays unchanged. Do not reuse depleted depth. Queue priority, cancellations, impact, latency and fee rounding depend on the venue and must be modeled separately.
- `Fill` records signed `quantity`, absolute `notional` and `fee`. `vwap()` returns zero for an empty fill. `cash_change()` includes fees. `Ledger(cash, position=0)` exposes `apply(fill)`, `position()`, `cash()` and `equity(mark)` for a single instrument with unrestricted funding.
- `Performance(initial)` takes positive initial equity. At each regular interval, `push(equity)` requires positive equity and returns the simple return. Track `count()`, `total_return()`, positive fractional `drawdown()` and `max_drawdown()`, and per-period sample `volatility()`. Handle insolvency in the caller. `sharpe(periods=1, rf_per_period=0)` returns an optional [Sharpe ratio](https://web.stanford.edu/~wfsharpe/art/sr/sr.htm), empty at zero volatility. The formula is (mean return − fixed benchmark per period) × √periods / sample deviation. Annualization assumes suitably uncorrelated returns and a known number of equal periods per year. With an unknown time scale leave periods at 1.

## Passive execution in price-time order

The FIFO approximation follows sections 3 and 6 of the locally accessed course notes `kaist/lect/docs/quant/15_order_book_and_market_making.md`. Each order takes constant memory and O(1) per event. Enter a passive bid with five units at 100 and eight units ahead. The following events consume the queue, fill two units and cancel the remaining three.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    Ledger account(1000);
    if (!can_post(account.position(), 0, 0, 5, 10)) return 1;
    PassiveOrder bid(100, 5, 8, 10);
    bid.book_cancel(100, 4, 0.5L);
    Fill f = bid.trade(100, -8);
    account.apply(f);
    assert(f.quantity == 2 && bid.remaining() == 3);
    bid.cancel();
    assert(markout(f, 99) == -1);
}
```

1. Before posting, call `can_post(position, bids, asks, quantity, cap)`. Supply outstanding bid and ask sizes as nonnegative totals, including orders awaiting cancel acknowledgement. The function checks the worst possible long and short positions independently. It rejects zero size. Check cash, self-crossing, venue limits and post-only eligibility separately.
2. Create `PassiveOrder(ticks, quantity, ahead, fee_bps=0)` at acknowledgement. Positive quantities buy, negative sell. Set ahead to the displayed size already at that price. Later arrivals queue behind you. Read `ticks()`, signed `remaining()` and estimated `ahead()`. Feed events in exchange sequence.
3. `book_cancel(ticks, quantity, rho=0)` attributes other same-side cancellations at this price to the queue ahead by fraction ρ ∈ [0, 1]. Positive means a bid was withdrawn, negative an ask. Compare independent runs with ρ = 0 and 1 to bound sensitivity. A cancellation alone never fills the order. Call `cancel(size)` for an acknowledged reduction of your own size and `cancel()` for full cancellation. Reprice by cancelling and joining anew.
4. `trade(ticks, aggressor)` accepts actual volume traded at this price, positive for aggressive buying and negative for selling. Only opposite-side executions consume the queue. By default each cancellation removes floor(ρ × absolute size) units ahead, capped by current depth. Negative passive fee_bps credits the rebate to Ledger. Apply the returned `Fill` exactly once. Do not replay the same volume against multiple independent orders at the same price. A touch, bar extreme or quote disappearance cannot identify a trade.
5. For a nonempty fill, `markout(fill, future_mid)` returns signed gross ticks per unit. At fill time this measures spread capture. At a later horizon it includes subsequent price movement. Record the later mid only when it becomes available. Keep this diagnostic separate from realized cash and fees.

## Probability games

These calculations follow the locally accessed course chapter `kaist/lect/docs/quant/14_probability_and_market_games.md`, sections 3, 6 and 7.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    CategoricalBayes state({3, 1});
    Real evidence = std::exp(state.update({0.2L, 0.8L}));
    assert(std::abs(evidence - 0.35L) < 1e-9L);
    assert(std::abs(state.expected({0.2L, 0.9L}) - 0.6L) < 1e-9L);
    BetaBernoulli coin;
    coin.update(3, 1);
    auto v = stopping_values({1,2,3,4,5,6}, {1,1,1,1,1,1}, 1);
    assert(std::abs(v[1] - 4.25L) < 1e-9L);
    MonteCarlo samples;
    samples.push(1);
    samples.push(3);
    assert(*samples.standard_error() == 1);
}
```

- `CategoricalBayes(prior_weights)` assumes a fixed hidden state. Supply nonnegative relative weights with positive total. `update(likelihoods)` takes one probability in [0,1] per state, conditioned on previous observations. It returns **log evidence** and updates the posterior in log space. Impossible evidence throws and preserves state. `probabilities()` returns the posterior. `expected(values)` averages conditional probabilities or rewards over it. Here the first state has posterior 3/7 and the next event has probability 0.6. Each update costs O(states).
- `BetaBernoulli(alpha=1, beta=1)` takes positive prior shape parameters and `update(wins, losses)` adds counts of conditionally independent trials with one common success probability. After 3 successes and 1 failure, `mean()` predicts 4/6 for the next trial. `variance()` measures uncertainty about the latent probability.
- `stopping_values(rewards, weights, redraws, cost=0)` assumes IID offers, a nonnegative cost paid per redraw, and mandatory acceptance of the final offer. With k redraws left, stop if k is zero or the offer is at least `v[k-1] - cost`. For a fair die, one free redraw raises the expected reward from 3.5 to 4.25. Runtime O(states × (redraws + 1)), memory O(states + redraws).
- Feed independent payoffs to `MonteCarlo::push`. It keeps `count()`, `mean()` and `standard_error()` in constant memory. The last gives sample deviation divided by √n from the second sample onward, otherwise an empty optional. An empty mean throws. Record your seed. The tests compare a seeded simulation with exact enumeration and dynamic programming.

## Streaming variance and mean reversion

Each update uses constant time and memory. Supply zero-mean decimal returns or residuals from predictions made before observing each return. An initial variance of 0.0001 corresponds to 1% volatility per observation. At the start of period t, `variance()` gives hₜ. Once the residual εₜ is known, `push(residual)` returns hₜ₊₁ and advances the state. Take the square root to obtain volatility. Choose a nonnegative initial variance and model parameters using only information available at the starting point.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    EwmaVariance ewma(0.9L, 0.0001L);
    Garch11 garch(0.00001L, 0.1L, 0.8L, 0.0001L);
    for (Real r : {-0.02L, 0.0L}) {
        ewma.push(r);
        garch.push(r);
    }
    assert(std::abs(ewma.variance() - 0.000117L) < 1e-12L);
    assert(std::abs(garch.variance() - 0.000114L) < 1e-12L);
    Ar1 spread;
    for (Real x : {10, 6, 4, 3}) spread.push(x);
    auto fit = spread.fit();
    assert(fit && std::abs(fit->predict(3) - 2.5L) < 1e-12L);
}
```

- `EwmaVariance(decay, initial_variance)` follows the [EWMA recurrence](https://arch.readthedocs.io/en/latest/univariate/generated/arch.univariate.EWMAVariance.html) hₜ₊₁ = λhₜ + (1 − λ)εₜ², with 0 ≤ λ < 1.
- `Garch11(omega, alpha, beta, initial_variance)` uses hₜ₊₁ = ω + αεₜ² + βhₜ. Require ω > 0, α and β ≥ 0 and α + β < 1. `long_run_variance()` is ω / (1 − α − β). After an update, `forecast(k)` gives the expected variance of period t + k for k ≥ 1, converging toward the long-run value. It excludes other periods and leaves the state unchanged.
- `Ar1::push(x)` fits xₜ = intercept + φxₜ₋₁ + εₜ to all pairs observed so far. `pairs()` counts pairs. Both `push` and `fit()` return an empty optional until at least two pairs have distinct lagged values. `Ar1Fit::half_life()` returns log(0.5) / log(φ) in observation intervals only for 0 < φ < 1. A negative coefficient implies alternating signs. The example's fitted half-life is one interval. A short sample can give unstable estimates. See the locally accessed course notes `kaist/lect/docs/quant/02_statistics_and_timeseries.md` on AR(1) and GARCH.

## Factor ranks and information coefficients

Use one row per decision time with the same asset order in both vectors. Freeze the scores when making the decision. Score them only after the entire forward return interval has elapsed. The example follows the IC concept in the locally accessed course chapter `kaist/lect/docs/quant/04_factor_research.md`.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    const std::vector<Real> scores{1, 1, 3};
    auto w = rank_weights(scores);
    assert(w[0] == -0.25L && w[1] == -0.25L && w[2] == 0.5L);

    const std::vector<Real> realized{0.01L, 0.02L, 0.02L};
    auto ic = rank_ic(scores, realized);
    assert(ic && std::abs(*ic - 0.5L) < 1e-12L);
}
```

- `average_ranks(values)` stably sorts from smallest to largest, assigns ranks starting at 1 and returns them in the original order. Exact ties share their mean rank. The two rank vectors above are [1.5, 1.5, 3] and [1, 2.5, 2.5]. Round noisy values to the intended tick precision before ranking.
- `rank_weights(scores, gross=1)` centers the ranks and scales the sum of absolute weights to gross. It returns zero net exposure and equal weights for ties. A flat cross-section stays in cash. Check that short selling is allowed and account for costs separately.
- `pearson_ic(scores, forward_returns)` computes linear correlation. `rank_ic` computes Spearman correlation by applying Pearson to both rank vectors. This handles ties in scores and returns. Both return an empty optional for fewer than two assets or a constant vector. Track the number of undefined dates separately when averaging. Mismatched lengths and nonfinite observations throw. Apply a shared mask for missing data.
- Ranking uses O(n log n) time with auxiliary memory for the sort and O(n) space overall. Pearson uses O(n) time and O(1) additional space. Compute each date's IC separately. Overlapping forward intervals can make successive IC values dependent.

## One-way costs and cash-account order sizing

Use `CostModel{buy_fee_bps, sell_fee_bps, slippage_bps, impact_bps_at_adv}`. All four parameters are nonnegative basis points (1 bp = 0.0001). Keep the order's notional, cash and average daily traded value (ADV) in the same currency or tick × unit scale. Use only prior data when estimating ADV. A nonzero impact coefficient requires positive ADV.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    using namespace apthq;
    const CostModel model{10, 20, 5, 20};
    const Real adv = 40000;
    const auto buy = trade_cost(10000, model, adv);
    const auto sell = trade_cost(-10000, model, adv);
    assert(std::abs(buy.cash_change() + 10025) < 1e-9L);
    assert(std::abs(sell.cash_change() - 9965) < 1e-9L);
    assert(cash_order(100, 100, 10020, 0, model, adv, 10) == 90);
    assert(cash_order(-100, 100, 0, 37, model, adv, 10) == -30);
}
```

- `trade_cost(signed_notional, model, adv)` takes a positive buy or negative sell. For absolute notional N, the assumed impact rate is impact_bps_at_adv × √(N / ADV) in bp. Multiply each rate by N / 10000 to obtain `fee`, `slippage` and `impact`. The positive cost `total()` reduces cash on both sides, so `cash_change()` is −signed_notional − total. Here 25% of ADV gives 10 bp of impact, with costs of 25 for a buy and 35 for a sale.
- `cash_order(request, price, free_cash, free_stock, model, adv, lot=1)` returns a signed quantity. Pass balances after reserving other open orders and a positive assumed execution price. With no impact, omit ADV or use `std::nullopt`. A binary search returns the largest feasible lot multiple within the request, with no borrowing or shorting. It takes O(log(1 + |request| / lot)) time and O(1) memory. The example's buy budget misses the full 100 units by five, and the sale has only 37 units available. Apply other position limits separately and reserve the selected order yourself.
- This pre-trade scenario assumes a single execution. Avoid double counting if fees or price concessions already appear in the fills. Reconcile actual fills, fee rounding, minimum commissions and taxes using the venue's fee schedule and applicable tax rules. Floating-point sizing can require a buffer at currency boundaries.
- We consulted the local course chapter `kaist/lect/docs/quant/06_backtesting_and_diagnostics.md` for asymmetric fees and size-dependent impact. [Zarinelli et al.](https://arxiv.org/abs/1412.2152) found a limited range of fit for square-root impact. Stress different coefficients and participation rates before relying on this approximation.

See [Python/C++ policy differences](contracts.en.md) before sharing fixtures.

## Exact queue cancellation

`PassiveOrder::book_cancel_ratio(ticks, quantity, numerator, denominator, carry=false)` takes the signed **resting** cancellation size. Use 0 ≤ numerator ≤ denominator with a positive denominator. Values fit signed 64-bit integers. Size zero and the most negative signed value are invalid. Bitwise long division avoids forming the potentially overflowing product of size and numerator.

```cpp
#include "apthq.hpp"
#include <cassert>

int main() {
    apthq::PassiveOrder bid(100, 1, 29);
    bid.book_cancel_ratio(100, 100, 29, 100);
    assert(bid.trade(100, -1).quantity == 1);
    apthq::PassiveOrder ask(102, -1, 1);
    ask.book_cancel_ratio(102, -1, 1, 2, true);
    ask.book_cancel_ratio(102, -1, 1, 2, true);
    assert(ask.trade(102, 1).quantity == -1);
}
```

The default floors each event independently. In the second order, carrying the remainder lets two cancellations of one remove one unit ahead. With the default they would remove zero. Keep exactly the same numerator and denominator while a remainder is pending. Switching to a different ratio, per-event rounding or the floating `book_cancel` on the same level then raises an error. Carry ends on exhausting the queue ahead or closing the order. The original `book_cancel` uses platform-dependent `long double` arithmetic. Use the rational path for [portable fixtures](contracts.en.md).
