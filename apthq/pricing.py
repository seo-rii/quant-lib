"""European Black-Scholes-Merton analytics with continuous carry.
Web reading on dividend-adjusted formulas and log-optimal sizing:
https://formal-applied-math.github.io/formal-mathfin/m/MathFin.Models.BlackScholes.DividendsGreeks.html
https://www.web.stanford.edu/~boyd/papers/kelly.html
"""

import math
from fractions import Fraction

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


def iv_diagnostics(
    price,
    spot,
    strike,
    years,
    rate,
    kind="call",
    dividend=0.0,
    price_tol=1e-10,
    vol_tol=1e-10,
    max_iter=128,
):
    """Bracketed Newton solve with safeguarded bisection and explicit stopping diagnostics."""
    _numbers([price])
    if (
        min(_numbers([price_tol, vol_tol])) <= 0
        or type(max_iter) is not int
        or not 1 <= max_iter <= 256
    ):
        raise ValueError("need positive tolerances and 1..256 iterations")

    def quote(v):
        return black_scholes(spot, strike, years, rate, v, kind, dividend)

    low, high = 1e-8, 10.0
    if not quote(low)["price"] < price < quote(high)["price"]:
        raise ValueError("price outside identifiable open volatility bracket")
    vol = 0.2
    newton_steps = bisections = 0
    previous_error = math.inf
    for iteration in range(1, max_iter + 1):
        result = quote(vol)
        residual = result["price"] - price
        vega = result["vega"]
        _numbers([residual, vega])
        if residual == 0:
            reason = "exact_price"
            break
        if residual < 0:
            low = vol
        else:
            high = vol
        # Small absolute errors alone can hide large IV errors in a flat tail.
        if abs(residual) <= price_tol and vega > 0 and abs(residual) <= vega * vol_tol:
            reason = "price_tolerance"
            break
        if high - low <= vol_tol:
            reason = "bracket_tolerance"
            break
        if iteration == max_iter:
            reason = "max_iterations"
            break
        trial = vol - residual / vega if vega > 0 else None
        # Bisect on a stalled Newton step, zero vega or loss of the bracket.
        if trial is not None and low < trial < high and abs(residual) <= previous_error / 4:
            vol = trial
            newton_steps += 1
            previous_error = abs(residual)
        else:
            midpoint = low + (high - low) / 2
            if midpoint in (low, high):
                reason = "machine_precision"
                break
            vol = midpoint
            bisections += 1
            previous_error = math.inf
    # One ulp of the quote moves the estimate by this much volatility.
    resolution = math.ulp(price) / vega if vega > 0 else math.inf
    if resolution > 1e-6 and reason not in ("max_iterations", "machine_precision"):
        reason = "flat_price"
    return {
        "vol": vol,
        "model_price": result["price"],
        "residual": residual,
        "vega": vega,
        "bracket": [low, high],
        "bracket_width": high - low,
        "iterations": iteration,
        "newton_steps": newton_steps,
        "bisections": bisections,
        "stop_reason": reason,
        "vol_resolution": resolution if math.isfinite(resolution) else None,
        "converged": reason not in ("max_iterations", "machine_precision", "flat_price"),
        "price_within_tolerance": abs(residual) <= price_tol,
    }


def implied_vol(price, spot, strike, years, rate, kind="call", dividend=0.0):
    """Return the scalar hybrid IV estimate on the open bracket (1e-8, 10)."""
    result = iv_diagnostics(price, spot, strike, years, rate, kind, dividend)
    if not result["converged"]:
        raise ValueError("IV solver stalled, inspect iv_diagnostics")
    return result["vol"]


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
    capital, start, end, fraction, bps = (
        Fraction(str(x)) for x in (equity, entry, stop, risk_fraction, fee_bps)
    )
    loss = abs(start - end) + (start + end) * bps / 10000
    units = (capital * fraction // (lot * loss)) * lot
    return {"units": units, "stop_loss": float(units * loss), "notional": float(start * units)}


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
