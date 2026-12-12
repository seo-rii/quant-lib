"""Numerical option pricing under a constant-coefficient risk-neutral GBM.
Independent implementations after reviewing online sources:
https://bpb-us-w2.wpmucdn.com/u.osu.edu/dist/7/36891/files/2017/07/CRR79-1yy8av8.pdf
https://ece.uwaterloo.ca/~dwharder/NumericalAnalysis/12Differentiation/richardson/complete.html
https://www.mathworks.com/help/fininst/pricing-asian-options.html
"""

import math
import random

from .metrics import _numbers
from .pricing import black_scholes


def greek_check(spot, strike, years, rate, vol, kind="call", dividend=0.0, step=0.01):
    """Central price differences at h and h/2 with fourth-order Richardson extrapolation."""
    ref = black_scholes(spot, strike, years, rate, vol, kind, dividend)
    if not 0 < _numbers([step])[0] < 0.5:
        raise ValueError("step must lie in (0, 0.5)")
    params = {
        "spot": spot,
        "strike": strike,
        "years": years,
        "rate": rate,
        "vol": vol,
        "kind": kind,
        "dividend": dividend,
    }

    def estimate(scale):
        out = {}
        for name, greek in (
            ("spot", "delta"),
            ("vol", "vega"),
            ("years", "theta"),
            ("rate", "rho"),
        ):
            x = params[name]
            h = scale if name == "rate" else scale * x
            if x + h == x or x - h == x or h * h == 0:
                raise ValueError("step too small to resolve price sensitivity")
            up = black_scholes(**dict(params, **{name: x + h}))["price"]
            down = black_scholes(**dict(params, **{name: x - h}))["price"]
            out[greek] = (up - down) / (2 * h) * (-1 if greek == "theta" else 1)
            if name == "spot":
                out["gamma"] = math.fsum([up, down, -2 * ref["price"]]) / (h * h)
        return out

    coarse, fine = estimate(step), estimate(step / 2)
    richardson = {k: (4 * fine[k] - coarse[k]) / 3 for k in coarse}
    errors = {k: abs(ref[k] - v) for k, v in richardson.items()}
    _numbers(errors.values())
    return {
        "analytic": ref,
        "coarse": coarse,
        "fine": fine,
        "richardson": richardson,
        "absolute_error": errors,
        "step": step,
    }


def crr_price(
    spot, strike, years, rate, vol, kind="call", dividend=0.0, steps=200, american=False
):
    """Recombining Cox–Ross–Rubinstein tree with the European price on the same grid."""
    if type(steps) is not int or not 1 <= steps <= 1024 or type(american) is not bool:
        raise ValueError("need 1..1024 steps and a Boolean exercise flag")
    analytic = black_scholes(spot, strike, years, rate, vol, kind, dividend)["price"]
    dt = years / steps
    jump = vol * math.sqrt(dt)
    growth = (rate - dividend) * dt
    if not -jump < growth < jump:
        raise ValueError("no interior risk-neutral probability, refine the time grid")
    if jump * steps > 700 or abs(rate) * years > 700:
        raise ValueError("tree exceeds floating-point range")
    # (exp(growth) - d)/(u - d), scaled by u to avoid large positive exponents.
    prob = math.exp(growth - jump) * math.expm1(-growth - jump) / math.expm1(-2 * jump)
    if not 0 < prob < 1:
        raise ValueError("risk-neutral probability lost precision")
    discount = math.exp(-rate * dt)
    sign = 1 if kind == "call" else -1

    def payoff(i, j):
        s = spot * math.exp((2 * j - i) * jump)
        return max(0.0, sign * (s - strike))

    european = [payoff(steps, j) for j in range(steps + 1)]
    values = european.copy()
    exercise_count, earliest = 0, None
    for i in range(steps - 1, -1, -1):
        for j in range(i + 1):
            european[j] = discount * ((1 - prob) * european[j] + prob * european[j + 1])
            if american:
                continuation = discount * ((1 - prob) * values[j] + prob * values[j + 1])
                exercise = payoff(i, j)
                if exercise > continuation and not math.isclose(
                    exercise, continuation, rel_tol=1e-12
                ):
                    exercise_count += 1
                    earliest = i
                values[j] = max(exercise, continuation)
    price = values[0] if american else european[0]
    _numbers([price, european[0], analytic])
    return {
        "price": price,
        "steps": steps,
        "american": american,
        "probability_up": prob,
        "european": european[0],
        "analytic_european": analytic,
        "european_error": european[0] - analytic,
        "early_exercise_premium": price - european[0],
        "early_exercise_nodes": exercise_count,
        "first_exercise_step": earliest,
    }


def _option_geometric(spot, strike, years, rate, vol, sign, dividend, n):
    # Equally spaced observations exclude time zero and include maturity.
    mu = math.log(spot) + (rate - dividend - vol * vol / 2) * years * (n + 1) / (2 * n)
    var = vol * vol * years * (n + 1) * (2 * n + 1) / (6 * n * n)
    if not var > 0:
        raise ValueError("unrepresentable geometric variance")
    d2 = (mu - math.log(strike)) / math.sqrt(var)
    d1 = d2 + math.sqrt(var)
    a = math.exp(mu + var / 2) * math.erfc(-sign * d1 / math.sqrt(2))
    b = strike * math.erfc(-sign * d2 / math.sqrt(2))
    return max(0.0, 0.5 * sign * math.exp(-rate * years) * (a - b))


def asian_option(
    spot,
    strike,
    years,
    rate,
    vol,
    kind="call",
    dividend=0.0,
    fixings=12,
    pairs=4096,
    pilot=512,
    seed=42,
):
    """Fixed-strike arithmetic Asian. Fit a geometric control on separate pair means."""
    if (
        any(type(x) is not int for x in (fixings, pairs, pilot, seed))
        or not 1 <= fixings <= 512
        or min(pairs, pilot) < 2
        or (pairs + pilot) * fixings > 1000000
    ):
        raise ValueError(
            "need 1..512 fixings, 2+ pairs per phase, integer seed, at most 1M pair-steps"
        )
    vanilla = black_scholes(spot, strike, years, rate, vol, kind, dividend)["price"]
    sign = 1 if kind == "call" else -1
    geometric = (
        vanilla
        if fixings == 1
        else _option_geometric(spot, strike, years, rate, vol, sign, dividend, fixings)
    )
    dt = years / fixings
    drift = (rate - dividend - 0.5 * vol**2) * dt
    width = vol * math.sqrt(dt)
    discount = math.exp(-rate * years)

    def sample(rng):
        # Opposite Brownian shocks share a draw. Each pair is one observation.
        walk = mean_walk = up = down = 0.0
        for i in range(1, fixings + 1):
            walk += rng.gauss(0, width)
            mean_walk += walk
            up += spot * math.exp(i * drift + walk)
            down += spot * math.exp(i * drift - walk)
        center = drift * (fixings + 1) / 2
        g_up = spot * math.exp(center + mean_walk / fixings)
        g_down = spot * math.exp(center - mean_walk / fixings)
        a = max(0.0, sign * (up / fixings - strike)) + max(
            0.0, sign * (down / fixings - strike)
        )
        g = max(0.0, sign * (g_up - strike)) + max(0.0, sign * (g_down - strike))
        return discount * 0.5 * a, discount * 0.5 * g

    fit_rng = random.Random(f"asian-pilot-{seed}")
    mean_a = mean_g = cov = var = 0.0
    for i in range(1, pilot + 1):
        a, g = sample(fit_rng)
        da, dg = a - mean_a, g - mean_g
        mean_a += da / i
        mean_g += dg / i
        cov += da * (g - mean_g)
        var += dg * (g - mean_g)
    beta = cov / var if var > 0 else 0.0
    rng = random.Random(seed)
    raw = price = raw_m2 = m2 = 0.0
    positive = 0
    for i in range(1, pairs + 1):
        a, g = sample(rng)
        positive += a > 0
        value = a - beta * (g - geometric)
        da, dv = a - raw, value - price
        raw += da / i
        price += dv / i
        raw_m2 += da * (a - raw)
        m2 += dv * (value - price)
    se = math.sqrt(m2 / (pairs - 1) / pairs)
    raw_se = math.sqrt(raw_m2 / (pairs - 1) / pairs)
    _numbers([price, raw, geometric, se, raw_se, beta])
    return {
        "price": price,
        "standard_error": se,
        "raw_price": raw,
        "raw_standard_error": raw_se,
        "geometric_price": geometric,
        "control_beta": beta,
        "pilot_pairs": pilot,
        "pairs": pairs,
        "fixings": fixings,
        "seed": seed,
        "positive_pairs": positive,
        "ci95": [price - 1.96 * se, price + 1.96 * se] if se else None,
    }
