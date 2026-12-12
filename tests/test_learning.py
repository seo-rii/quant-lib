import copy
import json
import math
import random
import unittest

from apthq.learning import (
    chronological_folds,
    fit,
    learning_path,
    learning_test,
    predict,
    purge_labels,
    transform,
    update,
)


def dataset(n=24, horizon=2):
    times = list(range(n))
    end = [t + horizon for t in times]
    return {
        "times": times,
        "features": [[t, t % 3] for t in times],
        "labels": [t * 2 + 1 for t in times],
        "label_start": [t + 1 for t in times],
        "label_end": end,
        "label_available_at": end.copy(),
        "train": 10,
        "test": 4,
        "warmup": 2,
    }


def fold_kwargs(d):
    return {k: v for k, v in d.items() if k not in ("features", "labels")}


class SplitTests(unittest.TestCase):
    def test_constant_horizon_matches_adequate_gap(self):
        for horizon in (1, 2, 5):
            args = fold_kwargs(dataset(horizon=horizon))
            direct = chronological_folds(**args)
            with_gap = chronological_folds(**args, gap=horizon)
            for a, b in zip(direct, with_gap):
                self.assertEqual(a["validation"], b["validation"])
                self.assertEqual(a["train"], b["train"])
                self.assertEqual(a["train"], list(range(2, a["fit_time"] - horizon)))
                self.assertEqual(a["excluded"]["overlap"], horizon - 1)
                self.assertEqual(a["excluded"]["unavailable"], 1)
                self.assertEqual(b["excluded"]["gap"], horizon)
                self.assertEqual(b["excluded"]["overlap"], 0)
                self.assertEqual(b["excluded"]["unavailable"], 0)

    def test_variable_horizon_and_disclosure_delay(self):
        d = dataset()
        d["label_end"][2] = d["label_available_at"][2] = 15
        d["label_available_at"][3] = 11
        d["label_available_at"][4] = 10
        d["label_available_at"][5] = None
        first, second, _ = chronological_folds(**fold_kwargs(d), gap=2)
        self.assertEqual(first["train"], [6, 7])
        self.assertEqual(first["excluded"]["overlap"], 1)
        self.assertEqual(first["excluded"]["unavailable"], 3)
        self.assertEqual(second["train"], [3, 4, 6, 7, 8, 9, 10, 11])

    def test_grouped_validation_dates_and_gap(self):
        times = [t for t in range(10) for _ in range(2)]
        end = [t + 1 for t in times]
        folds = chronological_folds(times, times, end, end, train=6, test=2, gap=1, warmup=1)
        self.assertEqual(len(folds), 2)
        self.assertEqual(folds[0]["train"], list(range(2, 10)))
        self.assertEqual(folds[0]["validation"], [12, 13, 14, 15])
        self.assertEqual(folds[1]["validation"], [16, 17, 18, 19])
        explicit = purge_labels(times, times, end, end, validation=[13], fit_time=6)
        self.assertEqual(explicit["validation"], [12, 13])
        self.assertEqual(explicit["train"], list(range(10)))

    def test_interval_union_and_explicit_retrospective_embargo(self):
        times = list(range(12))
        ends = [0, 2, 3, 3, 4, 5, 6, 8, 8, 9, 10, 11]
        args = (times, times, ends, ends, [2, 7])
        split = purge_labels(*args, fit_time=12)
        # Row 1 touches the first interval, rows 3 and 8 touch the right ends.
        self.assertEqual(split["train"], [0, 4, 5, 6, 9, 10, 11])
        policy = purge_labels(*args, fit_time=12, embargo=2)
        self.assertEqual(policy["train"], [0, 6, 11])
        self.assertEqual(policy["excluded"]["embargo"], 4)
        self.assertEqual(purge_labels(*args, fit_time=2, embargo=2)["train"], [0])

    def test_reference_overlap_on_random_events(self):
        rng = random.Random(402)
        times = [i // 3 for i in range(90)]
        start = [t + rng.randrange(3) for t in times]
        end = [s + rng.randrange(5) for s in start]
        publication = [e + rng.randrange(4) for e in end]
        for fit_time in (15, 45):
            for _ in range(12):
                sampled = rng.sample(range(90), 4)
                validation = [
                    i for i, t in enumerate(times) if t in {times[j] for j in sampled}
                ]
                kept = [
                    i
                    for i in range(90)
                    if i not in validation
                    and publication[i] < fit_time
                    and not any(start[i] <= end[j] and end[i] >= start[j] for j in validation)
                ]
                got = purge_labels(times, start, end, publication, sampled, fit_time)
                self.assertEqual(got["train"], kept)
                self.assertEqual(got["validation"], validation)

    def test_clocks_and_split_limits(self):
        args = fold_kwargs(dataset())
        for name, bad in (
            ("gap", -1),
            ("warmup", 10),
            ("train", 21),
            ("test", 0),
            ("embargo", True),
        ):
            with self.assertRaises(ValueError):
                chronological_folds(**{**args, name: bad})
        for name, value in (
            ("times", 1),
            ("times", 3.5),
            ("label_start", 1),
            ("label_end", 2),
            ("label_available_at", 3),
            ("label_start", math.inf),
        ):
            bad = copy.deepcopy(args)
            bad[name][3] = value
            with self.assertRaises(ValueError):
                chronological_folds(**bad)
        with self.assertRaises(ValueError):
            chronological_folds(**{**fold_kwargs(dataset(100)), "test": 1})


class FrozenRegressionTests(unittest.TestCase):
    def test_closed_form_ridge_and_constant_column(self):
        state = fit([[0, 7], [2, 7]], [0, 4], penalty=2)
        self.assertEqual(state.center, (1.0, 7.0))
        self.assertEqual(state.scale, (1.0, 0.0))
        self.assertEqual(transform([3, 100], state), [2, 0])
        self.assertAlmostEqual(state.coef[0], 1)
        self.assertAlmostEqual(predict([3, -1000], state), 4)
        with self.assertRaises(AttributeError):
            state.intercept = 1

    def test_fold_fit_does_not_see_future(self):
        d = dataset()
        original = learning_path(**d)
        self.assertEqual(original["states"][0].center[0], 4.5)
        self.assertEqual(original["states"][0].nobs, 6)
        self.assertEqual(original["predictions"][:10], [None] * 10)
        self.assertEqual(original["predictions"][-2:], [None] * 2)
        self.assertEqual(original["unused_rows"], 2)
        # Validation labels and later features cannot affect this block's fit.
        d["features"][14] = [1e8, -1e6]
        d["labels"][10] = 1e9
        d["labels"][8] = -1e6  # released at first fit time, excluded
        changed = learning_path(**d)
        self.assertEqual(original["states"][0], changed["states"][0])
        self.assertEqual(original["predictions"][:14], changed["predictions"][:14])
        self.assertNotEqual(original["states"][1], changed["states"][1])
        self.assertNotEqual(original["scores"], changed["scores"])

    def test_no_shared_state_and_repeated_fits(self):
        d = dataset()
        before = copy.deepcopy(d)
        a, b = learning_path(**d), learning_path(**d)
        self.assertEqual(a, b)
        self.assertEqual(before, d)
        self.assertIsNot(a["states"][0], b["states"][0])
        self.assertIsNot(a["states"][0], a["states"][1])
        for fold, state in zip(chronological_folds(**fold_kwargs(d)), a["states"]):
            kept = fold["train"]
            self.assertEqual(
                state, fit([d["features"][i] for i in kept], [d["labels"][i] for i in kept])
            )
        raw_state = update(2)
        next_state = update(6, raw_state)
        self.assertEqual(raw_state, (1, 2, 0))
        self.assertEqual(next_state, (2, 4, 8))
        with self.assertRaises(ValueError):
            update(1, a["states"][0])

    def test_pending_labels_and_common_warmup(self):
        d = dataset()
        d["features"][:2] = [None, None]
        for i in range(18, 24):
            d["labels"][i] = d["label_available_at"][i] = None
        report = learning_test(**d)
        self.assertEqual(report["oos_rows"], 12)
        self.assertEqual(report["scores"]["pending"], 4)
        self.assertEqual(report["scores"]["scored"], 8)
        self.assertIsNone(report["folds"][-1]["ridge"]["mae"])
        self.assertIsNotNone(learning_path(**d)["predictions"][20])
        json.dumps(report, allow_nan=False)
        d["label_available_at"][18] = 23
        with self.assertRaises(ValueError):
            learning_test(**d)

    def test_invalid_training_input(self):
        for x, y, penalty in (
            ([[1], [2]], [1, 2], 0),
            ([[1], [2, 3]], [1, 2], 1),
            ([[1], [2]], [1, math.nan], 1),
            ([[1]], [1], 1),
        ):
            with self.assertRaises(ValueError):
                fit(x, y, penalty)
        with self.assertRaises(ValueError):
            learning_test(**dataset(horizon=9))
