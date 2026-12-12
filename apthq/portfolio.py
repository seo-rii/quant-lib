"""Multi-asset tools. Rows are observations in time order, columns are assets.

Original implementations. References consulted online
via public papers/abstracts during preparation (see docs/portfolio.en.md).
Portfolio selection: https://doi.org/10.1111/j.1540-6261.1952.tb01525.x
Shrinkage motivation: https://ledoit.net/honey.pdf
Risk budgeting: https://arxiv.org/abs/1311.4057
Relative momentum: https://doi.org/10.1111/j.1540-6261.1993.tb04702.x
Pairs: https://www.nber.org/papers/w7032
"""

import math

_PFVector = list[float]
_PFMatrix = list[_PFVector]


def _pf_float(x):
    if isinstance(x, bool) or not isinstance(x, (int, float)):
        raise ValueError("expected a finite number")
    try:
        x = float(x)
    except OverflowError as exc:
        raise ValueError("number too large") from exc
    if not math.isfinite(x):
        raise ValueError("non-finite number")
    return x


def _pf_count(x, minimum=1):
    if type(x) is not int or x < minimum:
        raise ValueError(f"expected an integer >= {minimum}")
    return x


def _pf_vector(values, size=None):
    if not isinstance(values, (tuple, list)) or not values:
        raise ValueError("expected a nonempty vector")
    if size is not None and len(values) != size:
        raise ValueError("inconsistent vector length")
    return [_pf_float(v) for v in values]


def _pf_matrix(rows, minimum=1, positive=False):
    if not isinstance(rows, (tuple, list)) or len(rows) < minimum:
        raise ValueError(f"expected at least {minimum} rows")
    first = _pf_vector(rows[0])
    result = [first] + [_pf_vector(row, len(first)) for row in rows[1:]]
    if positive and any(min(row) <= 0 for row in result):
        raise ValueError("prices must be positive")
    return result


def _pf_dot(a, b):
    return math.fsum(x * y for x, y in zip(a, b))


def _pf_unit(values):
    total = math.fsum(values)
    return [x / total for x in values]


def _pf_returns(data):
    return [
        [_pf_float(x / y - 1.0) for x, y in zip(data[t], data[t - 1])]
        for t in range(1, len(data))
    ]


def asset_returns(prices: _PFMatrix) -> _PFMatrix:
    """T x N positive prices -> (T-1) x N simple returns."""
    return _pf_returns(_pf_matrix(prices, 2, positive=True))


def _pf_average(column, mass=None):
    # Summing copies of a decimal and dividing back can create spurious variance.
    if all(x == column[0] for x in column):
        return column[0]
    return math.fsum(column) / len(column) if mass is None else _pf_dot(mass, column)


def covariance(returns: _PFMatrix, shrinkage: float = 0.1) -> _PFMatrix:
    """Sample covariance with fixed shrinkage towards the sample diagonal."""
    lam = _pf_float(shrinkage)
    if not 0 <= lam <= 1:
        raise ValueError("shrinkage must be in [0, 1]")
    data = _pf_matrix(returns, 2)
    columns = []
    for column in zip(*data):
        mean = _pf_average(column)
        columns.append([x - mean for x in column])
    n = len(columns)
    cov = [[0.0] * n for _ in range(n)]
    for i, left in enumerate(columns):
        for j in range(i + 1):
            value = _pf_float(_pf_dot(left, columns[j]) / (len(data) - 1))
            cov[i][j] = cov[j][i] = value if i == j else value * (1.0 - lam)
    return cov


def _pf_cov(cov, positive=False):
    """Check PSD with diagonal pivoting on the correlation scale."""
    a = _pf_matrix(cov)
    n = len(a)
    if len(a[0]) != n:
        raise ValueError("expected a square covariance matrix")
    vol = []
    for i, row in enumerate(a):
        if row[i] < 0 or (positive and row[i] == 0):
            raise ValueError("check variances or remove flat assets")
        vol.append(math.sqrt(row[i]))
    work = [[0.0] * n for _ in range(n)]
    for i, row in enumerate(a):
        for j in range(i + 1):
            if not math.isclose(row[j], a[j][i], rel_tol=1e-12):
                raise ValueError("covariance must be symmetric")
            denom = vol[i] * vol[j]
            if denom == 0 and row[j] != 0:
                raise ValueError("zero variance requires zero covariance")
            val = row[j] / denom if denom else 0.0
            if abs(val) > 1 + 1e-12:
                raise ValueError("invalid correlation")
            work[i][j] = work[j][i] = val

    indices = list(range(n))
    while indices:
        pivot = max(indices, key=lambda i: work[i][i])
        d = work[pivot][pivot]
        if d <= 1e-12:
            if any(abs(work[i][j]) > 1e-10 for i in indices for j in indices):
                raise ValueError("covariance must be positive semidefinite")
            break
        indices.remove(pivot)
        for i in indices:
            factor = work[i][pivot] / d
            for j in indices:
                work[i][j] -= factor * work[pivot][j]
    return a, vol


def _pf_variance_shares(weights, cov):
    a, _ = _pf_cov(cov)
    w = _pf_vector(weights, len(a))
    return [wi * _pf_dot(row, w) for wi, row in zip(w, a)]


def portfolio_risk(weights: _PFVector, cov: _PFMatrix, periods: int = 1) -> float:
    """Volatility scaled to the specified number of periods."""
    _pf_count(periods)
    variance = math.fsum(_pf_variance_shares(weights, cov))
    return math.sqrt(max(0.0, _pf_float(variance * periods)))


def risk_contributions(weights: _PFVector, cov: _PFMatrix) -> _PFVector:
    """Fractions w[i] * (cov @ w)[i] / variance. Hedges can be negative."""
    parts = _pf_variance_shares(weights, cov)
    if math.fsum(parts) <= 0:
        raise ValueError("contributions undefined for zero variance")
    return _pf_unit(parts)


def inverse_volatility(cov: _PFMatrix) -> _PFVector:
    """Long-only inverse standard deviation weights."""
    _, vol = _pf_cov(cov, positive=True)
    return _pf_unit([1.0 / s for s in vol])


def min_variance(cov: _PFMatrix, cap: float = 1.0) -> _PFVector:
    """Minimize variance subject to sum(w)=1 and 0 <= w[i] <= cap.

    At an optimum no feasible pairwise transfer can lower the objective.
    Move from the largest removable marginal risk to the smallest addable
    marginal risk, minimizing exactly along that line segment.
    """
    a, _ = _pf_cov(cov, positive=True)
    n = len(a)
    cap = _pf_float(cap)
    if not 1.0 / n <= cap <= 1.0:
        raise ValueError("infeasible cap, expected 1/N <= cap <= 1")
    w, _, _, converged = _pf_minimum(a, cap, [0.0] * n, [0.0] * n, 1.0, 0.0, 10000, 1e-11)
    if not converged:
        raise ValueError("min_variance did not converge, try more shrinkage")
    return w


def _pf_impact(d, rate):
    return 1.5 * rate * math.copysign(math.sqrt(abs(d)), d)


def _pf_impact_step(limit, gap, curvature, donor, receiver, out_rate, in_rate):
    """Find the first zero of the monotone directional derivative before a kink."""
    old = _pf_impact(donor, out_rate) - _pf_impact(receiver, in_rate)

    def improvement(step):
        moving = _pf_impact(donor - step, out_rate) - _pf_impact(receiver + step, in_rate)
        return gap - curvature * step + (moving - old)

    if improvement(limit) >= 0:
        return limit
    lower, upper = 0.0, limit
    for _ in range(56):
        middle = (lower + upper) / 2
        if improvement(middle) > 0:
            lower = middle
        else:
            upper = middle
    return (lower + upper) / 2


def _pf_minimum(a, cap, expected, current, gamma, penalty, max_iter, tol, costs=None):
    """Pairwise descent with asymmetric linear and convex 3/2-power trading costs.

    At a holding kink, moving weight out uses the left derivative and moving
    weight in uses the right derivative. Stop each transfer at the next kink.
    """
    n = len(a)
    w = [1.0 / n] * n
    if cap == w[0]:
        return w, 0, 0.0, True
    buy, sell, impact = (
        costs if costs is not None else ([penalty] * n, [penalty] * n, [0.0] * n)
    )
    # A common linear buy charge from cash is constant on the unit simplex.
    if not any(current) and min(buy) == max(buy):
        buy = sell = [0.0] * n
    elif (
        (any(buy) or any(sell) or any(impact))
        and max(current) <= cap
        and math.fsum(current) == 1
    ):
        w = list(current)
    floor = min(expected)
    scale = (
        _pf_float(
            max(
                max(row[i] for i, row in enumerate(a)) * gamma,
                max(expected) - floor,
                max(buy),
                max(sell),
                max(impact),
            )
        )
        or 1.0
    )
    a = [[x * gamma / scale for x in row] for row in a]
    mu = [(x - floor) / scale for x in expected]
    buy = [x / scale for x in buy]
    sell = [x / scale for x in sell]
    impact = [x / scale for x in impact]
    for iteration in range(max_iter + 1):
        if iteration % n == 0 or iteration == max_iter:
            marginal = [_pf_dot(row, w) - m for row, m in zip(a, mu)]
        left, right = [], []
        for k, base in enumerate(marginal):
            delta = w[k] - current[k]
            grad = base + _pf_impact(delta, impact[k]) if impact[k] else base
            left.append(grad + (buy[k] if delta > 0 else -sell[k]))
            right.append(grad + (-sell[k] if delta < 0 else buy[k]))
        i = max((k for k in range(n) if w[k] > 0), key=left.__getitem__)
        j = min((k for k in range(n) if w[k] < cap), key=right.__getitem__, default=None)
        gap = 0.0 if j is None else max(0.0, left[i] - right[j])
        if gap <= tol or iteration == max_iter:
            return w, iteration, gap, gap <= tol
        lo = current[i] if (buy[i] or sell[i]) and current[i] < w[i] else 0.0
        hi = min(cap, current[j]) if (buy[j] or sell[j]) and current[j] > w[j] else cap
        curvature = a[i][i] + a[j][j] - 2 * a[i][j]
        step = min(w[i] - lo, hi - w[j])
        if impact[i] or impact[j]:
            step = _pf_impact_step(
                step,
                gap,
                max(0.0, curvature),
                w[i] - current[i],
                w[j] - current[j],
                impact[i],
                impact[j],
            )
        elif curvature > 0:
            step = min(step, gap / curvature)
        # Land exactly at the breakpoint so its next derivative is unambiguous.
        w[i] = lo if step == w[i] - lo else w[i] - step
        w[j] = hi if step == hi - w[j] else w[j] + step
        for k in range(n):
            marginal[k] += step * (a[k][j] - a[k][i])


def risk_budget(cov: _PFMatrix, budget: _PFVector) -> _PFVector:
    """Long-only weights with specified strictly positive risk-share ratios."""
    w, _, _, converged = _pf_budget(cov, budget)
    if not converged:
        raise ValueError("risk_budget did not converge, try more shrinkage")
    return w


def _pf_budget(cov, budget):
    a, vol = _pf_cov(cov, positive=True)
    n = len(a)
    b = _pf_vector(budget, n)
    if min(b) <= 0:
        raise ValueError("risk budgets must be positive")
    b = _pf_unit(b)
    if min(b) == 0:
        raise ValueError("risk budgets differ too much in scale")
    corr = [[x / (si * sj) for x, sj in zip(row, vol)] for row, si in zip(a, vol)]
    # Solve y_i (C y)_i = b_i with y_i = sigma_i * x_i, C = correlation.
    # The positive quadratic root is rationalized when cancellation is likely.
    y = [math.sqrt(bi) for bi in b]
    for _sweep in range(1, 2001):
        for i, row in enumerate(corr):
            v = _pf_dot(row, y) - row[i] * y[i]
            root = math.hypot(v, 2.0 * math.sqrt(b[i]))
            y[i] = 2.0 * b[i] / (root + v) if v > 0 else (root - v) / 2.0
        residual = max(abs(y[i] * _pf_dot(row, y) - b[i]) for i, row in enumerate(corr))
        if residual < 1e-10:
            break
    return _pf_unit([x / s for x, s in zip(y, vol)]), _sweep, residual, residual < 1e-10


def risk_parity(cov: _PFMatrix) -> _PFVector:
    """Equal risk contribution using cyclical coordinate descent."""
    if not isinstance(cov, (list, tuple)):
        raise ValueError("expected covariance matrix")
    return risk_budget(cov, [1.0] * len(cov))


def _pf_options(method, n, shrinkage, cap):
    if method not in ("equal", "inverse_volatility", "min_variance", "risk_parity"):
        raise ValueError("unknown allocation method")
    if not 0 <= _pf_float(shrinkage) <= 1:
        raise ValueError("shrinkage must be in [0, 1]")
    if not 1.0 / n <= _pf_float(cap) <= 1.0:
        raise ValueError("infeasible cap, expected 1/N <= cap <= 1")
    if method != "min_variance" and cap != 1.0:
        raise ValueError("cap is only supported by min_variance")


def _pf_allocate(data, method, shrinkage, cap):
    n = len(data[0])
    if method == "equal":
        return [1.0 / n] * n
    cov = covariance(_pf_returns(data), shrinkage)
    if method == "min_variance":
        return min_variance(cov, cap)
    if method == "inverse_volatility":
        return inverse_volatility(cov)
    return risk_parity(cov)


def allocate(
    prices: _PFMatrix,
    method: str = "risk_parity",
    shrinkage: float = 0.1,
    cap: float = 1.0,
) -> _PFVector:
    """One allocation based on all supplied observations. Pass history only."""
    data = _pf_matrix(prices, 3, positive=True)
    _pf_options(method, len(data[0]), shrinkage, cap)
    return _pf_allocate(data, method, shrinkage, cap)


def allocation_path(
    prices: _PFMatrix,
    window: int = 60,
    step: int = 20,
    method: str = "risk_parity",
    shrinkage: float = 0.1,
    cap: float = 1.0,
) -> _PFMatrix:
    """Re-estimate every step rows using window returns, carry targets between."""
    data = _pf_matrix(prices, positive=True)
    _pf_count(window, 2)
    _pf_count(step)
    n = len(data[0])
    _pf_options(method, n, shrinkage, cap)
    target = [0.0] * n
    path = []
    for t in range(len(data)):
        if t >= window and (t - window) % step == 0:
            target = _pf_allocate(data[t - window : t + 1], method, shrinkage, cap)
        path.append(target.copy())
    return path


def _pf_winners(scores, top, total):
    """Split the remaining slots equally among names tied at the boundary."""
    cutoff = sorted(scores, reverse=True)[top - 1]
    slots = top - sum(x > cutoff for x in scores)
    fraction = slots / scores.count(cutoff)
    unit = total / top
    return [unit if x > cutoff else unit * fraction if x == cutoff else 0.0 for x in scores]


def rotate(
    prices: _PFMatrix,
    window: int = 20,
    top: int = 1,
    skip: int = 0,
    long_short: bool = False,
) -> _PFMatrix:
    """Trailing momentum, optional skip, ties shared. Signals include bar t."""
    data = _pf_matrix(prices, positive=True)
    n = len(data[0])
    _pf_count(window)
    _pf_count(top)
    _pf_count(skip, 0)
    if type(long_short) is not bool or top * (2 if long_short else 1) > n:
        raise ValueError("check long_short and top relative to the number of assets")
    path = []
    for t in range(len(data)):
        if t < window + skip:
            path.append([0.0] * n)
            continue
        start, end = data[t - window - skip], data[t - skip]
        scores = [_pf_float(x / y) for x, y in zip(end, start)]
        w = _pf_winners(scores, top, 0.5 if long_short else 1.0)
        if long_short:
            shorts = _pf_winners([-x for x in scores], top, 0.5)
            w = [a - b for a, b in zip(w, shorts)]
        path.append(w)
    return path


def _pf_moments(count, mean, m2, x):
    updated = mean + (x - mean) / count
    return updated, m2 + (x - mean) * (x - updated)


def _pf_prior_zscores(values, window):
    # Join a suffix of the previous block and a prefix of the current block.
    # This avoids subtracting a large outlier's variance from a flat window.
    for start in range(window, len(values), window):
        suffix = []
        mean = m2 = 0.0
        for k in range(1, window + 1):
            mean, m2 = _pf_moments(k, mean, m2, values[start - k])
            suffix.append((mean, m2))
        prefix_mean = prefix_m2 = 0.0
        for k in range(min(window, len(values) - start)):
            value = values[start + k]
            mean, m2 = suffix.pop()
            delta = prefix_mean - mean
            mean += delta * k / window
            m2 += prefix_m2 + delta * delta * k * (window - k) / window
            sd = math.sqrt(max(m2, 0.0) / (window - 1))
            yield (value - mean) / sd if sd > 1e-12 else None
            prefix_mean, prefix_m2 = _pf_moments(k + 1, prefix_mean, prefix_m2, value)


def pair_trade(
    prices: _PFMatrix,
    window: int = 20,
    entry: float = 2.0,
    exit: float = 0.5,
) -> _PFMatrix:
    """Fade the log ratio against *previous* window observations, equal dollars."""
    data = _pf_matrix(prices, positive=True)
    _pf_count(window, 2)
    entry, exit = _pf_float(entry), _pf_float(exit)
    if len(data[0]) != 2 or not 0 <= exit < entry:
        raise ValueError("expected two assets and 0 <= exit < entry")
    spread = [math.log(a) - math.log(b) for a, b in data]
    path = [[0.0, 0.0] for _ in range(min(window, len(data)))]
    side = 0.0
    for z in _pf_prior_zscores(spread, window):
        if z is None:
            side = 0.0
        elif side == 0:
            if abs(z) >= entry:
                side = -math.copysign(1.0, z)
        elif side * z >= -exit:
            side = 0.0
        path.append([0.5 * side, -0.5 * side])
    return path


def limit_weights(
    weights: _PFVector,
    gross: float = 1.0,
    cap: float = 1.0,
) -> _PFVector:
    """Clip each absolute weight then shrink proportionally to a gross budget."""
    w = _pf_vector(weights)
    gross, cap = _pf_float(gross), _pf_float(cap)
    if min(gross, cap) < 0:
        raise ValueError("exposure limits must be non-negative")
    w = [max(-cap, min(cap, x)) for x in w]
    exposure = math.fsum(map(abs, w))
    return [x * (gross / exposure) for x in w] if exposure > gross else w


def scale_to_risk(
    weights: _PFVector,
    cov: _PFMatrix,
    target: float,
    periods: int = 1,
    gross: float = 1.0,
    cap: float = 1.0,
) -> _PFVector:
    """Scale the entire portfolio, preserving relative weights and hedge ratios."""
    target, gross, cap = _pf_float(target), _pf_float(gross), _pf_float(cap)
    if min(target, gross, cap) < 0:
        raise ValueError("target and limits must be non-negative")
    risk = portfolio_risk(weights, cov, periods)
    if risk == 0.0:
        return [0.0] * len(weights)
    size = min(
        target / risk, gross / math.fsum(map(abs, weights)), cap / max(map(abs, weights))
    )
    return [x * size for x in weights]


def rebalance(
    current: _PFVector,
    target: _PFVector,
    band: float = 0.0,
    turnover_limit: float = 2.0,
) -> _PFVector:
    """Move towards a target with a portfolio-wide no-trade band and L1 budget."""
    current = _pf_vector(current)
    target = _pf_vector(target, len(current))
    band, limit = _pf_float(band), _pf_float(turnover_limit)
    if min(band, limit) < 0:
        raise ValueError("band and turnover_limit must be non-negative")
    delta = [_pf_float(y - x) for x, y in zip(current, target)]
    if max(map(abs, delta)) <= band:
        return current
    fraction = min(1.0, limit / math.fsum(map(abs, delta)))
    return target if fraction == 1.0 else [x + fraction * d for x, d in zip(current, delta)]
