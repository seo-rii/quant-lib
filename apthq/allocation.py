"""Small-universe risk estimates, allocation diagnostics and chronological tests.

Original implementation. Method references in docs/portfolio.en.md include
Chen et al. https://arxiv.org/abs/0907.4698 (23), López de Prado
https://papers.ssrn.com/sol3/Delivery.cfm?abstractid=2708678 and the
Black-Litterman update https://quantseminar.de/book/chapter5.html.
"""

import math
from statistics import stdev

from .backtest import replay
from .portfolio import (
    _pf_average,
    _pf_budget,
    _pf_count,
    _pf_cov,
    _pf_dot,
    _pf_float,
    _pf_matrix,
    _pf_minimum,
    _pf_returns,
    _pf_unit,
    _pf_vector,
    covariance,
    inverse_volatility,
)


def _al_matrix(values, minimum=1, rows=200000, positive=False):
    if (
        not isinstance(values, (list, tuple))
        or not minimum <= len(values) <= rows
        or not isinstance(values[0], (list, tuple))
        or not 1 <= len(values[0]) <= 20
        or len(values) * len(values[0]) > 200000
    ):
        raise ValueError("check row count, 1..20 columns and at most 200000 entries")
    return _pf_matrix(values, minimum, positive)


def _al_cov(values, positive=False):
    return _pf_cov(_al_matrix(values, rows=20), positive)


def _al_eigen(a):
    """Cyclic Jacobi rotations, using a relative threshold and orthogonal columns."""
    n = len(a)
    scale = max(abs(x) for row in a for x in row) or 1.0
    m = [[x / scale for x in row] for row in a]
    v = [[float(i == j) for j in range(n)] for i in range(n)]
    for sweep in range(65):
        off = max((abs(m[i][j]) for i in range(n) for j in range(i)), default=0.0)
        if off <= 1e-14:
            break
        if sweep == 64:
            raise ValueError("Jacobi eigensolver did not converge")
        for i in range(n):
            for j in range(i):
                cross = m[i][j]
                if abs(cross) <= 1e-15:
                    continue
                ratio = (m[j][j] - m[i][i]) / (2 * cross)
                t = math.copysign(1.0, ratio) / (abs(ratio) + math.hypot(1, ratio))
                c = 1 / math.hypot(1, t)
                s = t * c
                m[i][i] -= t * cross
                m[j][j] += t * cross
                m[i][j] = m[j][i] = 0.0
                for k in range(n):
                    if k != i and k != j:
                        x, y = m[k][i], m[k][j]
                        m[k][i] = m[i][k] = c * x - s * y
                        m[k][j] = m[j][k] = s * x + c * y
                    x, y = v[k][i], v[k][j]
                    v[k][i], v[k][j] = c * x - s * y, s * x + c * y
    order = sorted(range(n), key=lambda k: -m[k][k])
    values = [_pf_float(m[i][i] * scale) for i in order]
    vectors = []
    for i in order:
        axis = [row[i] for row in v]
        sign = math.copysign(1, max(axis, key=abs))
        vectors.append([x * sign for x in axis])
    return values, vectors, sweep


def _al_spectrum(values, sweeps):
    cutoff = max(map(abs, values)) * 1e-12
    rank = sum(abs(x) > cutoff for x in values)
    return {
        "rank": rank,
        "rank_tolerance": cutoff,
        "psd": values[-1] >= -cutoff,
        "min_eigenvalue": values[-1],
        "max_eigenvalue": values[0],
        "condition_number": values[0] / values[-1] if values[-1] > cutoff else None,
        "condition_norm": "2",
        "condition_method": "symmetric eigenvalue ratio via scaled cyclic Jacobi",
        "eigen_sweeps": sweeps,
    }


def _al_ew(data, decay):
    # Normalize finite-history weights and debias the centered second moment.
    mass = _pf_unit([decay**t for t in reversed(range(len(data)))])
    square = _pf_dot(mass, mass)
    if 1 - square < 1e-14:
        raise ValueError("EW decay leaves too little effective history")
    centered = []
    for column in zip(*data):
        mean = _pf_average(column, mass)
        centered.append(
            [(x - mean) * math.sqrt(w / (1 - square)) for x, w in zip(column, mass)]
        )
    return [[_pf_float(_pf_dot(x, y)) for y in centered] for x in centered], 1 / square


def _al_oas(sample, dof):
    # Equation (23) on the demeaned sample's T-1 independent Gaussian contrasts.
    n = len(sample)
    scale = max(row[i] for i, row in enumerate(sample)) or 1.0
    trace = math.fsum(row[i] / scale for i, row in enumerate(sample))
    frob2 = math.fsum((x / scale) ** 2 for row in sample for x in row)
    denominator = (dof + 1 - 2 / n) * (frob2 - trace * trace / n)
    strength = (
        1.0
        if denominator <= 0
        else min(1.0, ((1 - 2 / n) * frob2 + trace * trace) / denominator)
    )
    level = scale * (trace / n)
    return [
        [(1 - strength) * x + (strength * level if i == j else 0.0) for j, x in enumerate(row)]
        for i, row in enumerate(sample)
    ], strength


def estimate_covariance(returns, estimator="fixed", shrinkage=0.1, decay=0.94):
    """Estimate period covariance from time-major returns, including spectral diagnostics."""
    data = _al_matrix(returns, 2)
    strength, decay = _pf_float(shrinkage), _pf_float(decay)
    if not 0 <= strength <= 1 or not 0 < decay <= 1:
        raise ValueError("need shrinkage in [0,1] and decay in (0,1]")
    nobs = len(data)
    effective = float(nobs)
    if estimator == "fixed":
        cov = covariance(data, strength)
        target = "sample_diagonal"
    elif estimator == "oas":
        cov, strength = _al_oas(covariance(data, 0), nobs - 1)
        target = "scaled_identity"
    elif estimator == "ew":
        cov, effective = _al_ew(data, decay)
        strength, target = 0.0, "none"
    else:
        raise ValueError("unknown covariance estimator")
    values, _, sweeps = _al_eigen(cov)
    info = _al_spectrum(values, sweeps)
    if not info["psd"]:
        raise ValueError("estimated covariance failed spectral PSD check")
    return {
        "covariance": cov,
        "nobs": nobs,
        "nassets": len(cov),
        "effective_nobs": effective,
        "estimator": estimator,
        "shrinkage": strength,
        "target": target,
        "decay": decay if estimator == "ew" else None,
        **info,
    }


def _al_solution(w, cap=1.0, iterations=0, residual=0.0, converged=True):
    constraints = {
        "budget": abs(math.fsum(w) - 1),
        "lower": max(0.0, -min(w)),
        "upper": max(0.0, max(w) - cap),
    }
    return {
        "weights": w,
        "cap": cap,
        "converged": converged,
        "iterations": iterations,
        "residual": residual,
        "violations": constraints,
        "constraint_violation": max(constraints.values()),
        "concentration": _pf_dot(w, w),
    }


def optimize_portfolio(
    cov,
    expected=None,
    current=None,
    risk_aversion=1.0,
    cost_bps=0.0,
    cap=1.0,
    max_iter=10000,
    tol=1e-10,
):
    """Minimize gamma/2 variance - expected return + linear cost on absolute trades."""
    a, _ = _al_cov(cov)
    n = len(a)
    mu = [0.0] * n if expected is None else _pf_vector(expected, n)
    holdings = [0.0] * n if current is None else _pf_vector(current, n)
    cap, gamma, rate, tol = map(_pf_float, (cap, risk_aversion, cost_bps, tol))
    if min(holdings) < 0 or not 1 / n <= cap <= 1:
        raise ValueError("need nonnegative current weights and cap in [1/N, 1]")
    if gamma <= 0 or rate < 0 or not 0 < tol < 1 or _pf_count(max_iter) > 10000:
        raise ValueError("check risk aversion, cost, tolerance or iteration limit")
    w, iters, gap, ok = _pf_minimum(a, cap, mu, holdings, gamma, rate / 10000, max_iter, tol)
    turnover = math.fsum(abs(x - y) for x, y in zip(w, holdings))
    charge = _pf_float(turnover * (rate / 10000))
    variance = _pf_dot(w, [_pf_dot(row, w) for row in a])
    reward = _pf_dot(mu, w)
    return {
        **_al_solution(w, cap, iters, gap, ok),
        "objective": _pf_float(gamma / 2 * variance - reward + charge),
        "expected_return": reward,
        "variance": max(0.0, variance),
        "turnover": turnover,
        "estimated_cost": charge,
        "risk_aversion": gamma,
        "cost_bps": rate,
    }


def _al_cluster_variance(a, group):
    # Inverse-variance weights within a cluster. Scale first for tiny variances.
    low = min(a[i][i] for i in group)
    w = _pf_unit([low / a[i][i] for i in group])
    value = math.fsum(x * y * a[i][j] for i, x in zip(group, w) for j, y in zip(group, w))
    return max(0.0, value)


def hrp(cov):
    """Profile-distance single linkage, deterministic ordering and recursive bisection."""
    a, vol = _al_cov(cov, positive=True)
    n = len(a)
    d = [
        [
            math.sqrt(max(0.0, (1 - x / (vol[i] * vol[j])) / 2)) if i != j else 0.0
            for j, x in enumerate(row)
        ]
        for i, row in enumerate(a)
    ]
    distance = [[math.dist(x, y) for y in d] for x in d]
    groups = [(i,) for i in range(n)]
    merges = []
    while len(groups) > 1:
        dist, left, right = min(
            (min(distance[i][j] for i in g for j in h), g, h)
            for k, g in enumerate(groups)
            for h in groups[k + 1 :]
        )
        groups.remove(left)
        groups.remove(right)
        groups.append(left + right)
        groups.sort()
        merges.append({"left": list(left), "right": list(right), "distance": dist})
    order = groups[0]
    weights = [1.0] * n
    pending = [order]
    while pending:
        group = pending.pop()
        if len(group) < 2:
            continue
        half = len(group) // 2
        left, right = group[:half], group[half:]
        x = _al_cluster_variance(a, left)
        y = _al_cluster_variance(a, right)
        scale = max(x, y)
        alpha = (y / scale) / (x / scale + y / scale) if scale else 0.5
        for i in left:
            weights[i] *= alpha
        for i in right:
            weights[i] *= 1 - alpha
        pending.extend([left, right])
    return {
        **_al_solution(weights, iterations=len(merges)),
        "order": list(order),
        "merges": merges,
        "linkage": "single",
        "distance": "euclidean_correlation_profiles",
    }


def _al_pca(cov, components):
    n = len(cov)
    if _pf_count(components) > n:
        raise ValueError("components must be in 1..N")
    values, vectors, sweeps = _al_eigen(cov)
    total = math.fsum(max(x, 0) for x in values)
    selected = [max(0, x) for x in values[:components]]
    axes = vectors[:components]
    # Preserve individual variances. Discard the omitted components' cross terms.
    factors = [
        [math.fsum(lam * v[i] * v[j] for lam, v in zip(selected, axes)) for j in range(n)]
        for i in range(n)
    ]
    residual = [max(0.0, cov[i][i] - row[i]) for i, row in enumerate(factors)]
    for i in range(n):
        factors[i][i] = cov[i][i]
        for j in range(i):
            factors[i][j] = factors[j][i]
    return {
        "components": axes,
        "eigenvalues": selected,
        "explained_variance_ratio": [x / total if total else 0.0 for x in selected],
        "residual_variance": residual,
        "factor_covariance": factors,
        **_al_spectrum(values, sweeps),
    }


def fit_pca(returns, components=1):
    """Fit centered, unstandardized return PCA using only the supplied training rows."""
    data = _al_matrix(returns, 2)
    return {
        "nobs": len(data),
        "nassets": len(data[0]),
        "mean": [_pf_average(col) for col in zip(*data)],
        **_al_pca(covariance(data, 0), components),
    }


def project_pca(model, returns):
    """Apply stored training means and axes to fresh observations without refitting."""
    if not isinstance(model, dict):
        raise ValueError("need a fitted PCA model")
    axes = _al_matrix(model.get("components"), rows=20)
    n = len(axes[0])
    center = _pf_vector(model.get("mean"), n)
    data = _al_matrix(returns)
    if len(axes) > n or len(data[0]) != n or model.get("nassets") != n:
        raise ValueError("inconsistent PCA dimensions")
    result = []
    for row in data:
        z = [x - y for x, y in zip(row, center)]
        result.append([_pf_float(_pf_dot(axis, z)) for axis in axes])
    return result


def _al_cholesky(a):
    # Diagonal equilibration makes the pivot test independent of view units.
    n = len(a)
    scale = [math.sqrt(max(0, row[i])) for i, row in enumerate(a)]
    if not min(scale):
        raise ValueError("zero uncertainty in view system")
    lower = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i + 1):
            z = _pf_float(a[i][j] / scale[i] / scale[j] - _pf_dot(lower[i], lower[j]))
            if i == j:
                if z <= 1e-12:
                    raise ValueError(
                        "singular view system, remove redundant views or raise Omega"
                    )
                lower[i][j] = math.sqrt(z)
            else:
                lower[i][j] = z / lower[j][j]
    return lower, scale


def _al_solve(factor, rhs):
    lower, scale = factor
    n = len(rhs)
    y = [0.0] * n
    for i, row in enumerate(lower):
        y[i] = (rhs[i] / scale[i] - _pf_dot(row, y)) / row[i]
    for i in reversed(range(n)):
        rest = math.fsum(lower[j][i] * y[j] for j in range(i + 1, n))
        y[i] = (y[i] - rest) / lower[i][i]
    return [_pf_float(x / s) for x, s in zip(y, scale)]


def _al_missing(value):
    return value is None or isinstance(value, (list, tuple)) and not value


def black_litterman(cov, prior, p=None, q=None, omega=None, tau=0.05):
    """Blend excess-return views with prior means by solving only in view space."""
    a, _ = _al_cov(cov)
    n = len(a)
    mu = _pf_vector(prior, n)
    tau = _pf_float(tau)
    if tau <= 0:
        raise ValueError("tau must be positive")
    base = [[_pf_float(tau * x) for x in row] for row in a]
    if _al_missing(p):
        if not _al_missing(q) or not _al_missing(omega):
            raise ValueError("q or omega supplied without views")
        picks, goals, noise = [], [], []
        posterior, uncertainty = mu.copy(), base
    else:
        picks = _al_matrix(p, rows=20)
        m = len(picks)
        if len(picks[0]) != n or any(not any(row) for row in picks):
            raise ValueError("each nonzero view must have one coefficient per asset")
        goals = _pf_vector(q, m)
        cross = [[_pf_dot(row, view) for view in picks] for row in base]
        system = [[_pf_dot(view, column) for column in zip(*cross)] for view in picks]
        if omega is None:
            noise = [
                [x if i == j else 0.0 for j, x in enumerate(row)]
                for i, row in enumerate(system)
            ]
        else:
            noise, _ = _al_cov(omega)
            if len(noise) != m:
                raise ValueError("expected one omega row and column per view")
        factor = _al_cholesky([[x + y for x, y in zip(r, s)] for r, s in zip(system, noise)])
        gain = [_al_solve(factor, row) for row in cross]
        surprises = [x - _pf_dot(view, mu) for x, view in zip(goals, picks)]
        posterior = [_pf_float(x + _pf_dot(row, surprises)) for x, row in zip(mu, gain)]
        # Joseph form preserves small posterior variances under strong views.
        remain = [
            [float(i == j) - _pf_dot(row, col) for j, col in enumerate(zip(*picks))]
            for i, row in enumerate(gain)
        ]
        left = [[_pf_dot(row, col) for col in base] for row in remain]
        right = [[_pf_dot(row, col) for col in noise] for row in gain]
        uncertainty = [[0.0] * n for _ in range(n)]
        for i in range(n):
            for j in range(i + 1):
                value = _pf_dot(left[i], remain[j]) + _pf_dot(right[i], gain[j])
                uncertainty[i][j] = uncertainty[j][i] = _pf_float(value)
    predictive = [[_pf_float(x + y) for x, y in zip(r, s)] for r, s in zip(a, uncertainty)]
    return {
        "prior": mu,
        "p": picks,
        "q": goals,
        "omega": noise,
        "tau": tau,
        "posterior": posterior,
        "mean_covariance": uncertainty,
        "predictive_covariance": predictive,
        "nviews": len(picks),
        "solver": "scaled_cholesky" if picks else "prior",
    }


def _al_decide(
    estimate, method, cap, current, expected, cost_bps, risk_aversion, components, views
):
    a, n = estimate["covariance"], estimate["nassets"]
    cap, risk_aversion, cost_bps = map(_pf_float, (cap, risk_aversion, cost_bps))
    if not 1 / n <= cap <= 1 or risk_aversion <= 0 or cost_bps < 0:
        raise ValueError("check cap, risk aversion or cost")
    if cap != 1 and method not in ("min_variance", "pca", "cost_aware", "black_litterman"):
        raise ValueError("this method does not enforce an individual cap")
    if method == "equal":
        result = _al_solution([1 / n] * n)
    elif method == "inverse_volatility":
        result = _al_solution(inverse_volatility(a))
    elif method == "risk_parity":
        w, steps, residual, ok = _pf_budget(a, [1.0] * n)
        result = _al_solution(w, iterations=steps, residual=residual, converged=ok)
    elif method == "hrp":
        result = hrp(a)
    elif method == "cost_aware":
        result = optimize_portfolio(a, expected, current, risk_aversion, cost_bps, cap)
    elif method == "black_litterman":
        config = {} if views is None else views
        if not isinstance(config, dict) or set(config) - {"prior", "p", "q", "omega", "tau"}:
            raise ValueError("views must specify only prior, p, q, omega or tau")
        if expected is not None and "prior" in config:
            raise ValueError("use expected or views.prior, not both")
        prior = config.get("prior", expected)
        if prior is None:
            prior = [risk_aversion * math.fsum(row) / n for row in a]
        blend = black_litterman(
            a,
            prior,
            config.get("p"),
            config.get("q"),
            config.get("omega"),
            config.get("tau", 0.05),
        )
        result = optimize_portfolio(a, blend["posterior"], current, risk_aversion, 0.0, cap)
        result["views"] = blend
    elif method == "pca":
        model = _al_pca(a, components)
        a = model["factor_covariance"]
        result = optimize_portfolio(a, cap=cap)
        result["pca"] = model
    elif method == "min_variance":
        result = optimize_portfolio(a, cap=cap, tol=1e-11)
    else:
        raise ValueError("unknown allocation method")
    w = result["weights"]
    shares = [x * _pf_dot(row, w) for row, x in zip(a, w)]
    variance = math.fsum(shares)
    return {
        "method": method,
        "predicted_risk": math.sqrt(max(0.0, variance)),
        "risk_contributions": _pf_unit(shares) if variance > 0 else None,
        **result,
    }


def allocation_report(
    prices,
    method="risk_parity",
    estimator="fixed",
    shrinkage=0.1,
    decay=0.94,
    cap=1.0,
    current=None,
    expected=None,
    cost_bps=0.0,
    risk_aversion=1.0,
    components=1,
    views=None,
):
    """One fit on supplied historical prices with estimation and solver diagnostics."""
    data = _al_matrix(prices, 3, positive=True)
    estimate = estimate_covariance(_pf_returns(data), estimator, shrinkage, decay)
    if views is not None and method != "black_litterman":
        raise ValueError("views require black_litterman")
    if expected is not None and method not in ("cost_aware", "black_litterman"):
        raise ValueError("expected returns require cost_aware or black_litterman")
    if current is not None and method not in ("cost_aware", "black_litterman"):
        raise ValueError("current weights require cost_aware or black_litterman")
    if cost_bps != 0 and method != "cost_aware":
        raise ValueError("cost_bps is the cost_aware penalty")
    result = _al_decide(
        estimate, method, cap, current, expected, cost_bps, risk_aversion, components, views
    )
    return {**estimate, **result}


def _al_holdings(market, targets, last, settings):
    """Recover pre-trade holdings at decision time, never using prices in the delay."""
    n = len(market[0])
    if last <= 0:
        return [0.0] * n
    path = targets[:last]
    history = replay(market[: last + 1], path + [path[-1]], **{**settings, "liquidate": False})
    if not history["equity"][-1]:
        return [0.0] * n
    growth = 1 + history["returns"][-1]
    return [
        w * (q / p) / growth
        for w, p, q in zip(history["weights"][-1], market[last - 1], market[last])
    ]


def _al_evaluate(market, path, records, test, settings):
    # One continuous replay, so boundary trades are charged on drifted holdings.
    track = replay(market, path + [path[-1]], **settings)
    realized = []
    for t, weights in enumerate(track["weights"]):
        gross = math.fsum(w * (q / p - 1) for w, p, q in zip(weights, market[t], market[t + 1]))
        realized.append(gross)
    for k, record in enumerate(records):
        start, end = k * test, (k + 1) * test
        risk = stdev(realized[start:end])
        before, after = track["equity"][start], track["equity"][end]
        record.update(
            realized_risk=risk,
            risk_error=record["predicted_risk"] - risk,
            net_return=after / before - 1 if before else None,
            turnover=math.fsum(track["turnover"][start:end]),
        )
    count = len(records)
    return {
        "stats": track["stats"],
        "risk_rmse": math.sqrt(math.fsum(r["risk_error"] ** 2 for r in records) / count),
        "risk_mae": math.fsum(abs(r["risk_error"]) for r in records) / count,
        "mean_concentration": math.fsum(r["concentration"] for r in records) / count,
        "mean_weight_change": math.fsum(
            math.fsum(abs(x - y) for x, y in zip(a["weights"], b["weights"]))
            for a, b in zip(records, records[1:])
        )
        / (count - 1)
        if count > 1
        else None,
        "max_constraint_violation": max(r["constraint_violation"] for r in records),
        "folds": records,
    }


def compare_allocations(
    prices,
    train=60,
    test=20,
    methods=(
        "equal",
        "min_variance",
        "risk_parity",
        "hrp",
        "pca",
        "cost_aware",
        "black_litterman",
    ),
    estimator="fixed",
    shrinkage=0.1,
    decay=0.94,
    options=None,
    cost_bps=0.0,
    risk_aversion=1.0,
    components=1,
    views=None,
):
    """Compare net results and risk errors with common rolling windows, delay and costs."""
    data = _al_matrix(prices, 3, positive=True)
    n = len(data[0])
    _pf_count(train, 2)
    _pf_count(test, 2)
    if (
        not isinstance(methods, (list, tuple))
        or not 1 <= len(methods) <= 8
        or any(not isinstance(m, str) for m in methods)
        or len(set(methods)) != len(methods)
    ):
        raise ValueError("need 1..8 distinct methods")
    if views is not None and "black_litterman" not in methods:
        raise ValueError("views require black_litterman")
    if cost_bps != 0 and "cost_aware" not in methods:
        raise ValueError("cost_bps requires cost_aware")
    allowed = {
        "lag",
        "fee_bps",
        "slippage_bps",
        "impact_bps_at_adv",
        "adv",
        "buy_fee_bps",
        "sell_fee_bps",
        "borrow_bps",
        "band",
        "liquidate",
        "periods",
    }
    if options is not None and (not isinstance(options, dict) or set(options) - allowed):
        raise ValueError("unknown replay option")
    settings = dict(options or {})
    lag = _pf_count(settings.pop("lag", 1), 0)
    if type(settings.get("liquidate", True)) is not bool:
        raise ValueError("liquidate must be boolean")
    # Delay shifts the OOS start. All replay indices below refer to execution dates.
    settings.update(lag=0, long_only=True)
    start = train + lag
    folds = (len(data) - 1 - start) // test
    if not 1 <= folds <= 64 or folds * train * n * n > 30000000:
        raise ValueError("need 1..64 complete folds and folds * train * N² <= 30 million")
    passes = len(methods) + ((folds - 1) / 2 if cost_bps else 0)
    if passes * folds * test * n > 2000000:
        raise ValueError("more than two million asset intervals across replays")
    end = start + folds * test
    market = data[start : end + 1]
    paths = {key: [] for key in methods}
    details = {key: [] for key in methods}
    boundaries = []
    for k in range(folds):
        first = k * test
        cutoff = first + train
        estimate = estimate_covariance(
            _pf_returns(data[first : cutoff + 1]), estimator, shrinkage, decay
        )
        boundaries.append(
            {
                "train_start": first,
                "train_end": cutoff,
                "start": cutoff + lag,
                "end": cutoff + lag + test,
                **{key: value for key, value in estimate.items() if key != "covariance"},
            }
        )
        for name in methods:
            path = paths[name]
            current = None
            if name == "cost_aware" and cost_bps:
                current = _al_holdings(market, path, first - lag, settings)
            fit = _al_decide(
                estimate, name, 1.0, current, None, cost_bps, risk_aversion, components, views
            )
            if not fit["converged"] or fit["constraint_violation"] > 1e-10:
                raise ValueError(f"{name} failed in fold {k}, review estimator and inputs")
            path.extend([fit["weights"]] * test)
            keys = (
                "weights",
                "predicted_risk",
                "concentration",
                "constraint_violation",
                "converged",
                "iterations",
                "residual",
            )
            details[name].append({key: fit[key] for key in keys})
    return {
        "folds": boundaries,
        "train": train,
        "test": test,
        "lag": lag,
        "estimator": estimator,
        "options": dict(options or {}),
        "cost_bps": cost_bps,
        "risk_aversion": risk_aversion,
        "oos_start": start,
        "oos_end": end,
        "unused_bars": len(data) - 1 - end,
        "methods": {
            key: _al_evaluate(market, paths[key], details[key], test, settings)
            for key in methods
        },
    }
