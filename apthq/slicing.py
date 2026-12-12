"""Integer execution plans inspired by Almgren & Chriss (2000), sections 1–2.
Online source https://www.smallake.kr/wp-content/uploads/2016/03/optliq.pdf
The constrained discrete optimizer and residual convention are local choices.
"""

from array import array
from fractions import Fraction


def _slice_int(n, minimum=0, maximum=10**12):
    if type(n) is not int or not minimum <= n <= maximum:
        raise ValueError(f"expected integer in [{minimum}, {maximum}]")
    return n


def _slice_param(x):
    if type(x) not in (int, float) or not 0 <= x <= 1e30:
        raise ValueError("expected finite nonnegative parameter at most 1e30")
    return Fraction(str(x))


def _slice_optimal(size, lot, limits, target, impact, risk):
    # The min-plus convolution of discrete convex functions merges their
    # ascending marginal costs. Store only the number taken from the new
    # bucket at each prefix length. Compare exact integers in common units.
    a = impact.numerator * risk.denominator * lot
    b = risk.numerator * impact.denominator
    slopes = []
    choices = []
    for limit in limits:
        take = array("I", [0])
        updated = []
        old = new = 0
        for n in range(1, min(target, len(slopes) + limit) + 1):
            extra = a * (2 * new + 1)
            if new < limit and (old == len(slopes) or extra < slopes[old]):
                marginal = extra
                new += 1
            else:
                marginal = slopes[old]
                old += 1
            updated.append(marginal + b * ((2 * n - 1) * lot - 2 * size))
            take.append(new)
        choices.append(take)
        slopes = updated
    plan = []
    for row in reversed(choices):
        taken = row[target]
        plan.append(taken * lot)
        target -= taken
    return plan[::-1]


def execution_schedule(
    quantity, periods, impact=1.0, risk=0.0, lot=1, caps=None, volumes=None, participation=1.0
):
    """Maximize whole-lot completion, then minimize impact and inventory risk.

    With signed slices q and signed remaining quantities x after each slice,
    minimize impact * sum(q²) + risk * sum(x²) over equally spaced buckets.
    Limits use unsigned units. Supply only volumes known at planning time.
    """
    size = abs(_slice_int(quantity, -(10**12)))
    _slice_int(periods, 1, 128)
    _slice_int(lot, 1)
    impact, risk, part = map(_slice_param, (impact, risk, participation))
    if not impact or part > 1 or (volumes is None and part != 1):
        raise ValueError("positive impact required, participation in [0,1] needs volumes")
    for v in (caps, volumes):
        if v is not None and (not isinstance(v, (tuple, list)) or len(v) != periods):
            raise ValueError("one cap or volume per period required")
    limits = []
    for i in range(periods):
        cap = size if caps is None else min(size, _slice_int(caps[i]))
        if volumes is not None:
            cap = min(cap, _slice_int(volumes[i]) * part.numerator // part.denominator)
        limits.append(cap // lot)
    target = min(sum(limits), size // lot)
    if target == sum(limits):
        plan = [count * lot for count in limits]
    else:
        if target * periods > 1000000:
            raise ValueError("reduce periods or use larger lots, maximum 1M lots × periods")
        plan = _slice_optimal(size, lot, limits, target, impact, risk)
    if quantity < 0:
        plan = [-q for q in plan]
    remaining = []
    residual = quantity
    for q in plan:
        residual -= q
        remaining.append(residual)
    temporary = impact * sum(q * q for q in plan)
    penalty = risk * sum(x * x for x in remaining)
    return {
        "slices": plan,
        "effective_caps": [n * lot for n in limits],
        "remaining": remaining,
        "scheduled": quantity - residual,
        "residual": residual,
        "temporary_cost": float(temporary),
        "risk_penalty": float(penalty),
        "objective": float(temporary + penalty),
    }
