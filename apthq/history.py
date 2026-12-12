"""Opt-in local JSONL experiment records. Never imported by the stdio server."""

import hashlib
import inspect
import json
import os
import subprocess
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .backtest import replay
from .research import DEFAULT_CANDIDATES
from .signals import STRATEGIES
from .tools import _resolve_columns, call, descriptors


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, allow_nan=False, separators=(",", ":")).encode()


def _fingerprint(obj):
    return hashlib.sha256(_canonical(obj)).hexdigest()


def _source_hash():
    digest = hashlib.sha256()
    for path in sorted(Path(__file__).parent.glob("*.py")):
        digest.update(path.name.encode() + b"\0" + path.read_bytes() + b"\0")
    return digest.hexdigest()


def _records(file):
    for number, line in enumerate(file, 1):
        try:
            item = json.loads(line)
            if (
                not line.endswith(b"\n")
                or item["schema"] not in ("apthq/v1", "apthq/v2")
                or item["checksum"] != _fingerprint(item["record"])
            ):
                raise ValueError
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f"invalid history line {number}") from exc
        yield item["record"]


def _append(path, record):
    dest = Path(path)
    if dest.suffix != ".jsonl":
        raise ValueError("use a .jsonl history path")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with open(dest, "a+b", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
        f.seek(0)
        parent = record.get("parent_trial_id")
        prior, overlap = [], []
        span = record.get("holdout_range")
        src = record.get("dataset", {}).get("source_id")
        for prev in _records(f):
            prev_span = prev.get("holdout_range")
            if (
                span
                and prev_span
                and prev.get("opened")
                and src == prev.get("dataset", {}).get("source_id")
                and max(span[0], prev_span[0]) < min(span[1], prev_span[1])
            ):
                overlap.append(prev["trial_id"])
            if prev.get("trial_id") == record["trial_id"]:
                raise ValueError("duplicate trial_id")
            if parent and prev.get("trial_id") == parent:
                parent = None
            if (
                record.get("holdout_id")
                and prev.get("holdout_id") == record["holdout_id"]
                and prev.get("opened")
            ):
                prior.append(prev["trial_id"])
        if parent:
            raise ValueError("parent_trial_id missing in this history")
        if record.get("holdout_id"):
            record.update(
                previous_views=len(prior),
                last_view=prior[-1] if prior else None,
                overlap_views=overlap,
                holdout_role="development" if prior or overlap else "first_recorded_use",
            )
        line = _canonical(
            {"schema": "apthq/v2", "record": record, "checksum": _fingerprint(record)}
        )
        f.write(line + b"\n")


def _tracked_environment():
    """Only record local revisions for a source checkout, never an unrelated parent."""
    root = Path(__file__).resolve().parent.parent
    out = {"python": sys.version, "runtime": sys.implementation.name}

    def git(folder, *args):
        return subprocess.check_output(
            ["git", "-C", str(folder), *args], text=True, stderr=subprocess.DEVNULL, timeout=5
        ).strip()

    try:
        if (root / ".git").exists():
            out.update(
                quant_lib_sha=git(root, "rev-parse", "HEAD"),
                dirty=bool(git(root, "status", "--porcelain")),
            )
            if (
                root.name == "quant-lib"
                and (root.parent / ".gitmodules").is_file()
                and (root.parent / "release_check.py").is_file()
            ):
                out.update(
                    apth_sha=git(root.parent, "rev-parse", "HEAD"),
                    pin=git(root.parent, "rev-parse", "HEAD:quant-lib"),
                    apth_dirty=bool(git(root.parent, "status", "--porcelain")),
                )
    except (subprocess.SubprocessError, OSError):
        out["git_status"] = "unavailable"
    return out


def _effective(name, config):
    props = next(d["inputSchema"]["properties"] for d in descriptors() if d["name"] == name)
    resolved = {key: field["default"] for key, field in props.items() if "default" in field}
    resolved.update(config)
    if "options" in props:
        options = {
            k: v.default
            for k, v in inspect.signature(replay).parameters.items()
            if v.default is not inspect.Parameter.empty
        }
        options.update(config.get("options", {}))
        for key in ("buy_fee_bps", "sell_fee_bps"):
            if options[key] is None:
                options[key] = options["fee_bps"]
        if name == "compare_allocations":
            options["long_only"] = True
        resolved["options"] = options
    if "candidates" in props:
        rows = []
        seen = {}
        for index, item in enumerate(config.get("candidates", DEFAULT_CANDIDATES)):
            func = STRATEGIES[item["name"]]
            params = {
                k: v.default
                for k, v in inspect.signature(func).parameters.items()
                if v.default is not inspect.Parameter.empty
            }
            params.update(item)
            fp = _fingerprint(params)
            rows.append({"index": index, "params": params, "duplicate_of": seen.get(fp)})
            seen.setdefault(fp, index)
        resolved.update(candidates=rows, duplicate_policy="retain_in_order")
    return resolved


def logged_call(path, name, args, columns=None, manifest=None, timestamps=None):
    """Opt-in reproducibility metadata and prior holdout access, without raw price arrays."""
    supported = {
        "audit",
        "compare",
        "experiment",
        "walk_forward",
        "null_search",
        "pairs_lab",
        "compare_allocations",
        "learning_test",
        "volatility_test",
        "arima_test",
        "probability_validation",
    }
    if name not in supported or not isinstance(args, dict):
        raise ValueError("history supports research tools only")
    fields = {
        "trial_id",
        "research_id",
        "parent_trial_id",
        "candidate_family_id",
        "hypothesis",
        "holdout_id",
        "holdout_range",
        "dataset",
        "preprocessing",
        "fitted_state_sha256",
        "solver",
        "excluded",
        "effective_trials_basis",
        "release_sha256",
        "bundle_sha256",
        "fixture_sha256",
    }
    meta = {} if manifest is None else manifest
    if not isinstance(meta, dict) or set(meta) - fields or len(_canonical(meta)) > 32768:
        raise ValueError("unknown manifest field or manifest exceeds 32 KiB")
    for key in meta:
        if key.endswith("_id") or key == "hypothesis":
            if not isinstance(meta[key], str) or not meta[key].strip():
                raise ValueError("non-empty manifest identifiers and hypothesis required")
    if "dataset" in meta and not isinstance(meta["dataset"], dict):
        raise ValueError("dataset metadata must be an object")
    if "holdout_range" in meta:
        span = meta["holdout_range"]
        src = meta.get("dataset", {}).get("source_id")
        if (
            not meta.get("holdout_id")
            or not isinstance(src, str)
            or not src.strip()
            or not isinstance(span, list)
            or len(span) != 2
            or any(type(k) is not int for k in span)
            or span[0] >= span[1]
        ):
            raise ValueError(
                "need holdout_id, dataset.source_id and [start, stop) integer clocks"
            )
    inputs = {
        "prices",
        "x",
        "y",
        "values",
        "features",
        "labels",
        "times",
        "label_start",
        "label_end",
        "label_available_at",
        "probabilities",
        "outcomes",
        "available_at",
        "regimes",
    }
    try:
        resolved = _resolve_columns(name, args, columns)
    except ValueError:
        # Log the failed request even if no numeric input could be resolved.
        resolved = args
    hashes = {k: _fingerprint(v) for k, v in resolved.items() if k in inputs}
    record = {
        "trial_id": uuid.uuid4().hex,
        **meta,
        "tool": name,
        "utc": datetime.now(timezone.utc).isoformat(),
        "version": __version__,
        "environment": _tracked_environment(),
        "source_sha256": _source_hash(),
        "data_sha256": hashes.get("prices", _fingerprint(hashes)),
        "inputs": hashes,
        "timestamps_sha256": _fingerprint(timestamps) if timestamps is not None else None,
        "request_sha256": _fingerprint(args),
    }
    config = {k: v for k, v in args.items() if k not in inputs}
    try:
        result = call(name, resolved, columns)
        effective = _effective(name, config)
        if name == "probability_validation":
            effective["as_of"] = result["test"]["as_of"]
        record.update(effective=effective, output_sha256=_fingerprint(result))
    except (TypeError, ArithmeticError, ValueError, IndexError) as exc:
        reason = str(exc)[:256] if type(exc) is ValueError else type(exc).__name__
        record.update(
            status="failed",
            error=type(exc).__name__,
            reason=reason,
            candidate_hashes=[_fingerprint(x) for x in args["candidates"]]
            if isinstance(args.get("candidates"), list)
            else [],
        )
        _append(path, record)
        raise
    if "candidates" in record["effective"]:
        config.setdefault("candidates", DEFAULT_CANDIDATES)
    record.update(
        status="ok",
        config=config,
        result=result,
        opened=bool(meta.get("holdout_id"))
        and not (name == "audit" and result.get("holdout") is None),
    )
    _append(path, record)
    return result


def history(path):
    """Verify a log and summarize in append order. Expose full fingerprints for comparisons."""
    runs = []
    with open(path, "rb") as f:
        for item in _records(f):
            runs.append(
                {
                    k: v
                    for k, v in item.items()
                    if k not in ("config", "result", "effective", "inputs")
                }
            )
    return {"count": len(runs), "runs": runs}
