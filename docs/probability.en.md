# Probability games
[한국어](probability.ko.md) · [Stopping](stopping.en.md) · [Pricing](derivatives.en.md) · [C++](cpp.en.md)

```python
from apthq.probability import bayes, beta_predictive, game_edge

assert abs(bayes([2, 1], [[0.1, 0.4]])[0] - 1 / 3) < 1e-10
print(beta_predictive(7, 1, draws=4)["pmf"])
r = game_edge([90, 110], [1, 1], [0.9, 0.1], 98, seed=42)
assert abs(r["edge_per_attempt"] + 3) < 1e-10
```

Use the same state order in each vector. `bayes(prior, observations)` normalizes nonnegative weights and multiplies by successive state likelihoods in log space. Supply conditional likelihoods if observations are dependent. Impossible evidence raises an error. MCP wraps the result in `posterior`.

`beta_predictive(successes, failures, draws, alpha, beta)` starts from Beta(1,1) by default. The posterior parameters add observed counts. Index k of the beta-binomial PMF gives the probability of k successes among future exchangeable trials sharing one unknown probability. The library accepts 0–10,000 draws and MCP up to 512.

`game_edge(values, prior, fill_probabilities, price, side="buy", fee=0, samples=5000, seed=42)` simulates a single unit. Fee is absolute per fill. The example has prior fair value 100, fill probability 0.5 and conditional fair value 92. Buying at 98 loses 6 per fill or 3 per attempt in expectation. Compare the exact result with `simulation` and its estimated standard error. Rare fills can yield zero sample variance even with significant risk. Both approaches depend on the supplied probabilities. The example draws on sections 3–5 and 7 of chapter 14 in the local Quant notes.

[Beta-binomial formula reference](https://docs.scipy.org/doc/scipy/tutorial/stats/discrete_betabinom.html)

## Validate forecasts with delayed outcomes

Use [`probability_validation`](../apthq/probability.py) with chronological, pre-outcome probabilities. Supply a fixed model trained using information available in the training window. This Python routine estimates a smoothed base rate from that window, calibrates forecasts in a separate window and measures performance only on the held-out test. It cannot detect leakage in externally generated predictions. See the [calibration guide](https://scikit-learn.org/stable/modules/calibration.html) and [regression tests](../tests/test_calibration.py).

```python
from apthq.probability import probability_validation

p = [0.1, 0.9, 0.2, 0.3, 0.5, 1.0, 0.8, 0.9]
y = [0, 1, 0, 0, 1, 1, 1, 0]
params = dict(
    train=2,
    calibrate=4,
    bins=2,
    available_at=[1, 2, 3, 4, 5, 6, 7, 12],
    regimes=["history"] * 6 + ["quiet", "busy"],
    threshold=0.6,
    cost_bps=100,
    min_count=10,
)
early = probability_validation(p, y, as_of=8, **params)
late = probability_validation(p, y, as_of=12, **params)
assert early["test"]["pending"] == 1 and late["test"]["pending"] == 0
assert early["calibration"] == late["calibration"]
assert late["test"]["calibrated"]["brier"] == 0.3125
assert late["test"]["sizing"]["guarded"]["trades"] == 0
print(late["regimes"]["busy"]["raw"]["bins"])
```

The two training labels give a smoothed rate of 0.5. Both high-bin calibration cases succeeded. Their estimated probability is 0.75 after smoothing. At boundary 8 only one test outcome is known. At boundary 12 both are known, one win and one loss. Raw Brier is 0.425 and calibrated Brier is 0.3125. Two observations provide little evidence for a general improvement.

### Timing and uncertainty

- `train` and `calibrate` count decisions. Windows are [0, train), [train, train + calibrate) and [train + calibrate, min(as_of, N)). Forecast t becomes eligible when its integer binary outcome is known at `available_at[t]`, default t + 1. `None` for the label or availability means unresolved. `as_of` defaults to N and can extend beyond N as labels arrive. Freeze each earlier window at its own right boundary, excluding labels that arrive later. Inspect `count` and `pending` in every split.
- Use equal-width bins with left endpoints included and 1 in the last bin. The training base r is (wins + 1)/(count + 2). The calibration `mapping` stores (bin wins + 2r)/(bin count + 2) and falls back to r for an empty bin. Freeze that map, bin count, threshold and sizing settings before testing. A new choice after inspecting test results requires a fresh holdout.
- Compare `test.raw` and `test.calibrated`. Each includes Brier, log loss in nats, expected calibration error, and the observed frequency and mean forecast in each occupied bin. Only log loss clips probabilities to [10⁻¹⁵, 1−10⁻¹⁵]. `regimes` groups test cases by supplied labels using the same frozen map. Define groups using information observable at the decision. No resolved outcomes yield null scores.
- `frequency_interval95` uses a [Wilson interval](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm). The `*_iid_se` fields use sample standard deviation divided by √count, unavailable below two observations. These are pointwise summaries under independent observations, conditional on the fitted map. Serial dependence, overlapping horizons, selective delays and changing event probabilities undermine those assumptions. Check pending fractions by regime and compare nonoverlapping decisions or contiguous time blocks.

### Compare size reductions at common costs

For a unit stake, a success pays `payoff` and a failure loses one unit. Both pay c = `cost_bps`/10,000 per unit staked. Capped Kelly uses f = clip(p/(1+c) − (1−p)/(payoff−c), 0, cap) and abstains below `threshold`. See [Baker and McHale on uncertainty in estimated probabilities](https://doi.org/10.1287/deca.2013.0271). The guarded rule here is an illustrative sensitivity check.

| `test.sizing` key | Frozen policy |
|---|---|
| `no_trade` | Zero stake and zero costs. |
| `raw_kelly`, `calibrated_kelly` | Apply f to the original and calibrated probabilities, respectively. |
| `fractional` | Multiply the capped calibrated stake by `fraction`. |
| `guarded` | Abstain below `min_count` resolved calibration cases in the bin. Otherwise use the smaller of the calibrated estimate and the calibration bin's Wilson lower bound, then scale by `fraction`. |

With 100 bps costs the example's calibrated strategy stakes 0.25 twice and loses 0.005 units after costs. Half sizing loses 0.0025 and the guarded strategy abstains. `net_pnl` adds outcomes at a common unit budget. `mean_log_growth` averages per-opportunity log growth including abstentions. These fixed-stake scores use resolved opportunities. The separate capital ledger below includes open commitments.

Defaults are 10 bins, payoff 1, cost 0, fraction 0.5, cap 0.25, minimum count 10 and threshold 0. Allow 3–50,000 rows, 1–50 bins and up to 16 named regimes. Training and calibration each need a resolved outcome. Require 0 ≤ c < payoff ≤ 10⁶, 0 < cap × (1+c) < 1 and fraction and threshold in [0,1].

Reading-map connections include B5 `머신러닝 시스템 설계` sections 6.2.2 and 8.2.3, and B7 `머신러닝 리스크 관리 with 파이썬` section 3.1.3.

### Reserve capital for overlapping decisions

`test.capital` simulates one independent ledger per policy through `as_of`. Each starts with one cash unit. The stake request is a fraction of the **original** unit, as in `test.sizing`. At decision t first settle all outcomes released at t, then submit the new request. Reserve stake × (1 + cost) for the maximum possible loss. A loss consumes the reserve. A win releases stake × (1 + payoff) to free cash. This accounts for fees once. A missing label or release date keeps the full commitment open. Equity equals free cash plus unreleased reserves at cost.

```python
from apthq.probability import probability_validation

settings = dict(train=2, calibrate=2, cap=0.25, available_at=[1, 2, 3, 4] + [10] * 6)
p, y = [0.99] * 10, [1] * 10
early = probability_validation(p, y, as_of=9, **settings)
late = probability_validation(p, y, as_of=10, **settings)
open_book = early["test"]["capital"]["raw_kelly"]
assert open_book["reserved"] == 1 and open_book["free_cash"] == 0
book = late["test"]["capital"]["raw_kelly"]
assert book["settled"] == 4 and book["rejected"] == 2
assert book["free_cash"] == 2 and book["reserved"] == 0
```

Six simultaneous requests of 0.25 would use 1.5 units. Only four can be funded. Under `reservation="scale"`, a request exceeding available cash shrinks to the affordable size. If no cash remains it is rejected. Under `"reject"`, any shortfall rejects the entire request. Inspect `scaled`, `rejected`, `peak_reserved` and `open`. The final cutoff can extend past the last forecast. Regimes share capital, so only the combined test has a ledger. The [tests](../tests/test_policies.py) also cover same-time release and positive costs.

These are fixed-budget scenarios with known binary payoffs. A drawdown-probability constraint would require a separate [risk-constrained Kelly model](https://web.stanford.edu/~boyd/papers/kelly.html). [Doubly robust off-policy evaluation](https://arxiv.org/abs/1503.02834) would also need logged action probabilities, sufficient action coverage and a reward model. The forecasts and binary labels alone do not identify those counterfactuals.
