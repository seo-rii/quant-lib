"""Chronological event labels, frozen ridge fits and separate online moments.

Pre-event reading references supplied in the user's review: B1 ch. 6 pp. 285–287,
B4 §14.2.2, B5 §5.3. Local Quant ch. 3. Public documentation consulted online:
https://scikit-learn.org/stable/modules/generated/sklearn.model_selection.TimeSeriesSplit.html
https://scikit-learn.org/stable/common_pitfalls.html
https://scikit-learn.org/stable/modules/generated/sklearn.linear_model.Ridge.html
"""

import math
from bisect import bisect_left, bisect_right
from collections import namedtuple
from statistics import fmean

from .metrics import _numbers

RidgeState = namedtuple("RidgeState", "center scale coef intercept penalty nobs")
OnlineMoments = namedtuple("OnlineMoments", "count mean m2")


def _learn_clock(value):
    if type(value) is int or (type(value) is float and value.is_integer()):
        return int(value)
    raise ValueError("use finite integer clock ticks")


def _learn_events(times, label_start, label_end, label_available_at):
    n = len(times)
    if not 1 <= n <= 50000 or any(
        len(v) != n for v in (label_start, label_end, label_available_at)
    ):
        raise ValueError("need 1..50000 aligned decision and label times")
    events = []
    groups = []
    offsets = []
    for i, (t, s, e, a) in enumerate(zip(times, label_start, label_end, label_available_at)):
        t, s, e = _learn_clock(t), _learn_clock(s), _learn_clock(e)
        if a is not None:
            a = _learn_clock(a)
        if not t <= s <= e or (a is not None and e > a):
            raise ValueError("require decision <= label start <= end <= publication")
        if groups and t < groups[-1]:
            raise ValueError("decision times must be nondecreasing")
        if not groups or t != groups[-1]:
            groups.append(t)
            offsets.append(i)
        events.append((t, s, e, a))
    return events, groups, offsets + [n]


def _learn_count(k, lower=0):
    if type(k) is not int or not lower <= k <= 50000:
        raise ValueError("invalid split size")
    return k


def _learn_purge(events, groups, candidates, validation, fit_time, embargo):
    # Union of actual validation label intervals. Preserve gaps in the union.
    starts, ends = [], []
    for s, e in sorted((events[i][1], events[i][2]) for i in validation):
        if starts and ends[-1] >= s:
            ends[-1] = max(ends[-1], e)
        else:
            starts.append(s)
            ends.append(e)
    excluded = {"overlap": 0, "unavailable": 0, "embargo": 0}
    keep = []
    for i in candidates:
        t, s, e, a = events[i]
        j = bisect_right(starts, e) - 1
        if j >= 0 and ends[j] >= s:
            excluded["overlap"] += 1
            continue
        if a is None or a >= fit_time:
            excluded["unavailable"] += 1
            continue
        if embargo:
            previous = bisect_left(ends, t) - 1
            if (
                previous >= 0
                and bisect_left(groups, t) - bisect_right(groups, ends[previous]) < embargo
            ):
                excluded["embargo"] += 1
                continue
        keep.append(i)
    return {"fit_time": fit_time, "train": keep, "validation": validation, "excluded": excluded}


def purge_labels(
    times, label_start, label_end, label_available_at, validation, fit_time, embargo=0
):
    """Filter candidates before fit_time against closed validation label intervals.

    Validation contains zero-based row indices. Include all assets at their times.
    A later fit_time explicitly requests a retrospective split, unsuitable for live OOS.
    """
    events, groups, _ = _learn_events(times, label_start, label_end, label_available_at)
    fit_time = _learn_clock(fit_time)
    _learn_count(embargo)
    if not 1 <= len(validation) <= len(times) or any(
        type(i) is not int or not 0 <= i < len(times) for i in validation
    ):
        raise ValueError("invalid validation row indices")
    dates = {events[i][0] for i in validation}
    held = [i for i, row in enumerate(events) if row[0] in dates]
    candidates = [
        i for i, row in enumerate(events) if row[0] < fit_time and row[0] not in dates
    ]
    return _learn_purge(events, groups, candidates, held, fit_time, embargo)


def chronological_folds(
    times, label_start, label_end, label_available_at, train, test, warmup=0, gap=0, embargo=0
):
    """Expanding past-only folds. All lengths count distinct decision times.

    train is the first validation offset, including common warmup and explicit gap.
    The fit occurs just before the first validation timestamp, so a publication at
    that exact time cannot enter. Only complete validation blocks are returned.
    """
    events, groups, offsets = _learn_events(times, label_start, label_end, label_available_at)
    _learn_count(train, 1)
    _learn_count(test, 1)
    _learn_count(warmup)
    _learn_count(gap)
    _learn_count(embargo)
    count = (len(groups) - train) // test
    if train <= warmup + gap or not 1 <= count <= 64 or count * len(times) > 2000000:
        raise ValueError("need train>warmup+gap, 1..64 full folds and rows × folds <= 2M")
    folds = []
    for start in range(train, len(groups) - test + 1, test):
        candidates = range(offsets[warmup], offsets[start - gap])
        validation = list(range(offsets[start], offsets[start + test]))
        fold = _learn_purge(events, groups, candidates, validation, groups[start], embargo)
        fold["excluded"].update(
            warmup=offsets[warmup], gap=offsets[start] - offsets[start - gap]
        )
        folds.append(fold)
    return folds


def _learn_matrix(features):
    if not 1 <= len(features) <= 50000 or not isinstance(features[0], (list, tuple)):
        raise ValueError("expected time-major numeric feature rows")
    width = len(features[0])
    if not 1 <= width <= 16 or any(
        not isinstance(x, (list, tuple)) or len(x) != width for x in features
    ):
        raise ValueError("need 1..16 features per row in a rectangular matrix")
    return [_numbers(row) for row in features]


def _learn_solve(gram, rhs):
    """Positive definite Cholesky solve with explicit precision failure."""
    size = len(rhs)
    lower = [[0.0] * size for _ in range(size)]
    work = []
    for i in range(size):
        for j in range(i + 1):
            v = gram[i][j] - math.fsum(lower[i][k] * lower[j][k] for k in range(j))
            if i == j:
                if not v > 0:
                    raise ValueError(
                        "singular system, increase penalty or remove duplicate features"
                    )
                lower[i][i] = math.sqrt(v)
            else:
                lower[i][j] = v / lower[j][j]
        work.append((rhs[i] - math.fsum(a * b for a, b in zip(lower[i], work))) / lower[i][i])
    coef = [0.0] * size
    for i in reversed(range(size)):
        coef[i] = (
            work[i] - math.fsum(lower[j][i] * coef[j] for j in range(i + 1, size))
        ) / lower[i][i]
    return tuple(_numbers(coef))


def fit(features, labels, penalty=1.0):
    """Fit a frozen training-only standardizer and L2 regression. Intercept unpenalized."""
    if _numbers([penalty])[0] <= 0:
        raise ValueError("positive ridge penalty required")
    x = _learn_matrix(features)
    y = _numbers(labels, 2)
    n, p = len(x), len(x[0])
    if n != len(y) or n * p * p > 5000000:
        raise ValueError("need matching rows, n × width² <= 5M")
    intercept = fmean(y)
    yc = [v - intercept for v in y]
    center, scale, columns = [], [], []
    for column in zip(*x):
        mean = fmean(column)
        delta = [v - mean for v in column]
        sd = math.sqrt(fmean(v * v for v in delta)) if min(column) != max(column) else 0.0
        _numbers([sd])
        center.append(mean)
        scale.append(sd)
        columns.append([v / sd if sd else 0.0 for v in delta])
    gram = [
        [
            math.fsum(a * b for a, b in zip(u, v)) + (penalty if i == j else 0)
            for j, v in enumerate(columns[: i + 1])
        ]
        for i, u in enumerate(columns)
    ]
    rhs = [math.fsum(a * b for a, b in zip(u, yc)) for u in columns]
    return RidgeState(
        tuple(center), tuple(scale), _learn_solve(gram, rhs), intercept, penalty, n
    )


def transform(observation, fitted):
    """Apply frozen training scales to one raw feature row. Constant columns map to zero."""
    row = _numbers(observation)
    if len(row) != len(fitted.coef):
        raise ValueError("feature dimension mismatch")
    return _numbers(
        (x - m) / s if s else 0.0 for x, m, s in zip(row, fitted.center, fitted.scale)
    )


def predict(observation, fitted):
    """Predict one raw feature row without changing the fitted state."""
    z = transform(observation, fitted)
    value = fitted.intercept + math.fsum(a * b for a, b in zip(z, fitted.coef))
    return _numbers([value])[0]


def update(observation, online_state=None):
    """Return new running moments of ONE observed scalar. This does not retrain a model."""
    x = _numbers([observation])[0]
    if online_state is None:
        return OnlineMoments(1, x, 0.0)
    if not isinstance(online_state, OnlineMoments):
        raise ValueError("expected separate online moments")
    n, m, m2 = online_state
    delta = x - m
    mean = m + delta / (n + 1)
    variance_sum = m2 + delta * (x - mean)
    _numbers([mean, variance_sum])
    return OnlineMoments(n + 1, mean, variance_sum)


def _learn_score(indices, labels, predictions, baseline):
    actual = [i for i in indices if labels[i] is not None]

    def score(values):
        if not actual:
            return {"mae": None, "rmse": None}
        errors = _numbers(labels[i] - values[i] for i in actual)
        return {
            "mae": fmean(map(abs, errors)),
            "rmse": math.sqrt(fmean(_numbers(e * e for e in errors))),
        }

    return {
        "scored": len(actual),
        "pending": len(indices) - len(actual),
        "ridge": score(predictions),
        "training_mean": score(baseline),
    }


def learning_path(
    features,
    labels,
    times,
    label_start,
    label_end,
    label_available_at,
    train,
    test,
    warmup=0,
    gap=0,
    embargo=0,
    penalty=1.0,
):
    """Return chronological row-aligned predictions with fresh fits per fold."""
    folds = chronological_folds(
        times, label_start, label_end, label_available_at, train, test, warmup, gap, embargo
    )
    n = len(times)
    if len(features) != n or len(labels) != n:
        raise ValueError("expected features and labels aligned to event rows")
    for y, a in zip(labels, label_available_at):
        if (y is None) != (a is None):
            raise ValueError("pending labels and publication times must both be None")
        if y is not None:
            _numbers([y])
    skip = folds[0]["excluded"]["warmup"]
    rows = _learn_matrix(features[skip:])
    width = len(rows[0])
    if sum(len(fold["train"]) for fold in folds) * width * width > 5000000:
        raise ValueError("limit total fitted rows × width² to 5M")
    predictions = [None] * n
    baseline = [None] * n
    fitted_states = []
    oos = []
    summaries = []
    for fold in folds:
        kept = fold["train"]
        if len(kept) < 2:
            raise ValueError(
                "fewer than two available training labels at fit_time %s" % fold["fit_time"]
            )
        state = fit([rows[i - skip] for i in kept], [labels[i] for i in kept], penalty)
        fitted_states.append(state)
        validation = fold["validation"]
        for i in validation:
            predictions[i] = predict(rows[i - skip], state)
            baseline[i] = state.intercept
        oos.extend(validation)
        summaries.append(
            {
                "fit_time": fold["fit_time"],
                "last_time": times[validation[-1]],
                "training_rows": len(kept),
                "test_rows": len(validation),
                "excluded": fold["excluded"],
                **_learn_score(validation, labels, predictions, baseline),
            }
        )
    return {
        "predictions": predictions,
        "baseline": baseline,
        "states": fitted_states,
        "folds": summaries,
        "scores": _learn_score(oos, labels, predictions, baseline),
        "unused_rows": n - oos[-1] - 1,
        "oos_rows": len(oos),
    }


def learning_test(
    features,
    labels,
    times,
    label_start,
    label_end,
    label_available_at,
    train,
    test,
    warmup=0,
    gap=0,
    embargo=0,
    penalty=1.0,
):
    """Compact holdout errors versus each fold's frozen training mean."""
    report = learning_path(
        features,
        labels,
        times,
        label_start,
        label_end,
        label_available_at,
        train,
        test,
        warmup,
        gap,
        embargo,
        penalty,
    )
    return {key: report[key] for key in ("folds", "scores", "unused_rows", "oos_rows")}
