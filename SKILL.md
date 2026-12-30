---
name: quant-lib
description: Run offline quantitative research with quant-lib (apthq). Use for cost-aware backtests, historical stock universes, as-filed fundamentals, walk-forward strategy comparisons, portfolio and factor analysis, order-book replay, derivatives pricing, and standalone Python or C++ bundles. 퀀트 전략 백테스트, 공시 시점과 생존 편향 점검, 거래 비용과 체결 모의실험, 포트폴리오 분석에 사용합니다.
---

# Quant Lib

Use the Python 3.9+ standard-library CLI bundled with this skill. Resolve `QL` to the absolute directory containing this `SKILL.md`. Keep the caller's working directory so relative paths to their data still work. The local [launcher](run.py) loads this copy of `apthq` even when another version is installed.

## Run a calculation

Pick the smallest calculation that answers the question. Check its inputs with `list NAME` and look up the matching key in [examples/calls.json](examples/calls.json) for a working request. Use the [tool map](docs/tools.en.md) or [한국어 도구 목록](docs/tools.ko.md) for limits and alternatives.

```sh
python3 -I -S -B "$QL/run.py" list --group research
python3 -I -S -B "$QL/run.py" list experiment
python3 -I -S -B "$QL/run.py" call catalog --csv "$QL/examples/market.csv"
python3 -I -S -B "$QL/run.py" call experiment "@$QL/examples/experiment.json" --csv "$QL/examples/market.csv"
```

To reproduce the bundled **synthetic** experiment, use [experiment.json](examples/experiment.json) as shown above. It specifies four candidate strategies and a borrowing cost, while the shorter entry in `calls.json` uses defaults for both. Expect four test folds of 24 return intervals each.

For a user's analysis, use their inputs and label any assumptions. Keep data, request files and outputs in their workspace.

- Pass a JSON object inline, `-` for stdin, or `@path.json` for a request file. Inside JSON, `"@close"` selects a numeric CSV column and `"@close,peer"` builds a time-by-asset matrix in that order. Check column names and row counts with `call catalog --csv FILE`. Use `--rows N` to expose just a training prefix.
- Verify chronology, observation availability and units. A leading time column must increase strictly. Without one, the file's row order determines time. Use the [data contract](docs/data-contract.en.md) for revisions or delayed labels.

## Choose the workflow

| Question | Tools and checks |
|---|---|
| How did one strategy perform? | Use `backtest` with either a `candidate` or explicit `targets`. For an existing series of decimal returns use `performance`. Check [signal warm-up](docs/signals.en.md) and [trading costs](docs/costs.en.md). |
| Does a stock screen beat an index? | Read the [historical equity guide](docs/dated-equities.en.md) or [한국어 가이드](docs/dated-equities.ko.md) for changing membership, filing dates, share counts, missing coverage, delisting proceeds and search bias. Try the [offline example](examples/dated_equities.py) before adapting an issuer join. |
| Is a stock signal or combination credible? | Use the [signal diagnostics](docs/equity-signals.en.md) or [한국어 점검표](docs/equity-signals.ko.md) for Form 4 timing, overnight returns, rank buffers, ties, equity exposure, data coverage, mixed schedules, staggered capital, timing dispersion and merger payouts. Run the [synthetic checks](examples/equity_signals.py) before testing historical data. |
| Does the selection hold up? | `compare` ranks in sample. Use `experiment` for [walk-forward evaluation](docs/research.en.md) or `audit` for a [frozen final holdout](docs/audit.en.md). Set `train`, `test` and `gap` in return intervals where applicable. Keep the holdout out of tuning. |
| How do exposures or forecasts differ? | Use [compare_allocations](docs/portfolio.en.md), [factor_experiment](docs/factors.en.md), [pairs_lab](docs/pairs.en.md) or [loss_table](docs/forecast-comparison.en.md). Align dates, labels, asset order and execution assumptions across alternatives. |
| Can an order fill? | Use [sweep or quote_plan](docs/calculators.en.md) for one book, [passive_replay](docs/making.en.md) for queue events, and [order_ledger](docs/ledger.en.md) for acknowledged fills. A close alone cannot establish queue position. |
| How should a contract or decision be evaluated? | Check [pricing conventions](docs/derivatives.en.md), [volatility units](docs/volatility.en.md) or the [decision horizon](docs/decision.en.md) before selecting a tool. |

## Verify and report

For a stock screen, record coverage at each decision and trace exits through settlement. Separate the rule specified up front, any training-only selection and the best result found after inspecting the evaluation period. Mark periods used to choose a blend or change a filter as exploratory.

For weight replays put `lag`, `fee_bps` and `slippage_bps` inside `options`. Defaults are one bar of lag and zero costs. Apply the lag once. Use `eligibility="common_ready"` when strategies need a shared warm-up. State the actual timing and costs alongside results.

For `experiment`, compare `stats` with `reference` on the same intervals. Report net return, maximum drawdown and fold count. Inspect each fold's `stats.turnover` and identify any losing folds. Compare scenarios in `last_fold_stress` with its own `base`, since they cover only the last fold. Include the command or request needed to reproduce the answer.

For a standalone file use `python3 -I -S -B "$QL/run.py" bundle ENTRY -o NEW_FILE`. Python entries need explicit top-level imports. C++ entries need one standalone `#include "apthq.hpp"` and prefer an adjacent header. Check the [language conventions](docs/contracts.en.md) and compare original and bundled output on identical input.
