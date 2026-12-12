# Audit a strategy search

[한국어](audit.ko.md) · [Configuration](../examples/audit.json) · [PBO](overfit.en.md) · [Null test](nulls.en.md) · [Walk-forward](research.en.md)

```sh
python3 -m apthq call audit @examples/audit.json --csv examples/market.csv --history runs/audit.jsonl
python3 -m apthq history runs/audit.jsonl
```

```python
from apthq.tools import read_csv
from apthq.audit import audit
from apthq.research import grid

prices = read_csv("examples/market.csv")["close"]
r = audit(
    prices,
    120,
    grid("breakout", window=[4, 8, 16]),
    gap=2,
    blocks=6,
    samples=9,
    lag=1,
    fee_bps=2,
    slippage_bps=1,
)
assert r["holdout"]["start"] == 122 and r["selection"]["splits"] == 20
print(r["candidate"], r["null"]["pvalue"], r["holdout"]["excess_return"])
```

## Read the output

1. Before looking at results, choose a single price column, 2–32 distinct hypotheses, execution assumptions, a training cutoff, a gap and either `utility` (net total return minus maximum drawdown) or `total_return`. Duplicate trials distort ranks. Reserve the suffix. Use `experiment` on a separate development sample for repeated revisions.
2. `train` counts intervals. Only prices 0 through train go into `trials`, `null` and `selection`. The null uses the **maximum** score of a complete search on each randomized path. At most 1M (samples + 1) × prefix prices × candidates. Every training simple return must have magnitude below 1. `samples` is 1–999.
3. `selection.pbo` uses the training net-return matrix in input order. Choose an even `blocks` between 2 and 12 dividing the scored interval count exactly, at most 200k return cells. These combinatorial splits reuse history. They diagnose selection instability. They do not simulate chronological forecasts.
4. `winner` is the zero-based index of the largest training score, earliest in a tie. Freeze that candidate and its parameters. Evaluate the suffix once from `train+gap` with zero inventory. Signals see the gap. A lagged target cannot precede selection. By default both the winner and the constant reference (unit long capped at gross limit) obey the same lag, band, fees and terminal liquidation. `excess_return` subtracts reference net return from the base case. `stress` also shifts execution one bar, adds 5 bps per side, and combines one extra bar with 10 bps. These scenarios do not change selection.

The supplied CLI example uses a synthetic path and three candidates. With seed 42 it picks momentum 8, with 20 complementary splits, PBO 0.05 and 3 of 39 randomized maxima matching or beating the observed score (corrected p = 0.10). This small example checks reproducibility. Retuning after inspecting the suffix consumes that holdout. Look for new unseen data.

## Check sensitivity before the holdout

`eligibility="from_start"` scores all train intervals. A winning candidate with no possible fills has status `no_eligible_intervals`. Set `eligibility="common_ready"` to score from the latest eligible fill across candidates. With no shared return, `audit` reports `incomparable`, leaves winner, selection and holdout null, and runs zero randomized searches. With a nonempty prefix, choose a block count dividing `scored_intervals`. See [entry timing](research.en.md) for both constant references in `holdout.references`. Set `reference_timing="precommitted"` to measure excess against the earlier order.

The Python function `training_sensitivity` reads prices 0…train only. Run it before opening the suffix with the three candidates and costs from the audit example.

```python
import json
from pathlib import Path
from apthq.audit import training_sensitivity
from apthq.tools import read_dataset

cfg = json.loads(Path("examples/audit.json").read_text())
prices = read_dataset("examples/market.csv", max_rows=121)["columns"]["close"]
checks = training_sensitivity(prices, cfg["train"], cfg["candidates"], **cfg["options"])
print([(r["blocks"], r["pbo"]) for r in checks["pbo"]])
print([(r["samples"], r["pvalue"]) for r in checks["null"]])
```

To check just the first 39 randomized paths in the CLI, use `--rows 121` to load only those 121 training rows.

```sh
python3 -m apthq call null_search '{"prices":"@close","samples":39,"candidates":[{"name":"momentum","window":8},{"name":"trend","fast":5,"slow":20},{"name":"breakout","window":16}],"options":{"lag":1,"fee_bps":2,"slippage_bps":1}}' --csv examples/market.csv --rows 121
```

| Blocks | Returns per block | Splits | PBO |
| --- | --- | --- | --- |
| 2 | 60 | 2 | 50.00% |
| 4 | 30 | 6 | 33.33% |
| 6 | 20 | 20 | 5.00% |
| 8 | 15 | 70 | 35.00% |
| 10 | 12 | 252 | 35.71% |
| 12 | 10 | 924 | 11.63% |

The training winner stays momentum 8. With seed 42, the first 39 simulated maxima include 3 exceedances, giving p = (3+1)/40 = 0.100. The first 999 include 111, giving 0.112. All block counts reuse the same return matrix. The 924 overlapping splits are dependent, and the two simulation budgets use nested draws. Keep the whole table. Choosing six blocks after viewing it adds another selection. The Python function takes `blocks` and `sample_counts` sequences. Incompatible counts return `incompatible_blocks` without trimming returns.

## Local history

`--history` is optional for CLI calls to `audit`, `compare`, `experiment`, `walk_forward` and `null_search`. Use a dedicated .jsonl file and one writer. Each append verifies previous checksums. `history PATH` verifies and lists runs. A successful record contains UTC time, version, SHA-256 of package sources, request and numeric data, supplied configuration (defaults tied to that version), and full tool output. In `audit` all training trial statistics are preserved. Keep your exact original input and configuration separately to reproduce the hashes. Records omit raw prices and paths. Calculation failures store hashes and exception type. CLI parsing and file-loading errors occur before logging.

Use the ignored `runs/` folder for private records. Checksums detect accidental edits and partial lines. They provide no authentication or protection against removed records. The MCP server never writes history. Local Quant chapters 3, 6 and 17 informed this workflow.

## Trace candidates and holdout access

```sh
python3 -m apthq call audit @examples/audit.json --csv examples/market.csv --manifest examples/manifest.json --history runs/family.jsonl
python3 -m apthq history runs/family.jsonl
```

The optional [metadata file](../examples/manifest.json) is a local CLI input. The same log also accepts `pairs_lab`, `compare_allocations`, `learning_test`, `volatility_test`, `arima_test` and `probability_validation`. Version 2 reads version 1 records. Each new row gets a unique trial_id or accepts a supplied one. Set parent_trial_id to an earlier ID in the same file. Keep research_id, candidate_family_id and hypothesis stable within a prespecified family. Exact duplicate specifications are retained, with the first index in duplicate_of after resolving defaults. Manual exclusions belong in excluded with reasons. Failures preserve exception class, reason and candidate hashes. Keep input files for replay.

`effective` includes tool defaults, side fee fallbacks and candidate parameters. Results include the tool's own split boundaries, diagnostics and scores. `inputs` hashes numeric arguments. CSV timestamp strings have a separate fingerprint. Record adjustment, revision, timing convention, currency and universe in dataset. Supply preprocessing, solver, fitted_state_sha256 and effective_trials_basis where relevant. In a checkout the CLI inspects Git revision and dirty status. Link external evidence via release_sha256, bundle_sha256 and fixture_sha256. The installed wheel can lack Git metadata. Runtime, source and output hashes permit comparisons across versions.

Use the same holdout_id each time a given interval is inspected. A successful tagged call records a view. Reuse in the same file labels the interval development and records the prior trial and view count. Unlogged inspections and deleted records are invisible. Revisions based on a viewed holdout need new data. Metadata and results are stored verbatim, so omit secrets and raw observations.

## Check for overlapping views

For a holdout inspection add a range to the optional CLI manifest. Use a fixed data source ID and a single integer clock per source. Here [122, 180) denotes the starts of 58 return intervals ending at price index 180. The end tick is excluded.

```json
{
  "holdout_id": "market-122-180",
  "holdout_range": [122, 180],
  "dataset": {"source_id": "fixed-source-id", "clock": "bar"}
}
```

The range requires a nonempty `holdout_id` and `dataset.source_id`. In the same history, `previous_views` counts prior successful views with that exact holdout ID. `overlap_views` lists earlier successful trial IDs whose half-open ranges overlap on that source, even if renamed. Adjacent ranges share no interval. Either form of reuse marks development data. This is a warning. CLI history cannot prevent inspection elsewhere or detect omitted or inconsistent metadata.
