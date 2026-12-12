# Finite-horizon decisions

[한국어](decision.ko.md) · [Implementation](../apthq/decision.py) · [Lab](../examples/decision_lab.py) · [Tests](../tests/test_decision.py)

## Why waiting can win

Start flat with a positive signal. Each decision can change inventory by one unit within [0, 1]. Orders fill immediately at a cost of two ticks per unit on each side. After trading, each unit earns the current signed move of +3 or −3 ticks. The sign persists with probability p and flips otherwise. Sell any remaining inventory at the horizon for another two ticks per unit.

```python
from apthq.decision import inventory_policy

for t, p in [(1, 0.9), (2, 0.2), (2, 1 / 3), (2, 0.9)]:
    out = inventory_policy(t, p)
    print(out["first_action"], round(out["value"], 6))
assert out["first_action"] == "buy"
assert abs(out["value"] - 1.7) < 1e-12
```

With one step, buying earns 3 − 2 − 2 = −1. Holding cash earns zero. With two steps, buying first earns 1 immediately. On the final step the best value from one unit is 1 if the signal stays positive and −2 if it flips. Entry therefore gives 1 + p − 2(1−p) = 3p − 1. Buy only above p = 1/3. The printed values are 0, 0, 0 and 1.7. The [tests](../tests/test_decision.py) enumerate all contingent policies for one through three stages.

`inventory_policy(horizon, persistence, move=3, buy_cost=2, sell_cost=2, limit=1, initial_signal=1, initial_inventory=0, terminal=None, discount=1)` accepts limits from 1 to 127. `states` lists [sign, inventory] in the order used for `values` and each `policy` row. Supply a terminal value for each inventory 0…limit to replace the default liquidation. A zero horizon returns that terminal value and no action. There is no latency, partial fill or uncertainty about the current move in this example.

## Build a different process

`finite_horizon(horizon, terminal, actions, discount=1, no_order="hold", return_policy=True)` accepts a callback `actions(t, state)` or a time × state table. Return a list of legal triples `(name, expected_reward, [(next_state, probability), ...])`. An empty successor list ends the process immediately for that reward. Otherwise probabilities sum to one and next-state indices start at zero. Invalid actions must be omitted. Set `terminal[s]` to the value upon reaching the horizon in state s.

Following the [finite-horizon Bellman recursion](https://introml.mit.edu/notes/dev/mdp.html), maximize immediate expected reward plus discounted conditional next value. A numerical tie within eight floating-point spacings of the reward, continuation or sum favors `no_order`. Other ties keep the first listed choice. Terminal values are supplied once. In [optimal stopping](stopping.en.md), exercising ends the process and waiting costs 0.1 in this example.

```python
from apthq.decision import finite_horizon
from apthq.stopping import optimal_stopping

pay = [[1, 2], [2, 1], [0, 4]]
kernel = [[0.3, 0.7], [0.6, 0.4]]


def choices(t, s):
    return [("stop", pay[t][s], []), ("continue", -0.1, list(enumerate(kernel[s])))]


out = finite_horizon(2, pay[-1], choices, discount=0.94, no_order="stop")
ref = optimal_stopping(pay, kernel, cost=0.1, discount=0.94)
assert out["values"] == ref["values"][0]
assert out["policy"] == ref["actions"][:-1]
```

For T stages, S states, at most A choices and K possible successors, work is O(TSAK) with O(S) rolling values. Saving the policy costs O(TS) extra. Set `return_policy=False` for stage-zero values only. Limits are 512 stages, 256 states, 100,000 state-times, 32 actions per cell, 256 successors per action and two million transition terms. An immediate exit counts as one term.

The model assumes the state contains all information needed for future rewards and transitions. To penalize drawdown include wealth and its running peak, plus the previous worst drawdown for a maximum-drawdown objective. Sharpe depends on the entire return distribution. Summing one-step Sharpe ratios changes the objective. Evaluate it on held-out paths or explicitly model the required running moments and terminal objective.
