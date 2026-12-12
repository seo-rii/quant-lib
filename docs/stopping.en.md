# Optimal stopping and probability calibration

[한국어](stopping.ko.md) · [Implementation](../apthq/stopping.py) · [Tests](../tests/test_stopping.py)

```python
from apthq.stopping import optimal_stopping, bayesian_stopping, calibration

plan = optimal_stopping([[0], [1], [16]], [[1]], cost=1, discount=0.5)
assert plan["values"] == [[2.5], [7], [16]]
game = bayesian_stopping(2)
assert game["thresholds"] == [0, 1]
assert abs(game["value"] - 1 / 12) < 1e-12
scores = calibration([0.25, 0.5, 0.75, 1], [0, 1, 0, 1], bins=2)
assert abs(scores["ece"] - 0.125) < 1e-12
```

## Stop now or pay to continue

`optimal_stopping(rewards, transition, cost=0.0, discount=1.0)` accepts a payoff matrix with 1–512 time rows and 1–32 states. Row i of the stationary square transition matrix is the probability distribution of next states given current state i. Rows must sum to one within 1e−12. Use a nonnegative cost in reward units and discount in [0,1].

At the last date take the stated payoff, even if negative. Working backwards, the continuation value is discount × expected next value − cost. Keep the greater of this and the current stopping reward. Ties stop. In the example, waiting one step at time 1 is worth 0.5 × 16 − 1 = 7. Waiting from time 0 is worth 2.5. The Python result gives time-by-state matrices `values`, `actions` and `continuation`, with `None` for unavailable terminal continuation. Time is O(TS²) and space O(TS). Supply a payoff schedule and transition model known at decision time. A realized future price path would leak information.

## Learn whether to keep drawing

`bayesian_stopping(horizon, alpha=1, beta=1, win=1, loss=0, cost=0.5, discount=1)` models up to 512 draws. The unknown success probability is fixed across draws and has a Beta prior with positive shapes. After k successes in t draws the next success probability is (α+k)/(α+β+t). Each draw earns the signed win or loss payoff minus cost, then discounts remaining opportunities. Set loss ≤ win. Stopping earns zero additional payoff. The algorithm visits the triangular posterior state space in O(H²) time and O(H) storage.

The result includes initial `predictive` probability, single-draw net expectation `myopic`, `continuation`, optimal `value` and `action`. At horizon zero, continuation is unavailable. `thresholds[t]` is the minimum successes needed after t draws to continue. `None` means stop at every state that round. With two opportunities and a uniform prior, the first draw breaks even alone. A success raises the next win probability to 2/3, while a failure allows stopping. The initial value is therefore (1/2) × (2/3 − 1/2) = 1/12. Accumulated gains cannot be lost by stopping in this model.

## Score probabilities after outcomes arrive

`calibration(probabilities, outcomes, bins=10, epsilon=1e-15)` accepts 1–50,000 aligned forecasts in [0,1] and integer 0/1 labels. Record each forecast before its outcome. Use data reserved for evaluation. Brier is mean squared probability error. Log loss is the mean negative natural log of the probability assigned to the observed label, clipped to [ε,1−ε] for this metric alone. Choose 0 < ε < 0.5.

Each nonempty equal-width bin gives its zero-based index, count, mean probability and observed event frequency. Bins include their left edge and only the last includes 1. ECE averages absolute forecast-frequency gaps weighted by sample counts. Compare `mean_probability` with `base_rate` and check sparse bins. ECE depends on the number of bins (1–100). Low calibration error alone does not show that forecasts distinguish outcomes.

## Local references

Original implementation informed by local pre-event reading of `kaist/lect/docs/quant/14_probability_and_market_games.md` sections 3, 4 and 6 on posterior prediction, scoring and stopping, and archived Udemy *Bayesian Statistics* course 3247064 notes on Beta-binomial updating. The numerical rules and draw game above specify this toolkit's assumptions.
