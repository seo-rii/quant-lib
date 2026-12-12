"""European Black-Scholes-Merton analytics with continuous carry.
Pre-event web reading on dividend-adjusted formulas and log-optimal sizing:
https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.BlackScholes.DividendsGreeks.html
https://www.web.stanford.edu/~boyd/papers/kelly.html
"""

import math

from .metrics import _numbers


def black_scholes(spot, strike, years, rate, vol, kind="call", dividend=0.0):
    """Vega and rho per unit change, theta per year of calendar time."""
    if min(_numbers([spot, strike, years, vol])) <= 0 or kind not in ("call", "put"):
        raise ValueError("use call/put and strictly positive spot, strike, years and vol")
    _numbers([rate, dividend])
    sign = 1 if kind == "call" else -1
    root = math.sqrt(years)
    discount, carry = math.exp(-rate * years), math.exp(-dividend * years)
    d1 = (math.log(spot / strike) + (rate - dividend + vol * vol / 2) * years) / (vol * root)
    d2 = d1 - vol * root
    phi = math.exp(-0.5 * d1 * d1) / math.sqrt(2 * math.pi)
    n1 = 0.5 * math.erfc(-sign * d1 / math.sqrt(2))
    n2 = 0.5 * math.erfc(-sign * d2 / math.sqrt(2))
    s, k = spot * carry, strike * discount
    return {
        "price": max(0.0, sign * (s * n1 - k * n2)),
        "delta": sign * carry * n1,
        "gamma": carry * phi / (spot * vol * root),
        "vega": s * phi * root,
        "theta": -s * phi * vol / (2 * root) + sign * (dividend * s * n1 - rate * k * n2),
        "rho": sign * k * years * n2,
    }


def implied_vol(price, spot, strike, years, rate, kind="call", dividend=0.0):
    """Bisection for vol in [1e-8, 10]. Reject ambiguous prices at the bounds."""
    _numbers([price])

    def premium(v):
        return black_scholes(spot, strike, years, rate, v, kind, dividend)["price"]

    low, high = 1e-8, 10.0
    if not premium(low) < price < premium(high):
        raise ValueError("price outside identifiable open volatility bracket")
    for _ in range(64):
        mid = (low + high) / 2
        if premium(mid) < price:
            low = mid
        else:
            high = mid
    return (low + high) / 2


def position_size(equity, entry, stop, risk_fraction, lot=1, fee_bps=0.0):
    """Integer magnitude by stop distance and two proportional commissions."""
    if (
        min(_numbers([equity, entry, stop])) <= 0
        or entry == stop
        or type(lot) is not int
        or lot <= 0
    ):
        raise ValueError("positive inputs, distinct entry/stop, positive integer lot required")
    if min(_numbers([risk_fraction, fee_bps])) < 0 or risk_fraction > 1:
        raise ValueError("risk fraction in [0,1], fees nonnegative")
    loss = abs(entry - stop) + (entry + stop) * fee_bps / 10000
    units = math.floor(equity * risk_fraction / (lot * loss)) * lot
    return {"units": units, "stop_loss": units * loss, "notional": entry * units}


def kelly(probability, payoff, fraction=0.5, cap=1.0):
    """Clipped fractional binary Kelly. Payoff is net win per unit lost."""
    if (
        not 0 <= min(_numbers([probability, fraction, cap]))
        or max(probability, fraction, cap) > 1
    ):
        raise ValueError("probability, fraction, cap must be in [0,1]")
    if _numbers([payoff])[0] <= 0:
        raise ValueError("payoff must be positive")
    raw = probability - (1 - probability) / payoff
    return {"full": raw, "weight": min(cap, max(0.0, fraction * raw))}
