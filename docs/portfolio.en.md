# Multi-asset strategies and constraints

[한국어](portfolio.ko.md)

Use **time × asset** lists in oldest-first order. Keep each column tied to one asset, align timestamps and use finite positive prices. A target at row `t` may use that row. Apply a delay reflecting how observations become available. This example uses the next close and small illustrative costs. The prices are synthetic.

```python
from apthq.backtest import replay
from apthq.portfolio import (
    asset_returns,
    covariance,
    min_variance,
    risk_budget,
    risk_contributions,
    allocation_path,
    rotate,
    pair_trade,
    scale_to_risk,
    rebalance,
)

px = [[100, 100, 100], [102, 99, 103], [105, 101, 101], [104, 100, 106], [108, 103, 105]]
cov = covariance(asset_returns(px))
w = min_variance(cov, cap=0.5)
print([round(x, 4) for x in w])  # [0.2824, 0.3534, 0.3642]
b = risk_budget(cov, [2, 1, 1])
print([round(x, 3) for x in risk_contributions(b, cov)])  # [0.5, 0.25, 0.25]

# Last observation only, assuming 252 intervals per year
desired = scale_to_risk(b, cov, target=0.08, periods=252, gross=1, cap=0.6)
print(rebalance([0.3, 0.3, 0.4], desired, band=0.01, turnover_limit=0.2))

# Historical replay requires targets computed from each available prefix
path = allocation_path(px, window=2, step=1, method="min_variance", cap=0.6)
print(replay(px, path, lag=1, fee_bps=2)["equity"])
print(rotate(px, window=2, top=1, long_short=True)[-1])
print(pair_trade([row[:2] for row in px], window=3)[-1])
```

## Estimate one allocation

| Call | Meaning |
|---|---|
| `asset_returns(prices)` | For T ≥ 2, yields T−1 rows of simple returns, each price divided by the preceding price minus one. |
| `covariance(returns, shrinkage=0.1)` | At least two return rows. Unbiased sample covariance S with off-diagonal entries multiplied by 1−shrinkage. A setting of 1 removes correlations. |
| `portfolio_risk(weights, cov, periods=1)` | Standard deviation √(periods × wᵀΣw). Scaling assumes uncorrelated returns across intervals. |
| `risk_contributions(weights, cov)` | Fractional contributions wᵢ(Σw)ᵢ / (wᵀΣw). They sum to one. Hedging can give negative shares. Zero variance raises `ValueError`. |
| `inverse_volatility(cov)` | Normalize reciprocal standard deviations. Correlations do not affect these weights. |
| `min_variance(cov, cap=1.0)` | Fully invested, long only. Move weight between the highest and lowest feasible marginal risks until no profitable variance reduction remains within tolerance. Each cap must be between 1/N and 1. |
| `risk_budget(cov, budget)` | Normalize strictly positive budget ratios, solve for matching risk shares by cyclical coordinate descent. |
| `risk_parity(cov)` | Equal risk budgets. For diagonal covariance this gives inverse volatility weights. |
| `allocate(prices, method="risk_parity", shrinkage=0.1, cap=1.0)` | At least three rows. Use all supplied history. Methods are `equal`, `inverse_volatility`, `min_variance`, `risk_parity`. Only minimum variance accepts a custom cap. |

A covariance matrix must be symmetric and positive semidefinite. The original minimum-variance and risk-budget functions above require positive variances. A flat asset can represent stale data. Review it before dropping the column or modeling cash separately. Singular matrices can prevent convergence. Try increasing shrinkage on training data. Minimum variance stops after 10,000 transfers, risk budgeting after 2,000 sweeps. They raise `ValueError` on failure. Use these solvers on modest universes. Estimation takes O(TN²), covariance validation O(N³) and each risk-budget sweep O(N²).

## Compare portfolios on the same dates

Run `python3 -m examples.allocation_lab` from the checkout. The [lab](../examples/allocation_lab.py) generates four correlated assets and changes their common volatility. It runs three estimators and seven methods on the same five rolling test windows. See the [implementation](../apthq/allocation.py) and [tests](../tests/test_allocation.py). Everything runs with the Python 3.9 standard library.

```python
from apthq.allocation import (
    allocation_report,
    black_litterman,
    compare_allocations,
    estimate_covariance,
    fit_pca,
    hrp,
    optimize_portfolio,
    project_pca,
)
from apthq.portfolio import asset_returns
from examples.allocation_lab import synthetic_prices

prices = synthetic_prices()
history = prices[:81]
train = asset_returns(history)
risk = estimate_covariance(train, estimator="oas")
cov = risk["covariance"]
print(risk["rank"], risk["condition_number"], risk["shrinkage"])
print(hrp(cov)["order"])
fit = fit_pca(train, components=2)
print(project_pca(fit, asset_returns(prices[80:82])))

current = [0.3, 0.2, 0.3, 0.2]
solution = optimize_portfolio(cov, current=current, cost_bps=3, risk_aversion=10, cap=0.4)
assert solution["converged"] and solution["constraint_violation"] < 1e-10
views = {"p": [[1, -1, 0, 0]], "q": [0.0002], "omega": [[0.00001]]}
prior = [0.0001] * 4
print(black_litterman(cov, prior, **views)["posterior"])
print(allocation_report(history, "black_litterman", "oas", views=views)["weights"])

results = compare_allocations(
    prices,
    train=80,
    test=20,
    estimator="oas",
    components=2,
    views=views,
    cost_bps=3,
    risk_aversion=10,
    options={"lag": 1, "fee_bps": 2, "slippage_bps": 1},
)
assert len(results["folds"]) == 5
for name, row in results["methods"].items():
    print(
        name,
        row["risk_rmse"],
        row["mean_concentration"],
        row["stats"]["turnover"],
        row["stats"]["total_return"],
    )
```

In this seeded run, equal weights under OAS have a risk RMSE of about 0.00234 per interval, turnover of 2.63 and net return of −0.76%. Minimum variance has a lower error of 0.00165 and higher turnover of 3.12. The turnover penalty reduces trading here and changes realized risk. These numbers depend on the synthetic path and execution assumptions.

### Covariance and conditioning

`estimate_covariance(returns, estimator="fixed", shrinkage=0.1, decay=0.94)` consumes T × N **return** rows. `allocation_report(prices, method="risk_parity", ...)` consumes **prices** and computes returns first. Both expose `covariance`, `nobs`, `nassets`, `effective_nobs`, `estimator`, `shrinkage` and `target`. All three estimators center each column and assume complete aligned data.

| Estimator | How the matrix is formed |
|---|---|
| `fixed` | Let S be the sample covariance with divisor T−1. Supply λ in [0, 1] to form (1−λ)S + λ diag(S). Zero recovers S. |
| `oas` | Shrink S toward tr(S)I/N. Use [Chen et al., equation 23](https://arxiv.org/pdf/0907.4698#page=8) with ν = T−1 degrees of freedom after estimating the mean. For A = tr(S²), B = tr(S)², use λ = min(1, ((1−2/N)A + B) / ((ν+1−2/N)(A−B/N))). Use λ = 1 if the denominator vanishes. The Gaussian independent-sample motivation can break down in financial time series. |
| `ew` | Normalize `decay` raised to the age of each observation, newest age zero. Compute the weighted mean and divide the weighted covariance by 1−Σw². Effective sample size is 1/Σw². Decay must lie in (0, 1], with 1 giving S. See the [weighted covariance correction](https://pandas.pydata.org/docs/user_guide/window.html#exponentially-weighted-window). |

Only `fixed` uses the supplied shrinkage strength. `ew` applies no shrinkage. Review flat or stale columns before using OAS, since a positive identity target can assign variance to an otherwise flat column.

Read `rank` alongside `condition_number`. A scaled cyclic Jacobi eigensolver runs at most 64 sweeps and records `eigen_sweeps`. The rank counts eigenvalues whose magnitude exceeds 10⁻¹² times the largest magnitude. `psd` checks the smallest eigenvalue against the negative of that tolerance. For a positive definite matrix, the [2-norm condition number](https://numpy.org/doc/stable/reference/generated/numpy.linalg.cond.html) is the largest eigenvalue divided by the smallest. It is `None` at numerical singularity. For example, 10⁻¹⁰ I has condition number 1 despite its tiny determinant. Compare raw and regularized results by calling `fixed` with zero shrinkage first.

### Decisions and diagnostics

`allocation_report` includes `weights`, `predicted_risk` per interval, `risk_contributions`, `concentration` and solver diagnostics. `violations` separates the absolute budget error, negative weight and cap excess. `constraint_violation` is the largest of these three errors. Check `converged` before use. `iterations` counts transfers, coordinate sweeps or HRP merges. The residual measures the scaled feasible derivative gap for quadratic optimizers or the risk-budget equation error for parity. An exhausted solver can return a feasible iterate with `converged=False`. The comparison rejects that fold.

- `equal`, `inverse_volatility`, `min_variance` and `risk_parity` provide the earlier baselines. Parity uses equal risk budgets. The report accepts `cap` in [1/N, 1] for minimum variance, PCA, cost-aware and Black–Litterman allocations. All comparison methods use cap 1.
- `cost_aware` calls `optimize_portfolio(cov, expected=None, current=None, risk_aversion=1, cost_bps=0, cap=1, max_iter=10000, tol=1e-10)`. It minimizes γwᵀΣw/2 − μᵀw + (cost_bps/10000) Σ|w−current| over fully invested long-only weights. Use one common period for expected returns and covariance. The defaults assume zero expected returns and cash. Transfers preserve feasibility and stop at the next holding level, cap, zero or line minimum. A symmetric fee from cash is constant for all fully invested choices. A current portfolio gives the penalty room to change the decision. See [transaction costs in optimization](https://www.cvxportfolio.com/en/stable/costs.html).
- `hrp(cov)` computes Dᵢⱼ = √((1−ρᵢⱼ)/2) and applies single linkage to Euclidean distances between rows of D. Exact ties use lexicographic leaf indices, so preserve column order. Inspect `order` and `merges`. Recursively bisect ordered leaves, then split capital inversely to the variance of each half's inverse-variance portfolio. Two zero-risk halves split equally. See [López de Prado](https://papers.ssrn.com/sol3/Delivery.cfm?abstractid=2708678) and the [profile distance definition](https://link.springer.com/article/10.1007/s00181-026-02900-x).
- `fit_pca(train_returns, components=1)` uses centered, unscaled sample covariance. `project_pca(model, returns)` subtracts the training mean and uses frozen axes. The largest absolute loading is made positive. Equal eigenvalues allow multiple valid bases. Inspect `explained_variance_ratio` and `residual_variance`. The `pca` allocation uses the selected covariance estimator for each training window, keeps the leading eigenpairs and restores the omitted diagonal variance before minimizing variance. Its risk forecast uses `pca.factor_covariance`. See [PCA centering and variance](https://scikit-learn.org/stable/modules/generated/sklearn.decomposition.PCA.html).
- `black_litterman(cov, prior, p=None, q=None, omega=None, tau=0.05)` accepts N prior excess returns π, K × N view rows P, K return targets Q, a K × K positive semidefinite view-error covariance Ω and positive τ. Use the same horizon for all quantities. In the example, asset 0 is expected to outperform asset 1 by two basis points. The posterior is π + τΣPᵀ(PτΣPᵀ + Ω)⁻¹(Q − Pπ). The code solves the scaled view system by Cholesky, so singular asset covariance is allowed. Remove redundant exact views if the system is singular. Ω defaults to the diagonal of PτΣPᵀ. τ then cancels, so the posterior mean does not depend on τ and only `mean_covariance` changes. Large Ω weakens a view. Omitting views returns the prior exactly. `mean_covariance` measures uncertainty of the estimated mean, and `predictive_covariance` adds Σ. See [Black–Litterman derivation](https://quantseminar.de/book/chapter5.html). The allocation uses the posterior mean and original Σ. Supply `views.prior` or `expected` to override the default equal-weight implied prior γΣ(1/N). Freeze any external views before testing.

### Common execution and limits

For fold k, fit on `train` returns starting at price index k × `test`. The decision is made at `train_end` and its first trade occurs at `start = train_end + lag`. The first example decision uses prices 0–80 and evaluates intervals 81→82 through 100→101. The next test starts at 101. Carry each target for `test` intervals. [Replay](research.en.md) trades back toward that target each interval subject to the same band, with a single continuous position history and optional liquidation at the very end. Only completed folds count. The penalty uses drifted holdings observable at decision time. Realized fees, slippage and impact come from `options` for every method. `cost_bps` affects the optimization only.

Read `methods[name].stats` for actual turnover, costs, drawdown and net performance. Each method's `folds` records target weights, net returns, turnover and predicted minus realized risk. Compare their `risk_rmse` and `risk_mae` on the per-interval scale. Realized risk is the sample standard deviation of gross returns on the weights actually held. `mean_concentration` averages Σw² of fold targets. `mean_weight_change` averages L1 target shifts across consecutive folds. Keep a separate final holdout if these comparisons guide method selection.

Allow 1–20 assets, up to 200,000 entries per input matrix, up to 20 views and 1–10 distinct methods. Training and testing each require at least two returns. Use 1–64 complete folds, with folds × train × N² ≤ 30 million. Total simulated asset intervals are capped at two million, including a conservative allowance for prefix replays when computing turnover penalties. These comparisons also draw on the local study notes `kaist/lect/docs/quant/05_portfolio_construction.md` about estimator risk and out-of-sample evaluation.

## Generate a target path

Each function returns T rows with zero weights during warm-up. Use only columns available at each decision. Selecting the most profitable pair on the full sample leaks future information.

- `allocation_path(prices, window=60, step=20, method="risk_parity", shrinkage=0.1, cap=1.0)` re-estimates on `window + 1` prices at indices `window, window + step, ...`. The target stays fixed between updates. A simulator that rebalances every bar may trade to restore that target as positions drift.
- `rotate(prices, window=20, top=1, skip=0, long_short=False)` ranks price relatives from `t-skip-window` to `t-skip`. Long only assigns unit gross across winners. Long/short assigns half to each side and requires at least `2 * top` assets. Ties share remaining slots and opposing exposures net out. Fully tied long/short scores produce zero exposure. Complexity is O(TN log N).
- `pair_trade(prices, window=20, entry=2.0, exit=0.5)` uses exactly two assets. Standardize log(A)−log(B) against the **preceding** window with sample standard deviation. At z ≥ entry, short A and buy B with 0.5 per leg. Reverse those signs at z ≤ −entry. Close on crossing the exit boundary toward the mean or on spread deviation ≤ 1e−12. A reversal requires a fresh bar. Prefix and suffix moments give O(T) runtime. A moving z-score offers no proof of cointegration. Account for both legs’ costs and short constraints.

## Translate a target to feasible weights

- `limit_weights(weights, gross=1.0, cap=1.0)` clips each magnitude then scales down to meet gross exposure Σ|wᵢ|. Clipping may change hedge ratios.
- `scale_to_risk(weights, cov, target, periods=1, gross=1.0, cap=1.0)` uses one common multiplier to preserve ratios. Use decimal `target` over the specified number of periods. Limits may bind before the target is reached. Zero estimated risk returns all cash.
- `rebalance(current, target, band=0.0, turnover_limit=2.0)` takes drifted current weights. If the largest absolute gap is within the band, do nothing. Otherwise move along the full vector until Σ|Δwᵢ| reaches the limit or the target is attained. It returns post-trade weights. Check hard constraints again if the starting point violates them. The separate `replay` band measures total absolute turnover.

## References

These independent implementations draw on the following online sources.

- [Markowitz, Portfolio Selection](https://doi.org/10.1111/j.1540-6261.1952.tb01525.x) motivates minimizing portfolio variance.
- [Ledoit and Wolf, Honey, I Shrunk the Sample Covariance Matrix](https://ledoit.net/honey.pdf) discusses estimation noise. This toolkit uses a user-set diagonal shrinkage strength.
- [Griveau-Billion, Richard and Roncalli](https://arxiv.org/abs/1311.4057) develop coordinate descent for risk parity.
- [Jegadeesh and Titman](https://doi.org/10.1111/j.1540-6261.1993.tb04702.x) study relative momentum. The lookback and holding conventions here are configurable simplifications.
- [Gatev, Goetzmann and Rouwenhorst](https://www.nber.org/papers/w7032) motivate relative-value trading. Here the caller selects the pair and the signal uses a rolling log ratio.

## Check order sensitivity, forecast costs and tail losses

```python
from apthq.allocation import allocation_report, compare_allocations, cvar_check, hrp_sensitivity
from apthq.portfolio import rebalance
from examples.allocation_lab import synthetic_prices

cov = [[1, 0.8, 0.1], [0.8, 1, 0.2], [0.1, 0.2, 1]]
check = hrp_sensitivity(cov)
assert check["midpoint"]["max_l1"] > 0.32
assert check["tree"]["max_l1"] < 1e-12

prices = synthetic_prices()
prior_weights = [0.3, 0.2, 0.3, 0.2]
views = {"p": [[1, -1, 0, 0]], "q": [0.0003]}
penalties = {"buy_cost_bps": 1, "sell_cost_bps": 2, "impact_bps": [1, 2, 3, 4]}
fit = allocation_report(
    prices[:81],
    "bl_cost_aware",
    current=prior_weights,
    risk_aversion=10,
    views=views,
    optimizer_costs=penalties,
)
assert fit["converged"]
partial = rebalance(prior_weights, fit["weights"], turnover_limit=fit["turnover"] / 2)
print(partial)
run = compare_allocations(
    prices,
    80,
    20,
    methods=["equal", "hrp", "hrp_tree", "black_litterman", "bl_cost_aware"],
    views=views,
    optimizer_costs=penalties,
    risk_aversion=10,
    options={
        "lag": 1,
        "buy_fee_bps": 1,
        "sell_fee_bps": 2,
        "impact_bps_at_adv": [1, 2, 3, 4],
        "adv": 1.0,
    },
)
for name, report in run["methods"].items():
    print(name, report["stats"]["turnover"], report["stats"]["total_return"])
tail = cvar_check([-0.30, -0.20, -0.20, -0.10] + [0.01] * 76)
assert tail["tail_mass"] == 4 and abs(tail["minimum"] - 0.2) < 1e-12
```

### Restore asset names after permuting inputs

`hrp(cov, split="midpoint")` keeps the original convention. Even without ties, reversing the orientation of a subtree changes which assets lie on either side of a midpoint cut. `split="tree"` recurses on actual children. Use `hrp_tree` in portfolio comparisons. This alternative still depends on tie resolution when multiple merges have equal distance.

For the example, midpoint splitting in ABC order gives (0.375, 0.3125, 0.3125). In CAB order, restoring ABC labels gives (0.2632, 0.2632, 0.4737). [The regression tests](../tests/test_policies.py) check the following results.

| Method | Largest L1 shift from original | Predicted risk range | Turnover range from equal weights |
|---|---:|---:|---:|
| Midpoint | 0.3224 | 0.7406–0.7655 | 0.0430–0.2807 |
| Tree children | 0 | 0.7406 | 0.2807 |
| Equal weights | 0 | 0.7601 | 0 |

`hrp_sensitivity(cov, current=None, permutations=None)` reorders rows and columns together and restores labels before measuring L1 shifts. Risk is √(wᵀΣw) on the original covariance, and turnover is Σ|w−current|. The default current portfolio is equal weights. The test covers every order through six assets and cyclic rotations plus reversal for larger panels. Supply up to 720 permutations of zero-based indices to override the sample. The original order is always included. Distinct orders × N³ must be at most one million.

### Combine views and trading frictions

`bl_cost_aware` uses the Black–Litterman posterior as μ in the cost-aware optimization. `current` means the marked weights immediately before trading. With a delay, the planner can only observe holdings at decision time. The replay uses the actual drifted holdings at execution. No views retain the prior. Zero penalties recover the plain posterior allocation. Larger penalties can leave feasible current positions unchanged.

`equivalent` in `compare_allocations` lists groups of methods whose weights agree within 1e-6 in every fold. Under the defaults `black_litterman` without views equals `equal`, and `cost_aware` without expected returns or penalties equals `min_variance`, so the value is `[["equal", "black_litterman"], ["min_variance", "cost_aware"]]`. Count a group as one result, and supply `views` or `cost_bps` to separate them.

For d = w − current, minimize γwᵀΣw/2 − μᵀw + Σ[bᵢ max(dᵢ,0) + sᵢ max(−dᵢ,0) + kᵢ |dᵢ|^1.5]. Set `buy_cost_bps`, `sell_cost_bps` and `impact_bps` directly on `optimize_portfolio` or inside `optimizer_costs` on report and comparison calls. Each accepts a nonnegative scalar or per-asset vector, divided by 10,000. Missing side rates use `cost_bps`. Impact defaults to zero. The solver uses one-sided derivatives and bisects the monotone directional derivative for nonlinear costs. A [two-asset grid check](../tests/test_policies.py) independently evaluates the objective.

The impact coefficient is per unit portfolio weight. To match [replay's square-root stress](costs.en.md) at a given equity use k in bps = impact_bps_at_adv × √(equity / ADV) in matching capital units. A fixed coefficient is approximate as equity changes. The optimizer's `estimated_cost` decomposes into `linear_cost` and `impact_cost`. Actual replay costs come from `options` and are debited once. The partial adjustment above moves halfway toward the target under a turnover limit. This heuristic assumes fills at a common fraction and does not predict queue execution.

### Check the tail sample

`cvar_check(changes, confidence=0.95, eta=None)` minimizes η + Σ max(loss − η, 0) / (T(1−α)) for losses equal to negative interval returns. A sample α-quantile minimizes this [Rockafellar–Uryasev objective](https://sites.math.washington.edu/~rtr/papers/rtr179-CVaR1.pdf). The result compares the minimum with `tail_risk` including fractional boundary mass. A supplied η evaluates a separate candidate. Each OOS comparison includes `cvar_validation` on net returns. Eighty observations at 95% leave only four observations of tail mass. `short_tail` flags mass below ten as a descriptive warning. This calculation evaluates a fixed return path and cannot establish how accurate a tail estimate will be on new data.
