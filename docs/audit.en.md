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
3. `selection.pbo` uses the training net-return matrix in input order. Choose an even `blocks` between 2 and 12 dividing train exactly, at most 200k return cells. These combinatorial splits reuse history. They diagnose selection instability. They do not simulate chronological forecasts.
4. `winner` is the zero-based index of the largest training score, earliest in a tie. Freeze that candidate and its parameters. Evaluate the suffix once from `train+gap` with zero inventory. Signals see the gap. A lagged target cannot precede selection. Both the winner and the constant reference (unit long capped at gross limit) obey the same lag, band, fees and terminal liquidation. `excess_return` subtracts reference net return from the base case. `stress` also shifts execution one bar, adds 5 bps per side, and combines one extra bar with 10 bps. These scenarios do not change selection.

The supplied CLI example uses a synthetic path and three candidates. With seed 42 it picks momentum 8, with 20 complementary splits, PBO 0.05 and 3 of 39 randomized maxima matching or beating the observed score (corrected p = 0.10). This small example checks reproducibility. Retuning after inspecting the suffix consumes that holdout. Look for new unseen data.

## Local history

`--history` is optional for CLI calls to `audit`, `compare`, `experiment`, `walk_forward` and `null_search`. Use a dedicated .jsonl file and one writer. Each append verifies previous checksums. `history PATH` verifies and lists runs. A successful record contains UTC time, version, SHA-256 of package sources, request and numeric data, supplied configuration (defaults tied to that version), and full tool output. In `audit` all training trial statistics are preserved. Keep your exact original input and configuration separately to reproduce the hashes. Records omit raw prices and paths. Calculation failures store hashes and exception type. CLI parsing and file-loading errors occur before logging.

Use the ignored `runs/` folder for private records. Checksums detect accidental edits and partial lines. They provide no authentication or protection against removed records. The MCP server never writes history. Workflow informed by local Quant chapters 3, 6 and 17 read before the competition.
