"""Finite-horizon policies over explicit, bounded, fully observed states.
Bellman recursion reference https://introml.mit.edu/notes/dev/mdp.html
"""

import math

from .metrics import _numbers


def _dp_action(item, following, discount):
    if not isinstance(item, (list, tuple)) or len(item) != 3:
        raise ValueError("an action is (name, reward, transitions)")
    name, reward, edges = item
    if not isinstance(name, str) or not 1 <= len(name) <= 64:
        raise ValueError("use a nonempty action name of at most 64 characters")
    _numbers([reward])
    if not isinstance(edges, (list, tuple)) or len(edges) > 256:
        raise ValueError("use up to 256 successors")
    mass, terms = [], []
    for edge in edges:
        if not isinstance(edge, (list, tuple)) or len(edge) != 2:
            raise ValueError("expected (next state, probability)")
        dest, p = edge
        if (
            type(dest) is not int
            or not 0 <= dest < len(following)
            or not 0 <= _numbers([p])[0] <= 1
        ):
            raise ValueError("invalid next state or probability")
        mass.append(p)
        terms.append(p * following[dest])
    if edges and abs(math.fsum(mass) - 1) > 1e-12:
        raise ValueError("nonterminal probabilities must sum to one")
    continuation = discount * math.fsum(terms)
    value = _numbers([reward + continuation])[0]
    return (
        name,
        value,
        8 * math.ulp(max(abs(reward), abs(continuation), abs(value))),
        max(1, len(edges)),
    )


def finite_horizon(
    horizon, terminal, actions, discount=1.0, no_order="hold", return_policy=True
):
    """Backward induction on a table or a callable actions(t, state).

    Supply only legal (name, expected reward, [(next state, probability), ...])
    choices. An empty successor list ends the episode with the specified reward.
    The result holds stage-zero values and optionally all preterminal decisions.
    """
    if (
        type(horizon) is not int
        or not 0 <= horizon <= 512
        or not isinstance(terminal, (list, tuple))
        or not 1 <= len(terminal) <= 256
        or horizon * len(terminal) > 100000
    ):
        raise ValueError("use 0..512 stages, 1..256 states and up to 100000 state-times")
    if (
        not 0 <= _numbers([discount])[0] <= 1
        or type(return_policy) is not bool
        or not isinstance(no_order, str)
    ):
        raise ValueError("check discount, no_order or return_policy")
    following = _numbers(terminal)
    n = len(following)
    dynamic = callable(actions)
    if not dynamic and (
        not isinstance(actions, (list, tuple))
        or len(actions) != horizon
        or any(not isinstance(row, (list, tuple)) or len(row) != n for row in actions)
    ):
        raise ValueError("need actions(t,state) or one row per stage and column per state")
    policy = [None] * horizon if return_policy else None
    work = 0
    for t in reversed(range(horizon)):
        current, decisions = [], []
        for state in range(n):
            choices = actions(t, state) if dynamic else actions[t][state]
            if not isinstance(choices, (list, tuple)) or not 1 <= len(choices) <= 32:
                raise ValueError("each state needs 1..32 legal actions")
            seen = set()
            best, chosen, tolerance = -math.inf, None, 0.0
            for item in choices:
                name, value, error, steps = _dp_action(item, following, discount)
                if name in seen:
                    raise ValueError("action names must be unique within a state and stage")
                seen.add(name)
                work += steps
                if work > 2000000:
                    raise ValueError("more than two million transition terms")
                # Treat only roundoff-sized differences as ties. Prefer no trade.
                tied = abs(value - best) <= max(tolerance, error)
                if (value > best and not tied) or (tied and name == no_order):
                    best, chosen, tolerance = value, name, error
            current.append(best)
            decisions.append(chosen)
        following = current
        if return_policy:
            policy[t] = decisions
    return {
        "values": following,
        "policy": policy,
        "horizon": horizon,
        "nstates": n,
        "terminal": list(terminal),
        "transition_terms": work,
    }


def inventory_policy(
    horizon,
    persistence,
    move=3.0,
    buy_cost=2.0,
    sell_cost=2.0,
    limit=1,
    initial_signal=1,
    initial_inventory=0,
    terminal=None,
    discount=1.0,
):
    """Immediate fills, bounded long inventory and a two-state persistent signal.

    Action changes inventory by at most one. The current signed move accrues on
    post-trade inventory. Default terminal value charges liquidation on all units.
    """
    if (
        type(limit) is not int
        or not 1 <= limit <= 127
        or type(initial_inventory) is not int
        or not 0 <= initial_inventory <= limit
        or type(initial_signal) is not int
        or initial_signal not in (-1, 1)
    ):
        raise ValueError("check inventory, signal or limit (1..127)")
    if (
        not 0 <= _numbers([persistence])[0] <= 1
        or min(_numbers([move, buy_cost, sell_cost])) < 0
    ):
        raise ValueError("check persistence, move and nonnegative order costs")
    width = limit + 1
    if terminal is None:
        terminal = [-sell_cost * q for q in range(width)]
    if not isinstance(terminal, (list, tuple)) or len(terminal) != width:
        raise ValueError("terminal must supply a value for every inventory level")
    states = [[sign, q] for sign in (1, -1) for q in range(width)]

    def choices(t, state):
        sign, q = states[state]
        options = []
        for name, delta, cost in (
            ("hold", 0, 0),
            ("buy", 1, buy_cost),
            ("sell", -1, sell_cost),
        ):
            target = q + delta
            if 0 <= target <= limit:
                keep = target + (width if sign < 0 else 0)
                flip = target + (width if sign > 0 else 0)
                options.append(
                    (
                        name,
                        target * sign * move - cost,
                        [(keep, persistence), (flip, 1 - persistence)],
                    )
                )
        return options

    result = finite_horizon(horizon, list(terminal) * 2, choices, discount)
    start = initial_inventory + (width if initial_signal < 0 else 0)
    return {
        **result,
        "states": states,
        "initial_state": start,
        "value": result["values"][start],
        "first_action": result["policy"][0][start] if horizon else None,
    }
