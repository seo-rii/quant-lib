# Test the entire strategy search against random signs

[한국어](nulls.ko.md) · [Code](../apthq/nulls.py) · [Tests](../tests/test_nulls.py) · [Chronological validation](research.en.md)

How unusual is the best score if the signs of price changes are unpredictable? In this test every simulated market gets a **new winner**. Evaluating the original winner alone would omit the search advantage.

```python
from apthq.nulls import null_search

p = [100, 102, 105, 104, 108, 109, 107, 112, 111, 114, 116, 115]
rules = [
    {"name": "momentum", "window": 1},
    {"name": "reversion", "window": 3, "entry": 1},
]
out = null_search(p, rules, samples=9, seed=42, lag=1, fee_bps=2)
print(out["candidate"], out["observed_max"], out["exceedances"], out["pvalue"])
```

With these synthetic prices, momentum scores about 0.02557. Two of nine random markets have a best score at least as high. The one-sided Monte Carlo p-value is (2+1)/(9+1) = 0.3. Nine draws illustrate arithmetic only.

## Procedure and assumptions

1. Freeze the complete candidate list, score, fees, latency, seed and simulation count before inspecting results. Supply only **training prices**, a positive, chronological sequence of at least two observations. Keep later prices separate.
2. Run `research.compare` once on the supplied path. The default objective is `utility` (net total return minus maximum drawdown). `total_return` also works. Pass execution options directly as keyword arguments to Python. Each replay receives identical settings.
3. Condition on the complete sequence of absolute simple returns mₜ = |Pₜ/Pₜ₋₁ − 1|. Start every path at the same price. At each interval draw an independent fair sign and multiply by 1 ± mₜ. Conditional arithmetic returns have mean zero. This keeps volatility clustering and zero moves while removing directional predictability under the assumed null. Compound growth and cost-adjusted scores need not have mean zero.
4. Refit the winner by rerunning **every supplied candidate on the same synthetic path**. Keep that maximum. Repeat with replacement. `null_maxima` stores the scores in draw order, `null_p95` is their nearest-rank 95th percentile. The p-value uses (exceedances+1)/(samples+1) with ties included. Differences within 1e−14 × max(1, |observed_max|) count as ties to reduce price reconstruction noise.
5. Compare the result with untouched data and alternative cost assumptions. Fair independent signs conditional on all magnitudes are a stronger assumption than zero drift. Asymmetric shocks, price limits, jumps, dependence between signs and later volatility or a changing universe can invalidate this benchmark. The test does not account for undisclosed experiments or changes in the search procedure. A low p-value is evidence against this particular null, with no guarantee of positive economic value.

## Keep the scoring start fixed

`from_start` includes cash during indicator warm-up. `common_ready` simulates the whole path to initialize features, then starts every candidate flat at the latest eligible fill. Compute readiness from parameters and lag before looking at the path. Waiting for the first nonzero target would select the start from the outcome. The returned `scored_from` and `scored_intervals` match the observed comparison and every random search. With no shared interval, status is `incomparable`, `samples` is zero, `null_maxima` is empty and `pvalue` is null. See [training sensitivity](audit.en.md) to compare nested sample counts.

## Limits

`null_search(prices, candidates, objective="utility", samples=39, seed=42, eligibility="from_start", **options)` accepts 1–64 candidates, 1–999 simulations and an integer seed. The smallest possible p-value is 1/(samples+1), or 0.025 by default. Choose enough draws for the required resolution. Keep (samples+1) × price count × candidate count ≤ 1,000,000. Each mₜ must be strictly below one so both simulated directions keep prices positive. Synthetic price underflow or overflow stops the experiment instead of dropping a draw.

## References

The local quant notes on synthetic nulls in chapter 17 motivated redoing the full search. The single-series sign model is a separate adaptation. We consulted [Phipson and Smyth](https://pubmed.ncbi.nlm.nih.gov/21044043/) on the finite-sample count and the [SciPy randomization test notes](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.permutation_test.html) on near ties.

The conditional fair-sign null is specific to this generator. This is not a general Reality Check. Learned preprocessing, feature choice and refitting must be repeated inside every simulated search if they were part of selection. Bootstrapping fixed realized returns answers a different question.
