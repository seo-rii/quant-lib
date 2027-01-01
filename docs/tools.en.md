# CLI and MCP reference

[한국어](tools.ko.md) · [Setup](../README.md) · [All 90 argument objects](../examples/calls.json) · [Implementation](../apthq/tools.py)

## Try one request

```sh
python3 -m apthq list
python3 -m apthq list backtest
python3 -m apthq call catalog --csv examples/market.csv
python3 -m apthq call signals '{"prices":[10,11,12,13,12,10],"candidate":{"name":"breakout","window":3}}'
python3 -m apthq call portfolio_replay '{"prices":"@close,peer","method":"rotate","params":{"window":12}}' --csv examples/market.csv
python3 -m apthq call experiment @examples/experiment.json --csv examples/market.csv
```

Use `paired` to compare two judge logs by seed without writing a JSON request.

```sh
python3 -m apthq paired baseline.log candidate.log --target 5000
```

Give each program the same independent seeds. Supply the judge's score output with `(seed N): score X` lines or two `seed,score` columns, one result per seed. A bare `score 0` and its `Day N:` error count as one failed run worth zero. A zero with final cash or a zero in the two-column file is a valid score.

- Check `pairs` against the planned count. Seeds missing from both logs are undetectable. The CLI reports candidate minus baseline on common seeds, the standard error and an approximate 95% normal interval.
- `verdict` stays `undecided` if either log has failures, seeds differ, fewer than 30 pairs match, or the interval includes zero. With complete, failure-free data and at least 30 pairs, equal scores on every seed give `identical`.
- `pairs_needed` estimates the **total** independent pairs for 80% power at two-sided 5%, with a floor of 30. Set `--target` to a positive gain for planning. It does not change the verdict. Omit it to use the absolute observed difference. A zero effect or zero spread leaves the estimate `null`. Confirm a selected winner on fresh seeds.

`paired` is available in the CLI only.

`list NAME` prints the actual JSON schema with required keys, types and defaults. `call NAME` takes an inline JSON object, `-` for stdin or `@path.json` for a CLI-only request file. Omit the object for `catalog`. In an MCP client use the same name and send the object as arguments. From Python call `apthq.tools.call(name, arguments, columns)` or import the calculation directly. CLI errors exit with code 2. MCP tool errors return `isError` and a short diagnostic.

## Price data

Use an ascending sequence of finite positive closes or a time × asset matrix. Inline arrays work without CSV. Supply one UTF-8 CSV with unique numeric column names, for example `time,close,peer` followed by `0,100,102`. The optional first `time`, `date` or `timestamp` column must increase strictly using [exact clock keys](data-contract.en.md). Use fixed-width ISO dates in one timezone. With no time column the supplied order is authoritative. Align and check spacing yourself. Invalid rows fail the whole load.

`"prices":"@close"` selects a preloaded column. `"prices":"@peer,close"` builds a matrix in the selected order. No tool opens paths from a request. Load only the columns you want to make available to the MCP client. Restart the server to load changes. Prices are preloaded at startup for convenience. Avoid inspecting reserved holdout observations during selection.

The first column can also be `Gmt time` or `datetime`. For day-first dates add `--time-format '%d/%m/%Y'` alongside `--csv` at CLI or server startup. See [date parsing and variance tests](volatility.en.md).

## Tool map

| Tool | Inputs and returned values |
|---|---|
| `catalog` | Strategy parameters, six default candidates and column lengths |
| `diagnostics` | Prices to path efficiency, lag-one autocorrelation, unchanged bars and risk metrics |
| `snapshot` | Prices and window ≥ 2 to latest moving averages, RSI, volatility, z-score, regression, bands and previous channel |
| `signals` | Prices, candidate and tail 1–500 to signed targets |
| `backtest` | Prices, exactly one candidate or targets, optional options and tail 0–500. Returns stats and optional path suffix |
| `compare` | Candidate list to descending in-sample scores. `selection="plateau"` ranks by the [adjacent-grid mean](research.en.md) |
| `walk_forward` | Train, test, optional gap and candidates to choices, fold boundaries and aggregate net stats |
| `stress` | One candidate to four fee and delay cases |
| `experiment` | Walk-forward plus constant exposure reference, diagnostics, last-fold stress and seeded resampling |
| `performance` | Simple decimal changes, periods and per-bar risk_free to performance and tail metrics |
| `bootstrap` | Changes, block, samples and seed to return and drawdown quantiles |
| `allocation` | Entire price matrix to next weights, volatility and fractional risk contributions |
| `portfolio_replay` | Matrix, method rotate/pair/custom and params or target matrix to net stats and latest target |
| `book` | Bid and ask levels and optional previous best quote to spread, imbalance, weighted mid and OFI |
| [`fair_value`](calculators.en.md) · [`quote_plan`](calculators.en.md) | Four reference prices from one book, then take, clear and resting orders inside a position limit |
| `sweep` | One side, signed quantity, optional limit and fee to fills, signed residual, VWAP and cash change |
| `book_replay` | Fresh snapshots, inventory targets, starting cash and unit limit to marked outcome and last ten order attempts |
| `maker_quote` | Inventory and model parameters to reservation price and rounded bid/ask |
| `target_order` | Account, target weight, quotes, caps and lot to signed order |
| `schedule` | Signed integer quantity and forecast volumes to integer slices |
| `black_scholes` | Spot, strike, years, rate, vol and optional kind and dividend to European price and Greeks |
| `implied_vol` | Option price in place of vol to inferred annual volatility |
| `position_size` | Stop risk to units, loss at stop and notional |
| `kelly` | Win probability and payoff to raw fraction and clipped weight |
| [`passive_replay`](making.en.md) · [`hedge_order`](making.en.md) | Replay resting queues, measure adverse selection, size a hedge and check residual exposure |
| [`bayes`](probability.en.md) · [`beta_predictive`](probability.en.md) · [`game_edge`](probability.en.md) | Update discrete beliefs and beta-binomial predictions. Compare conditional fills with unconditional prices |
| [`optimal_stopping`](stopping.en.md) · [`bayesian_stopping`](stopping.en.md) · [`calibration`](stopping.en.md) | Compare immediate and continuation payoffs, check binary probability calibration |
| [`monte_carlo`](derivatives.en.md) · [`put_call_parity`](derivatives.en.md) · [`delta_hedge`](derivatives.en.md) | Antithetic European pricing, parity residual and discrete hedging P&L |
| [`bond_metrics`](derivatives.en.md) · [`vasicek_discount`](derivatives.en.md) | Coupon price, DV01, duration and short-rate discount factor |
| [`volatility_test`](volatility.en.md) | Rolling, EWMA and GARCH forecast errors plus next volatility |
| [`range_volatility`](volatility.en.md) | Per-bar log-return variance from open, high, low and close |
| [`arima_forecast`](autoreg.en.md) · [`ou_fit`](autoreg.en.md) · [`ou_path`](autoreg.en.md) | ARIMA levels and OU estimation, half-life and seeded paths |
| [`technicals`](technical.en.md) · [`atr_trailing`](technical.en.md) · [`volume_filter`](technical.en.md) | Session VWAP, directional movement, pivots, trailing exits and frozen return-volume thresholds |
| [`alpha_replay`](alpha.en.md) | Formula and market panel to scores, normalized weights, diagnostics and net replay |
| [`factor_report`](factors.en.md) | External score matrix to rank IC, ICIR, quantile returns and persistence by horizon |
| [`adjust_pvalues`](multiple.en.md) · [`probabilistic_sharpe`](multiple.en.md) · [`deflated_sharpe`](multiple.en.md) · [`sharpe_inference`](multiple.en.md) | Holm, Bonferroni or BH correction, PSR and DSR on per-bar returns, Sharpe interval and minimum track record |
| [`null_search`](nulls.en.md) | Rerun the complete search with randomized return signs |
| [`pbo`](overfit.en.md) | Net returns by candidate to complementary-block rank reversals |
| [`audit`](audit.en.md) | Training trials, null search, PBO, frozen winner and stressed holdout |
| [`trade_cost`](costs.en.md) | Signed order value and daily traded value to per-side charges, impact and cash flow |
| [`order_ledger`](ledger.en.md) | Order events to shared cash, reservations, fills and duplicate counts |
| [`as_of`](data-contract.en.md) | Choose a released vintage by time and sequence |
| [`learning_test`](learning.en.md) | Purge unpublished and overlapping labels and freeze fold-specific ridge fits |
| [`hac_mean`](factors.en.md) · [`neutralize`](factors.en.md) · [`factor_experiment`](factors.en.md) | Paired mean intervals, group and style residuals, overlapping holdings and costs |
| [`estimate_covariance`](portfolio.en.md) · [`allocation_report`](portfolio.en.md) · [`compare_allocations`](portfolio.en.md) | Compare fixed, OAS and EW risk inputs and allocation methods on common folds |
| [`arima_test`](autoreg.en.md) · [`ou_sensitivity`](autoreg.en.md) | Compare forecast baselines, interval coverage and half-life stability |
| [`engle_granger`](pairs.en.md) · [`pairs_lab`](pairs.en.md) | Residual test with a specified null and out-of-sample hedge comparison |
| [`post_only_quote`](making.en.md) · [`quote_calibration`](making.en.md) | Include pending units, tick checks and unfilled exposure time |
| [`execution_schedule`](costs.en.md) | Balance temporary impact and inventory risk under lot and participation limits |
| [`iv_diagnostics`](calculators.en.md) | Vega, price residual and bracket width |
| [`greek_check`](derivatives.en.md) · [`crr_price`](derivatives.en.md) · [`asian_option`](derivatives.en.md) | Finite differences, American exercise and path-dependent pricing |
| [`probability_validation`](probability.en.md) | Freeze calibration and measure later outcomes by regime and sizing policy |
| [`test_budget`](multiple.en.md) | Pair family size, Holm cutoff and minimum simulation budget |
| [`cusum`](pairs.en.md) · [`pair_alarm`](pairs.en.md) | Monitor standardized innovations or a frozen pair hedge. The alarm leaves orders unchanged |
| [`inventory_policy`](decision.en.md) | Best initial action and full finite-horizon inventory table |
| [`implementation_shortfall`](costs.en.md) · [`cumulative_impact`](costs.en.md) | Parent orders, opportunity cost and split-invariant impact within one liquidity bucket |
| [`book_forecast`](making.en.md) · [`competing_events`](making.en.md) | Conditional mid changes and censored first-event incidence |
| [`micro_price`](making.en.md) | Mid adjustments by spread and imbalance state (Stoikov micro-price), estimated in sample |
| [`option_chain_checks`](derivatives.en.md) | Check a single European call expiry and optional put parity |
| [`cvar_check`](portfolio.en.md) | Fractional historical tails versus the fixed-portfolio CVaR objective |
| [`loss_table`](forecast-comparison.en.md) · [`sum_sharpe`](forecast-comparison.en.md) | Matched forecast losses with HAC and serial covariance of arithmetic sums |

For dated observations and a mean IC interval, pass ordered string `dates`, `details=true` and `hac_lags` to `factor_report`. Detailed output allows 2,048 time rows × horizon choices in total. `volatility_test` also reports QLIKE and standardized residual diagnostics. Choose the `passive_replay` clock in the [queue guide](making.en.md). For incremental events and restoration use Python [OrderLedger](ledger.en.md).

Inline JSON accepts `null` for unavailable vintage values, missing HAC values or scores, pending binary outcomes and availability, and an absent quote side. CSV data must be finite. Record [trial lineage](audit.en.md) on the CLI with `--manifest examples/manifest.json --history runs/family.jsonl`.

The formula language interprets [allowlisted operations](alpha.en.md) only. Keep asset order and `options.lag` consistent when comparing diagnostics with trading results. `audit` works without files. Only the CLI can save [trial records](audit.en.md) via `--history runs/audit.jsonl`. See `python3 -m apthq list NAME` and each guide for per-tool limits.

See [signals](signals.en.md), [research](research.en.md), [portfolio](portfolio.en.md) and [calculators](calculators.en.md) for definitions. Strategy parameters go beside `name`, as in `{"name":"momentum","window":8}`. Replay controls go inside `options`. No tool takes code, commands, URLs or arbitrary file names for execution.

## Limits and validation

The JSON interface bounds vectors at 50,000 observations, matrices and CSV files at 32 assets and 200,000 cells, depth snapshots at 2,048, passive events at 10,000 and ledger events at 1,024, grids at 64 candidates and walk-forward at 32 folds. Keep rows × folds × candidates ≤ 1,000,000 and explicit bootstrap draws × rows ≤ 10,000,000. Prefer smaller grids and the direct library for heavy local work. Stdio frames are single-line UTF-8 JSON-RPC up to 2 MiB per incoming line. The server processes calls serially. Its tools-only [MCP implementation](https://modelcontextprotocol.io/specification/2025-11-25/server/tools) negotiates revisions 2024-11-05, 2025-03-26, 2025-06-18 and 2025-11-25. Recent clients get both structured objects and JSON text.

`python3 -m unittest discover -s tests` exercises the CLI, independent bundles, every sample call, protocol errors, causality and math. To check interoperability with the MCP Python SDK, install the test dependencies in a separate Python 3.11 environment and run `python3 tests/sdk_smoke.py`. Tested with `mcp==1.30.0` and `jsonschema==4.26.0`. Those are optional test dependencies. The server starts under `-I -S` without those packages.

## Scope and limits

`python3 -m apthq mcp --group execution` lists and accepts only that group and `catalog`. Preview with `list --group NAME`. Choices are `research`, `series`, `portfolio`, `execution`, `probability` and `pricing`. Omit the option for all groups. Tool names are the keys in `examples/calls.json`. Use `--rows 121` to preload just the first 121 data rows. Select `eligibility="common_ready"` for joint comparisons. `experiment` and `audit` distinguish both reference clocks.

|Task|JSON bound|Direct Python and bundles|
|---|---|---|
|Orders and fills|512 forecast quotes, 4,096 competing events, slices or fills each, 256 strikes|Bundle the calculation functions. Python accepts 10,000 quotes or first events.|
|Evaluation|256 loss rows, 512 input rows for detailed ARIMA, 19–1,999 pair simulations and 2M row-draw products|50,000 loss rows in Python. Check the simulation budget first.|
|Decisions and allocation|4,096 inventory state-times, 20 assets and 10 allocation rules|Generic `finite_horizon` and `hrp_sensitivity` are Python only.|
|Large diagnostics|`training_sensitivity`, `spa`, `mcs` and `paired_sharpe` stay off MCP|Run these and the alarm experiments locally in Python.|
|Files and trial logs|No request-supplied file paths in MCP|CSV, history and registry excluded from bundles.|

Import the calculation directly from its defining module. The bundler includes each implementation once and assigns aliases at their original import sites. [Tests](../tests/test_boundaries.py) exercise multiline comments and intervening assignments. Dynamic, nested and wildcard library imports remain unsupported.
