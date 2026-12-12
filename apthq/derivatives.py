"""European option and fixed-income simulations for synthetic markets.
Original pre-event code after reading local Udemy course materials.
1913642 Financial Derivatives, lessons 110 and 126 (parity, discrete hedging).
1350350 Quantitative Finance, lessons 92–94 and 109–113 (Monte Carlo, Vasicek).
3613634 Fixed Income Analytics, lessons 58, 62 and 71 (DV01, duration, convexity).
Vasicek cross-check via the public web during preparation:
https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.Rates.VasicekBondPrice.html
"""

import math
import random

from .metrics import _numbers
from .pricing import black_scholes


def monte_carlo(
    spot, strike, years, rate, vol, kind="call", dividend=0.0, pairs=10000, seed=42
):
    """Exact terminal GBM sampling. Independent observations are antithetic pair means."""
    if type(pairs) is not int or not 2 <= pairs <= 250000 or type(seed) is not int:
        raise ValueError("need 2..250000 pairs and an integer seed")
    benchmark = black_scholes(spot, strike, years, rate, vol, kind, dividend)["price"]
    sign = 1 if kind == "call" else -1
    rng = random.Random(seed)
    center = (rate - dividend - 0.5 * vol**2) * years
    width = vol * math.sqrt(years)
    discount = math.exp(-rate * years)
    mean = m2 = 0.0
    positive = 0
    for i in range(1, pairs + 1):
        move = rng.gauss(0.0, width)
        up = max(0.0, sign * (spot * math.exp(center + move) - strike))
        down = max(0.0, sign * (spot * math.exp(center - move) - strike))
        positive += (up > 0) + (down > 0)
        value = 0.5 * (up + down) * discount
        delta = value - mean
        mean += delta / i
        m2 += delta * (value - mean)
    se = math.sqrt(m2 / (pairs - 1) / pairs)
    _numbers([mean, se])
    return {
        "price": mean,
        "standard_error": se,
        "ci95": [mean - 1.96 * se, mean + 1.96 * se] if se else None,
        "analytic": benchmark,
        "error": mean - benchmark,
        "paths": 2 * pairs,
        "positive_payoffs": positive,
        "seed": seed,
    }


def put_call_parity(call, put, spot, strike, years, rate, dividend=0.0):
    """Signed residual for matched European quotes with continuous carry."""
    if min(_numbers([call, put, years])) < 0 or min(_numbers([spot, strike])) <= 0:
        raise ValueError("positive spot and strike, nonnegative premiums and years required")
    _numbers([rate, dividend])
    spread = spot * math.exp(-dividend * years) - strike * math.exp(-rate * years)
    return {
        "theoretical_spread": spread,
        "residual": call - put - spread,
        "implied_call": put + spread,
        "implied_put": call - spread,
    }


def delta_hedge(prices, strike, years, rate, vol, kind="call", fee_bps=0.0, step=1):
    """Short one option, hold its delta in fractional shares and settle for cash."""
    path = _numbers(prices, 2)
    if min(path) <= 0 or _numbers([fee_bps])[0] < 0 or type(step) is not int or step < 1:
        raise ValueError("positive prices and integer step, nonnegative fee required")
    premium = black_scholes(path[0], strike, years, rate, vol, kind)["price"]
    n = len(path) - 1
    cash = premium
    shares = fees = turnover = interest = 0.0
    previous = 0
    trades = 0
    for i in range(0, n, step):
        spot = path[i]
        earned = cash * math.expm1(rate * years * (i - previous) / n)
        interest += earned
        target = black_scholes(spot, strike, years * (n - i) / n, rate, vol, kind)["delta"]
        order = (target - shares) * spot
        fee = abs(order) * fee_bps / 10000
        cash += earned - order - fee
        fees += fee
        turnover += abs(order)
        trades += int(order != 0)
        previous, shares = i, target
    earned = cash * math.expm1(rate * years * (n - previous) / n)
    closing = shares * path[-1]
    fee = abs(closing) * fee_bps / 10000
    payoff = max(0.0, (1 if kind == "call" else -1) * (path[-1] - strike))
    return {
        "premium": premium,
        "payoff": payoff,
        "fees": fees + fee,
        "interest": interest + earned,
        "turnover": turnover + abs(closing),
        "trades": trades + int(closing != 0),
        "pnl": cash + earned + closing - fee - payoff,
    }


def bond_metrics(face, coupon, years, ytm, frequency=2):
    """Level coupons with nominal annual coupon and yield rates, valued on a coupon date."""
    if min(_numbers([face, years])) <= 0 or _numbers([coupon])[0] < 0:
        raise ValueError("positive face and maturity, nonnegative coupon required")
    if type(frequency) is not int or frequency < 1 or _numbers([ytm])[0] <= -frequency:
        raise ValueError("positive integer frequency and yield above -frequency required")
    periods = years * frequency
    n = round(periods)
    if abs(n - periods) > 1e-9 or not 1 <= n <= 10000:
        raise ValueError("years * frequency must be an integer from 1 to 10000")
    log_growth = math.log1p(ytm / frequency)
    price = first = second = 0.0
    for i in range(1, n + 1):
        amount = face * coupon / frequency + (face if i == n else 0.0)
        pv = amount * math.exp(-i * log_growth)
        price += pv
        first += i * pv
        second += i * (i + 1) * pv
    if price <= 0:
        raise ValueError("bond price underflow")
    modified = first / price / (frequency + ytm)
    return {
        "price": price,
        "macaulay_duration": first / price / frequency,
        "modified_duration": modified,
        "dv01": price * modified * 1e-4,
        "convexity": second / price / (frequency + ytm) ** 2,
    }


def vasicek_discount(rate, years, kappa, theta, sigma):
    """Unit zero-coupon price from the exact Gaussian integrated short rate."""
    _numbers([rate, theta])
    if min(_numbers([kappa, years])) <= 0 or _numbers([sigma])[0] < 0:
        raise ValueError("positive kappa and years, nonnegative sigma required")
    x = kappa * years
    b = -math.expm1(-x) / kappa
    mean = rate * b + theta * (years - b)
    if x < 0.05:
        # Series of integral_0^1 ((1-exp(-x*u))/x)^2 du avoids cancellation near zero.
        scale = math.fsum(
            (-x) ** i * (2 ** (i + 2) - 2) / math.factorial(i + 3) for i in range(10)
        )
        variance = sigma**2 * years**3 * scale
    else:
        variance = (sigma / kappa) ** 2 * (years - 2 * b - math.expm1(-2 * x) / (2 * kappa))
    log_discount = -mean + variance / 2
    return {
        "discount": math.exp(log_discount),
        "zero_rate": -log_discount / years,
        "mean_integral": mean,
        "variance_integral": variance,
    }
