# Chronological learning with event labels

[한국어](learning.ko.md) · [Code](../apthq/learning.py) · [Tests](../tests/test_learning.py) · [Data clocks](data-contract.en.md)

This pre-event example uses a small deterministic ridge regression. It illustrates when a label can enter a fit and how to compare forecasts over shared dates. Inputs are one row per decision and asset, ordered by decision time. Keep the features point-in-time valid before passing them in. The splitter cannot detect a feature derived from a future price or a later revision.

```python
from apthq.learning import chronological_folds, learning_path, learning_test

times = list(range(10))
events = dict(
    times=times,
    label_start=list(range(1, 11)),
    label_end=list(range(2, 12)),
    label_available_at=list(range(2, 12)),
    train=6,
    test=2,
    warmup=1,
)
folds = chronological_folds(**events)
assert folds[0]["train"] == [1, 2, 3]
assert folds[0]["validation"] == [6, 7]
sample = dict(features=[[i, i % 3] for i in times], labels=times, **events)
path = learning_path(**sample)
assert path["states"][0].center[0] == 2.0
assert path["predictions"][:6] == [None] * 6
assert learning_test(**sample)["scores"]["scored"] == 4
```

At the first validation decision (time 6), row 0 is still in warm-up. Row 5's label interval [6,7] touches the first validation label [7,8]. Row 4 finishes at time 6 and becomes available exactly then. The fit occurs immediately before that instant, so neither row is eligible. The next fit at time 8 can use rows 1–5. The example uses arbitrary response values to make the split reproducible.

## Time and exclusion rules

| Input | Convention |
| --- | --- |
| `times` | Nondecreasing integer ticks. Integer-valued floats are accepted for CSV compatibility. Every row at one decision time belongs to the same validation group. |
| `label_start`, `label_end` | Closed interval of observations used by the outcome, including both endpoints. Start must be at or after the decision. Include the entry price if it contributes to the label. |
| `label_available_at` | First publication time, at or after the label end. Training needs publication **strictly before** `fit_time`. Encode intra-timestamp sequence in the input clock if necessary. |
| `train`, `test` | Counts of distinct decision times. The first validation block starts at offset train, including the warm-up and any gap. Expand training by test groups after every completed block. |
| `warmup`, `gap` | Omit the first warmup groups from all fits. Omit a further gap immediately before each validation block. These reduce eligible training rows without moving validation dates. |
| `embargo` | Defaults to zero. Optionally remove candidate decision groups immediately **after** each merged validation outcome interval. Document the dependency and duration that justify the setting. Strictly past-only folds contain no such candidates. |

The splitter merges overlapping validation label intervals and preserves holes in their union. It removes intersecting training labels, then unavailable labels, then embargoed rows. Exclusion counts use the first matching reason. A past-only fit also requires past-only feature construction. Multiple assets can have different publication delays or label lengths at one timestamp.

For a fixed h-step label ending and published at t+h on equally spaced data, `gap=h` leaves exactly the same eligible rows as automatic filtering with zero gap. With variable horizons or delayed publication, a fixed gap can leave stale labels or discard usable rows. A 60-bar moving average uses the previous 60 observations for feature construction. That history can cross into training from a validation row. It does not imply a 60-bar gap. Align candidates to the largest required warm-up before comparing them. See [TimeSeriesSplit](https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html) for fixed-gap semantics.

```python
from apthq.learning import purge_labels

t = list(range(8))
end = [0, 2, 3, 3, 4, 5, 6, 7]
offline = purge_labels(t, t, end, end, validation=[2], fit_time=8, embargo=1)
assert offline["train"] == [0, 5, 6, 7]
```

`purge_labels` accepts zero-based validation row indices and holds out all assets at their decision times. Here rows 1 and 3 overlap [2,3]. Row 4 is embargoed. A later fit time admits future observations relative to validation, so this split is retrospective. Use `chronological_folds` for a live-like sequence. Combinatorial purged cross-validation (CPCV) refits across combinations of chronological groups and can form several validation paths. This module implements a chronological sequence and a single-split purge helper. [PBO](overfit.en.md) instead studies how often a selected winner underperforms its peers using precomputed candidate returns. The two questions and inputs differ.

## Frozen versus online state

```python
from apthq.learning import fit, predict, transform, update

state = fit([[0, 7], [2, 7]], [0, 4], penalty=2)
assert transform([3, 99], state) == [2, 0]
assert abs(predict([3, 99], state) - 4) < 1e-10
moments = update(2)
later = update(6, moments)
assert moments.count == 1 and later.mean == 4
```

- Every fold estimates the column means, population standard deviations, unpenalized intercept and coefficients using its final eligible rows only. A constant column maps to zero even when a new value differs. The objective is squared error sum + penalty × squared coefficient norm, solved by Cholesky with penalty > 0. The immutable fitted state is shared only within that fold. See [ridge](https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.Ridge.html) and [preprocessing leakage](https://scikit-learn.org/stable/common_pitfalls.html).
- `predict(raw_row, fitted)` transforms internally. `update(observation, online_state)` produces separate scalar running moments (count, mean, sum of squared deviations) without mutating the model or old state. Advance these only when the observation is available. For predictors computed from past observations, predict first and update afterward. Reset state between independent experiments.
- `learning_path` provides aligned predictions, training-mean baselines and per-fold states. `learning_test` returns compact out-of-sample MAE and RMSE, exclusion counts and unused tail rows. Forecasts use a frozen fit within each block. Scoring is retrospective and row-weighted. Pending outcomes in the Python API require both label and publication time to be `None`. On the CLI and MCP supply JSON `null` for both. Predictions remain available while pending rows are excluded from errors. Keep actual finite labels for released rows. Never substitute zero for unavailable outcomes.
- Limits are 50,000 rows, 1–16 finite features after warm-up, 1–64 complete folds and at least two eligible rows per fit. Rows × folds ≤ 2 million and summed fit rows × feature count² ≤ 5 million. Partial tail blocks stay unused. Keep a separate final sample when changing hyperparameters.

Reading pointers supplied in the review are B1 *퀀트 투자를 위한 머신러닝·딥러닝 알고리듬 트레이딩*, 2nd ed., ch. 6 pp. 285–287, B4 *실전 시계열 분석* §14.2.2 and B5 *머신러닝 시스템 설계* §5.3. Local course chapter `kaist/lect/docs/quant/03_validation_and_leakage.md` covers purging, embargo, CPCV and PBO.

[Input clocks](data-contract.en.md) and [loss clocks](forecast-comparison.en.md) serve different decisions. At fit time t use only earlier releases. When reviewing forecasts at a cutoff, count targets released by that cutoff including equality. Resolve ties with sequence ticks before splitting. Preserve missing or pending dates on the loss clock.
