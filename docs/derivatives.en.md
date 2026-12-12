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

Reviewed archived Udemy captions and local study notes during preparation. *Financial Derivatives: A Quantitative Finance View* (1913642, lessons 110 and 126) covers parity and delta rebalancing. *Quantitative Finance & Algorithmic Trading in Python* (1350350, 92–94 and 109–113) motivates Monte Carlo option pricing and Vasicek discounting. *Fixed Income Analytics: Pricing and Risk Management* (3613634, 58, 62, 71) covers yield sensitivity. The paired sampling estimator and exact rate integral are independent adaptations. The [Vasicek pricing identity](https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.Rates.VasicekBondPrice.html) provides a separate cross-check.
