# quant-lib

[한국어](README.ko.md) · [Agent Skill](SKILL.md) · [CLI and MCP](docs/tools.en.md) · [C++](docs/cpp.en.md) · [Research design](docs/research.en.md)

A standalone library for turning time-ordered prices and order events into signals, simulating fills and costs, and measuring selection bias. It runs on the Python and C++ standard libraries. Examples use synthetic data.

The distribution is named `quant-lib`. Existing Python imports and CLI commands use `apthq`. The C++ header remains `apthq.hpp` and the namespace is `apthq`.

## Use as a Codex skill

The repository root is the [skill](SKILL.md). Clone the whole repository so the launcher, library and examples stay together. Python 3.9+ is enough to run the example without installing packages or starting an MCP server.

```sh
QL="${CODEX_HOME:-$HOME/.codex}/skills/quant-lib"
git clone --depth 1 https://github.com/seo-rii/quant-lib.git "$QL"
python3 -I -S -B "$QL/run.py" call experiment "@$QL/examples/experiment.json" --csv "$QL/examples/market.csv"
```

In a new Codex session, try `$quant-lib Run the bundled synthetic walk-forward experiment. Compare net returns and maximum drawdown with the reference over all four test folds.`

## First run

With Python 3.9+ you can run directly from a local checkout.

```sh
git clone https://github.com/seo-rii/quant-lib.git
cd quant-lib
python3 -m apthq demo
python3 -m apthq call experiment @examples/experiment.json --csv examples/market.csv
python3 -m examples.lab
python3 -m unittest discover -s tests
```

The demo uses a synthetic wave and returns three test folds. The JSON experiment uses a separate synthetic two-asset file and returns four test folds. Check `stats.max_drawdown`, the constant exposure `reference` and `last_fold_stress` before comparing returns. The numbers demonstrate the mechanics only.

```python
from apthq.signals import breakout
from apthq.backtest import backtest

prices = [100, 99, 102, 103, 101, 99, 98, 102, 103]
targets = breakout(prices, window=2)
trial = backtest(prices, targets, lag=1, fee_bps=2, slippage_bps=1)
print(trial["weights"], trial["stats"]["total_return"])
```

## Start from your observations

|Available data|First calculation and minimum input|Limit and next check|
|---|---|---|
|One close column|`breakout` needs one more observation than its window|No queue priority. Check [common readiness](docs/research.en.md).|
|Asset scores and exposures|`neutralize` with three assets and a single style|Inspect [norms before scaling](docs/factors.en.md) for nearly zero residuals.|
|Quotes and fills|`target_order` with cash, quotes and lot. Supply decision, arrival and terminal prices for `implementation_shortfall`.|Avoid subtracting [missed volume](docs/costs.en.md) again.|
|Finite opportunities and signal|`inventory_policy` with two stages and persistence 0.9|Lagged orders need [additional state](docs/decision.en.md).|
|Two aligned forecasts|`loss_table` with target and release time|[Error and net P&L](docs/forecast-comparison.en.md) can rank differently.|

The [synthetic checks](examples/quant_checks.py) default to 2,000 paths per scenario. `--quick` skips that simulation. Add `--cpp` for compiler boundary checks. Both language guides use the same executable fixtures.

```sh
python3 -I -S examples/quant_checks.py --quick
python3 -m examples.decision_lab
python3 -m examples.forecast_lab
python3 -m apthq list --group execution
```

## Choose a path

| Goal | Start here |
|---|---|
| Decide when an input is usable | [Clocks and revisions](docs/data-contract.en.md) · [Labels and fitted states](docs/learning.en.md) |
| Check units, fills and porting assumptions | [Accounting comparison](docs/accounting.en.md) · [Python and C++](docs/contracts.en.md) |
| Find evidence and limitations | [Books, papers and tests](docs/references.en.md) · [Pair formation and hedging](docs/pairs.en.md) |
| Run any of 90 calculations from the terminal or MCP | [Tool reference](docs/tools.en.md) · [One request per tool](examples/calls.json) |
| Build a causal price strategy | [11 strategies, 10 indicators and 4 streaming classes](docs/signals.en.md) |
| Allocate risk, trade a pair, rotate holdings or cap turnover | [Multi-asset guide](docs/portfolio.en.md) |
| Account for costs, select parameters, assess overfitting | [Replay equations and evaluation protocol](docs/research.en.md) · [Lab](examples/lab.py) |
| Simulate market depth, price options, size trades | [Execution and calculator guide](docs/calculators.en.md) |
| Simulate passive fills, track funds and stress liquidity | [Queues](docs/making.en.md) · [Order ledger](docs/ledger.en.md) · [Costs](docs/costs.en.md) |
| Solve sequential games and value contracts | [Bayes](docs/probability.en.md) · [Stopping](docs/stopping.en.md) · [Derivatives and bonds](docs/derivatives.en.md) |
| Model time series and OHLCV signals | [EWMA and GARCH](docs/volatility.en.md) · [ARIMA and OU](docs/autoreg.en.md) · [VWAP and ATR](docs/technical.en.md) |
| Turn a formula into a factor portfolio | [Formula language](docs/alpha.en.md) · [Rank IC](docs/factors.en.md) · [Multiple testing](docs/multiple.en.md) |
| Validate an entire search and keep trial records | [Holdout and log](docs/audit.en.md) · [PBO](docs/overfit.en.md) · [Randomization](docs/nulls.en.md) |
| Adapt a fast event loop | [C++17 and C++20](docs/cpp.en.md) · [Example](cpp/example.cpp) |

## Run a complete check

The [integrated lab](examples/strategy_lab.py) builds four synthetic assets, freezes the strategy and variance parameters on 80 intervals, then evaluates the selected rule and a prespecified factor on the last 40. The [audit configuration](examples/audit.json) shows how to keep trial results and execution assumptions in a separate file.

```sh
python3 -m examples.strategy_lab
python3 -m examples.factor_trade
python3 -m examples.pairs_lab
python3 -m examples.allocation_lab
python3 -m apthq call audit @examples/audit.json --csv examples/market.csv --manifest examples/manifest.json --history runs/audit.jsonl
python3 -m apthq history runs/audit.jsonl
```

The example uses `@close` to refer to a CSV column. Run `python3 -m apthq list audit` for inputs and defaults. [History files](docs/audit.en.md) are a CLI-only option. Keep the original input to reproduce a run.

## Build a reviewable file

```sh
python3 -m apthq bundle examples/stream.py -o build/stream.py
printf '10\n11\n12\n13\n12\n10\n' | python3 -I build/stream.py
python3 -m apthq bundle cpp/example.cpp -o build/stream.cpp
g++ -O2 -std=gnu++17 build/stream.cpp -o build/stream
printf '10 11 12 13 12 10\n' | ./build/stream
```

Both examples emit `0 0 0 1 1 -1` on separate lines. Choose new paths for outputs. Python entry points use explicit top-level imports such as `from apthq.signals import breakout`. See the [bundler's MODULES](apthq/bundle.py) for supported modules. Avoid wildcard and dynamic imports. Check any external dependencies separately. In C++, put `#include "apthq.hpp"` once on its own line. The adjacent header takes priority over the repository's `cpp/` directory.

## Use in another project

- Install a local checkout with `python3 -m pip install /path/to/quant-lib` in a fresh Python environment. Keep it separate from installations of the former `apth-quant` distribution because both provide the same module. For reproducibility, check out a specific commit first and record its repository and hash.
- Compile with `-I/path/to/quant-lib/cpp` for C++. Keep the checkout for headers, examples and bilingual documentation.
- For MCP, configure your Python executable with `-I -S /path/to/quant-lib/run.py mcp`. Optionally preload columns at startup with `--csv /path/to/market.csv`. See the [tool reference](docs/tools.en.md) for arguments and examples.
