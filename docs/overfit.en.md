# Does the backtest winner keep its rank?

[한국어](overfit.ko.md) · [Implementation](../apthq/overfit.py) · [Tests](../tests/test_overfit.py) · [Replay](research.en.md)

Use `pbo(changes, blocks=8, objective="utility")` to check for selection overfitting across a fixed set of candidate strategies. Each row represents the same period for all candidates, oldest first. Each column holds one candidate's **simple decimal returns after costs**. Include all variants tried on the development data. Reserve the final test period for a separate evaluation.

```python
from apthq.overfit import pbo

changes = [[0.10, -0.10, 0], [-0.10, 0.10, 0]]
out = pbo(changes, blocks=2)
assert out["pbo"] == 1
assert out["selection_counts"] == [1, 1, 0]
assert out["constant_columns"] == [2]
assert out["mean_oos_percentile"] == 0.25
```

Here the first strategy wins the first period, the second wins the second, and sitting out earns zero. Whichever period you use to pick a winner, that winner finishes last in the other period. The lowest rank among three candidates gives a percentile of 1/4. These two periods illustrate the calculation only.

## Method and output

Split the rows into equal contiguous blocks. Enumerate every choice of half the blocks for selection and use the complement for evaluation. Eight blocks give 70 splits, including each reversal. Within each half, concatenate the chosen returns chronologically and start with wealth 1. Each bar compounds by 1 + return. `utility` subtracts the maximum fractional drawdown from compounded total return, matching the research ranking. `total_return` uses just the compounded return.

| Output | Interpretation |
|---|---|
| `selection_counts` | Number of training wins per column. Exact ties share each win equally, so counts can be fractional and sum to `splits`. |
| `constant_columns` | Zero-based indices of fixed return streams. Cash earning zero stays eligible and can win against losing strategies. |
| `mean_oos_percentile` | Mean held-out rank of the selected candidate divided by candidate count plus one. Lowest score ranks first. Tied scores share the average rank. |
| `pbo` | Fraction of selections below the held-out median rank, counting an exact midpoint as half. Identical candidates yield 0.5 under this neutral tie convention. |
| `median_logit` | Weighted median of log(p/(1−p)) for held-out rank percentile p. Negative values indicate a typical rank below the midpoint. |
| `mean_oos_score`, `loss_probability` | Average held-out objective and fraction of selections with strictly negative held-out **total return**. All summaries use training tie weights. |
| `observations`, `candidates`, `blocks`, `block_size`, `splits`, `objective` | Input dimensions and evaluation settings. |

A winner can lose money every time while consistently outranking its peers. Compare `loss_probability` with `pbo`. Repeated or highly similar columns affect relative ranks, so log the candidate list and any deduplication policy before reviewing results.

## Limits

Supply 2–32 candidates and at most 200,000 matrix entries. Each return must be finite and at least −1. Use an even block count from 2 to 12 with a positive row count exactly divisible by it. Align warmup dates before calling. The implementation caches block wealth, peak, low and drawdown to account for peak-to-trough losses spanning blocks.

This retrospective analysis can use later dates to select an earlier test winner. It reuses previously generated returns without refitting models, resetting positions at block boundaries or recomputing fees across gaps. Overlapping splits are dependent. Choose blocks long enough to reflect holding periods, keep the original replay causal, and verify performance separately with chronological walk-forward testing.

## Sources

The split and rank design follows Bailey, Borwein, López de Prado and Zhu, [The Probability of Backtest Overfitting](https://www.davidhbailey.com/dhbpapers/backtest-prob.pdf). Utility and neutral ties are choices in this implementation. Local references include `kaist/lect/docs/quant/03_validation_and_leakage.md` on PBO and `17_systematic_research_engineering.md` on recording every trial.

This ranking diagnostic uses already generated paths. It does not refit a model or establish a temporal null. For a fixed strategy and benchmark, resample the same contiguous date blocks jointly to retain their covariance.

## Match PBO to the search

A return matrix alone cannot distinguish a deliberate cash rule from a long warm-up. In [audit](audit.en.md), `eligibility="common_ready"` starts each replay flat at the same first eligible fill, then passes exactly `scored_intervals` rows into PBO. For 8 training returns, momentum windows 1 and 3 and lag 1, scoring starts at 4. Two blocks then contain two returns each. Direct `pbo` users must align the matrix themselves. Inspect `block_size` against typical holding times and report the prespecified sensitivity table on training data. Small blocks and shared dates can make even 924 splits highly dependent.
