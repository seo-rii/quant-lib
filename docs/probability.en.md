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
