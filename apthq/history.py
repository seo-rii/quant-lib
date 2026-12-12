"""Opt-in local JSONL experiment records. Never imported by the stdio server."""

import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .research import DEFAULT_CANDIDATES
from .tools import call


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
                or item["schema"] != "apthq/v1"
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
    line = _canonical(
        {"schema": "apthq/v1", "record": record, "checksum": _fingerprint(record)}
    )
    with open(dest, "a+b", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
        f.seek(0)
        for _ in _records(f):
            pass
        f.write(line + b"\n")


def logged_call(path, name, args, columns=None):
    """Save full trial statistics and reproducibility metadata, excluding raw price data."""
    if name not in (
        "audit",
        "compare",
        "experiment",
        "walk_forward",
        "null_search",
    ) or not isinstance(args, dict):
        raise ValueError(
            "history supports audit, compare, experiment, walk_forward and null_search"
        )
    values = args.get("prices")
    if isinstance(values, str):
        values = (columns or {}).get(values[1:]) if values.startswith("@") else None
    record = {
        "tool": name,
        "utc": datetime.now(timezone.utc).isoformat(),
        "version": __version__,
        "source_sha256": _source_hash(),
        "data_sha256": _fingerprint(values),
        "request_sha256": _fingerprint(args),
    }
    try:
        result = call(name, args, columns)
        _canonical(result)
    except (TypeError, ArithmeticError, ValueError, IndexError) as exc:
        record.update(status="failed", error=type(exc).__name__)
        _append(path, record)
        raise
    config = {k: v for k, v in args.items() if k != "prices"}
    config.setdefault("candidates", DEFAULT_CANDIDATES)
    record.update(status="ok", config=config, result=result)
    _append(path, record)
    return result


def history(path):
    """Verify a log and summarize in append order. Expose full fingerprints for comparisons."""
    runs = []
    with open(path, "rb") as f:
        for item in _records(f):
            runs.append({k: v for k, v in item.items() if k not in ("config", "result")})
    return {"count": len(runs), "runs": runs}
