"""Parent-order attribution in cash units, with one-sided impact scenarios.
Concept sources consulted online: CFA Institute, Transaction Cost Measurement
and Management, and Farmer et al., https://arxiv.org/abs/1102.5457 .
The same-side cumulative charge is a modeling choice.
"""

import math
from fractions import Fraction

from .metrics import _numbers


def implementation_shortfall(quantity, decision, arrival, fills, terminal, multiplier=1.0):
    """Reconcile the paper and executed PnL. Fill quantities are unsigned and fees are cash."""
    if type(quantity) is not int or not 1 <= abs(quantity) <= 10**12:
        raise ValueError("nonzero signed integer quantity up to 10^12 required")
    if min(_numbers([decision, arrival, terminal, multiplier])) <= 0:
        raise ValueError("positive prices and multiplier required")
    if not isinstance(fills, (list, tuple)) or len(fills) > 4096:
        raise ValueError("supply up to 4096 fills")
    d, a, t, m = (Fraction(str(x)) for x in (decision, arrival, terminal, multiplier))
    sign = 1 if quantity > 0 else -1
    filled = 0
    value = fees = Fraction(0)
    for row in fills:
        if not isinstance(row, dict) or row.keys() - {"quantity", "price", "fee"}:
            raise ValueError("expected quantity, price and optional fee")
        q = row.get("quantity")
        p, f = _numbers([row.get("price"), row.get("fee", 0)])
        if type(q) is not int or q <= 0 or filled + q > abs(quantity) or p <= 0:
            raise ValueError(
                "need positive integer fills within parent size and positive prices"
            )
        filled += q
        value += q * Fraction(str(p))
        fees += Fraction(str(f))
    remaining = abs(quantity) - filled
    delay = sign * m * filled * (a - d)
    execution = sign * m * (value - filled * a)
    missed = sign * m * remaining * (t - d)
    paper = quantity * m * (t - d)
    actual = sign * m * (filled * t - value) - fees
    total = delay + execution + missed + fees
    notional = abs(quantity) * m * d
    return {
        "filled": sign * filled,
        "remaining": sign * remaining,
        "vwap": float(value / filled) if filled else None,
        "delay": float(delay),
        "execution": float(execution),
        "missed": float(missed),
        "fees": float(fees),
        "paper_pnl": float(paper),
        "actual_pnl": float(actual),
        "decision_notional": float(notional),
        "total": float(total),
        "bps": float(total * 10000 / notional),
    }


def cumulative_impact(slices, adv, impact_bps_at_adv):
    """Compare independent charges and C(new)-C(old) within one same-side bucket."""
    if not isinstance(slices, (tuple, list)) or not 1 <= len(slices) <= 4096:
        raise ValueError("supply 1..4096 signed slice notionals")
    xs = _numbers(slices)
    _numbers([adv, impact_bps_at_adv])
    if adv <= 0 or impact_bps_at_adv < 0 or min(xs) < 0 < max(xs):
        raise ValueError("need positive ADV, nonnegative impact and a single direction")
    scale = impact_bps_at_adv / 10000 / math.sqrt(adv)
    total = Fraction(0)
    independent, increments = [], []
    root = 0.0
    for x in xs:
        q = abs(x)
        total += Fraction(str(q))
        new_root = math.sqrt(total)
        # Factoring the difference of cubes avoids cancellation for a tiny
        # late child after a large prefix. r = sqrt(old / new).
        r = root / new_root if new_root else 0.0
        increments.append(q * scale * new_root * (1 + r + r * r) / (1 + r))
        independent.append(q * scale * math.sqrt(q))
        root = new_root
    costs = _numbers([math.fsum(independent), float(total) * scale * root])
    return {
        "notional": float(total),
        "independent_cost": costs[0],
        "cumulative_cost": costs[1],
        "increments": increments,
    }
