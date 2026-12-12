# Options and interest rates

[한국어](derivatives.ko.md) · [Source](../apthq/derivatives.py) · [Tests](../tests/test_derivatives.py) · [Basic pricing](calculators.en.md)

Use year fractions and decimal annual rates. Values are per unit in the same currency. The functions use local inputs and synthetic scenarios. They supply no calibrated market parameters.

```python
from apthq.derivatives import (
    bond_metrics,
    delta_hedge,
    monte_carlo,
    put_call_parity,
    vasicek_discount,
)

mc = monte_carlo(100, 100, 1, 0.05, 0.2, pairs=10000, seed=42)
print(mc["price"], mc["standard_error"], mc["analytic"])
assert put_call_parity(8, 8, 100, 100, 1, 0)["residual"] == 0
hedge = delta_hedge([100, 103, 98, 105], 100, 0.25, 0.03, 0.2, fee_bps=2)
print(hedge["pnl"], hedge["fees"])
b = bond_metrics(100, 0.04, 5, 0.05)
assert round(b["price"], 4) == 95.6240
print(vasicek_discount(0.03, 5, 0.3, 0.05, 0.01)["discount"])
```

## European options

- `monte_carlo(spot, strike, years, rate, vol, kind="call", dividend=0, pairs=10000, seed=42)` draws independent normal shocks Z. Each draw produces two terminal prices S exp((r−q−σ²/2)T ± σ√T Z) and two discounted payoffs. The mean payoff within each pair is one observation. The sample deviation of these means divided by √pairs estimates sampling error. Choose 2–250,000 pairs. The approximate 95% interval uses ±1.96 standard errors. Zero measured variance yields null instead. Check positive_payoffs, especially far from the strike. A narrow interval cannot detect incorrect modeling assumptions. The example produces about 10.4561 ± 0.0732 (one standard error) against an analytic price of 10.4506.
- `put_call_parity(call, put, spot, strike, years, rate, dividend=0)` expects matching expiry, strike and underlying. Residual = call − put − [S exp(−qT) − K exp(−rT)]. A positive residual puts the call above parity given the put. Check quote timestamps, spreads, exercise rights and units before interpreting differences.
- `delta_hedge(prices, strike, years, rate, vol, kind="call", fee_bps=0, step=1)` sells one European option at model price and buys its signed delta in fractional shares. Prices are equally spaced from inception through expiry. Every step intervals, accrue cash or debt at the same continuous rate, recalculate delta and execute at the observed price. Liquidate at expiry and settle the option payoff. Fees apply to absolute stock notional including entry and exit. Interest includes the cost of financing fees. Compare pnl, turnover and fees across step values on the same path. This idealized exercise assumes zero dividends, unrestricted financing, no borrow spread and instantaneous fills. It uses the final partial interval even if step does not divide the horizon.

## Fixed income

`bond_metrics(face, coupon, years, ytm, frequency=2)` values a level-coupon bond just after a coupon date. The annual coupon and yield use nominal periodic conventions. Let m be frequency and i the payment number. Discount each coupon face × coupon/m and final principal by (1+ytm/m)⁻ⁱ. Require 1–10,000 complete periods and ytm > −m. Macaulay duration is the PV-weighted payment time in years. Divide it by 1+ytm/m to obtain modified duration D. Convexity C is the PV-weighted mean of i(i+1)/(m+ytm)². A small yield move h gives ΔP/P ≈ −Dh + Ch²/2. DV01 = price × D × 0.0001 is the positive first-order size of a one-basis-point move. No stubs, accrued interest, default or embedded options are modeled.

`vasicek_discount(rate, years, kappa, theta, sigma)` uses risk-neutral short-rate dynamics dr = κ(θ−r)dt + σdW. With B(t) = (1−exp(−κt))/κ the integrated rate has mean θT+(rate−θ)B(T) and variance σ²∫₀ᵀB(t)²dt. The unit discount is exp(−mean+variance/2). The implementation evaluates this integral analytically with a series near κT=0. This avoids counting both endpoints as full periods in simulated discounting. Rates may go negative. The returned zero_rate uses continuous compounding.

### Concept sources

Sources include archived Udemy captions and local study notes. *Financial Derivatives: A Quantitative Finance View* (1913642, lessons 110 and 126) covers parity and delta rebalancing. *Quantitative Finance & Algorithmic Trading in Python* (1350350, 92–94 and 109–113) motivates Monte Carlo option pricing and Vasicek discounting. *Fixed Income Analytics: Pricing and Risk Management* (3613634, 58, 62, 71) covers yield sensitivity. The paired sampling estimator and exact rate integral are independent adaptations. The [Vasicek pricing identity](https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.Rates.VasicekBondPrice.html) provides a separate cross-check.

## Exercise rights and averaging

[Implementation](../apthq/options.py) · [Numerical checks](../tests/test_options.py)

Distinguish the physical probability measure **P**, which describes realized outcomes and forecasts, from the risk-neutral pricing measure **Q**. Under Q the stock price drift here is r − q, with r the continuous rate and q the continuous dividend yield. Discount payoffs at r. A historical drift estimate answers a forecasting question. A pricing probability alone cannot justify a forecast of realized returns.

```python
from apthq.options import crr_price, asian_option

params = (100, 100, 1, 0.05, 0.2)
errors = [crr_price(*params, steps=n)["european_error"] for n in (50, 100, 200, 400)]
assert abs(errors[-1]) < 0.006
put = crr_price(*params, kind="put", american=True)
assert put["early_exercise_premium"] > 0.5
assert crr_price(*params, american=True)["first_exercise_step"] is None
asian = asian_option(*params, fixings=12, pairs=4096, pilot=512, seed=42)
assert asian["standard_error"] < asian["raw_standard_error"]
```

### Compare European and American values

`crr_price(spot, strike, years, rate, vol, kind="call", dividend=0, steps=200, american=False)` implements a recombining [Cox–Ross–Rubinstein tree](https://bpb-us-w2.wpmucdn.com/u.osu.edu/dist/7/36891/files/2017/07/CRR79-1yy8av8.pdf). For Δt = T/steps, u = exp(σ√Δt), d = 1/u and p = [exp((r−q)Δt)−d]/(u−d). If p falls outside (0,1), refine the grid. The tree uses 1–1,024 steps, quadratic time and linear memory.

Discount the probability-weighted child prices by exp(−rΔt). For American exercise take the larger of that continuation value and immediate intrinsic value, including at time zero. The example's 200-step put is approximately 6.0864 against 5.5635 on the identical European grid. A non-dividend-paying call at a positive rate has no exercise premium here. `first_exercise_step` is the earliest grid layer with any strictly preferred exercise, excluding numerical ties. `early_exercise_nodes` counts such nodes, including nodes below previously exercised branches. Neither is an exercise probability. Compare `european_error` against Black–Scholes across several grid sizes. Odd and even grids can converge from different sides. Test American prices against finer trees as well.

### Arithmetic Asian option with a geometric control

`asian_option(spot, strike, years, rate, vol, kind="call", dividend=0, fixings=12, pairs=4096, pilot=512, seed=42)` uses n equally spaced observations from T/n through T. The [arithmetic Asian payoff](https://www.mathworks.com/help/fininst/pricing-asian-options.html) is the positive part of the signed difference between the arithmetic average and the fixed strike. Take the opposite shocks for each paired path. One fixing reduces the contract to a European vanilla option.

The geometric average G has log mean log(S) + (r−q−σ²/2)T(n+1)/(2n) and log variance σ²T(n+1)(2n+1)/(6n²). This gives the exact discounted geometric option value g. Following the [control variate method](https://ai.stanford.edu/~bangpeng/download/book/Monte_Carlo_Methods_in_Financial_Engineering__--_by_Paul_Glasserman.pdf#page=203), estimate β = Cov(X,Y)/Var(Y) on a **separate pilot stream**. X and Y are pair means of discounted arithmetic and geometric payoffs. Freeze β, then average X − β(Y−g) on fresh pairs. If the pilot variance vanishes, use β = 0. Changing `pilot` never changes the raw evaluation paths.

The example's controlled estimate is about 6.15354 with standard error 0.00262, compared with raw standard error 0.06379. Error uses the sample deviation of independent evaluation pair means divided by √pairs, conditional on the pilot. The optional `ci95` is a normal approximation. A zero sample variance or few `positive_pairs` can hide rare outcomes. Require 1–512 fixings, at least two pairs per stream and (pilot + pairs) × fixings ≤ 1,000,000.

A future early-exercise simulation could estimate continuation by least-squares Monte Carlo. Train regressions backward on one set of paths, freeze the exercise rule and evaluate discounted cash flows on separate paths. Using a path's future cash flow to fit its own exercise decision introduces [look-ahead bias](https://arxiv.org/abs/1810.02071). The current Asian contract exercises only at maturity.

For further study, the supplied reading list maps this material to B8, second edition, chapter 11 and sections 12.2.3, 12.3 and 19.3. Local Quant chapter 16 also discusses option bounds, volatility and hedging.

## Check one European strike chain

[`option_chain_checks(spot, years, rate, quotes, dividend=0, tolerance=1e-8, multiplier=1)`](../apthq/options.py) accepts 1–4,096 rows in Python. Use one observation time, currency, underlying, settlement, contract multiplier and maturity. Supply per-unit call prices, optional per-unit puts and strictly increasing positive strikes. Keep raw quotes separate. The function reports violations without sorting, deleting or repairing prices.

```python
from apthq.options import option_chain_checks

quotes = [
    {"strike": 90, "call": 18, "put": 8},
    {"strike": 95, "call": 13, "put": 8},
    {"strike": 105, "call": 7, "put": 12},
]
d = option_chain_checks(100, 1, 0, quotes)
assert d["valid"] and d["slopes"] == [-1, -0.6]
assert d["parity_residuals"] == [0, 0, 0]
bad = [dict(quotes[0], call=15), *quotes[1:]]
errors = option_chain_checks(100, 1, 0, bad, multiplier=100)
assert errors["parity_residuals"][0] == -300
assert "convexity" in [v["type"] for v in errors["violations"]]
```

Let B = exp(−rT) and F = S exp(−qT), the prepaid underlying price. At strike K, require max(0, F − KB) ≤ call ≤ F and max(0, KB − F) ≤ put ≤ KB. A matched put gives a signed cash parity residual of multiplier × (call − put − F + KB). Missing puts return `None` in that slot. Tolerance is per unit before multiplying by contract size.

For increasing strikes the adjacent call slopes ΔC/ΔK must lie in [−B, 0] and be nondecreasing. Compare the center call to the linearly interpolated outer prices to measure convexity error in price units. The valid example has gaps of 5 and 10. Its unscaled second difference is −1, yet its slopes increase. Decreasing the first call to 15 makes the adjacent slopes −0.4 and −0.6 and violates convexity. Each violation records its type, zero-based row index, strike and excess in price and cash units. For pairs the index is the right endpoint, for triples it is the middle row.

These local tests flag inconsistencies in a chosen price series. If the inputs are mids, separately check whether a consistent set of prices exists **inside the bid–ask intervals**. Assess executable legs using asks for purchases and bids for sales, plus depth, fees, financing and settlement. A midpoint violation alone cannot establish an executable arbitrage. See [Gerhold and Gülüm on bid–ask consistency](https://arxiv.org/abs/1608.05585) and [irregular-grid tests](../tests/test_chain.py).
