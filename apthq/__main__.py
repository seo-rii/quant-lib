"""Local CLI for quant-lib."""

import argparse
import csv
import json
import math
import sys
from pathlib import Path

from . import __version__
from .tools import GROUPS, call, descriptors, read_dataset


def main(argv=None):
    parser = argparse.ArgumentParser(prog="apthq", description=__doc__)
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    listing = sub.add_parser("list", help="show tool names or one JSON schema")
    listing.add_argument("name", nargs="?")
    run = sub.add_parser("call", help="run one calculation locally")
    run.add_argument("name")
    run.add_argument(
        "arguments", nargs="?", default="{}", help="JSON object, - for stdin, or @file.json"
    )
    run.add_argument("--history", help="explicit .jsonl experiment log")
    run.add_argument("--manifest", help="metadata JSON file for --history")
    log = sub.add_parser("history", help="verify and summarize a local experiment log")
    log.add_argument("path")
    pair = sub.add_parser("paired", help="compare two judge logs or seed,score files by seed")
    pair.add_argument("baseline")
    pair.add_argument("candidate")
    pair.add_argument("--target", type=float, help="smallest score gain worth detecting")
    server = sub.add_parser("mcp", help="start sequential stdio server")
    for item in (listing, server):
        item.add_argument("--group", choices=sorted(GROUPS))
    for item in (run, server):
        item.add_argument(
            "--time-format", help="datetime.strptime format for the first CSV column"
        )
        item.add_argument("--rows", type=int, help="load only the first N data rows")
        item.add_argument("--csv", help="preload numeric CSV columns for @name references")
    pack = sub.add_parser("bundle", help="inline Python library symbols or the C++ header")
    pack.add_argument("entry")
    pack.add_argument("-o", "--output", required=True, help="new file, never overwritten")
    sub.add_parser("demo", help="run a small deterministic walk-forward experiment")
    args = parser.parse_args(argv)
    try:
        if args.command == "bundle":
            from .bundle import bundle

            out = bundle(args.entry, args.output)
        elif args.command == "paired":
            from .paired import compare_files

            out = compare_files(args.baseline, args.candidate, args.target)
        elif args.command == "history":
            from .history import history

            out = history(args.path)
        elif args.command == "list":
            entries = {d["name"]: d for d in descriptors(args.group)}
            if args.name is None:
                out = {k: d["description"] for k, d in entries.items()}
            elif args.name in entries:
                out = entries[args.name]
            else:
                raise ValueError("unknown tool")
        elif args.command == "demo":
            prices = [
                100 + 0.02 * i + 2 * math.sin(i / 6) + math.cos(i / 17) for i in range(181)
            ]
            result = call(
                "experiment",
                {
                    "prices": prices,
                    "train": 90,
                    "test": 30,
                    "options": {"fee_bps": 2, "slippage_bps": 1},
                },
            )
            out = {
                "synthetic": True,
                "folds": len(result["folds"]),
                "out_of_sample": result["stats"],
                "reference": result["reference"],
                "resampling": result["resampling"],
            }
        else:
            if (args.time_format or args.rows is not None) and not args.csv:
                raise ValueError("--rows and --time-format require --csv")
            dataset = (
                read_dataset(args.csv, args.time_format, max_rows=args.rows) if args.csv else {}
            )
            columns = dataset.get("columns", {})
            if args.command == "mcp":
                from .server import serve

                return serve(columns, args.group)
            raw = args.arguments
            if raw == "-":
                raw = sys.stdin.read()
            elif raw.startswith("@"):
                raw = Path(raw[1:]).read_text(encoding="utf-8")
            if args.manifest and not args.history:
                raise ValueError("--manifest requires --history")
            if args.history is not None:
                from .history import logged_call

                meta = (
                    json.loads(Path(args.manifest).read_text(encoding="utf-8"))
                    if args.manifest
                    else {}
                )
                out = logged_call(
                    args.history,
                    args.name,
                    json.loads(raw),
                    columns,
                    meta,
                    dataset.get("timestamps"),
                )
            else:
                out = call(args.name, json.loads(raw), columns)
        print(json.dumps(out, allow_nan=False, ensure_ascii=False, indent=2))
    except (
        ValueError,
        TypeError,
        OSError,
        ArithmeticError,
        SyntaxError,
        csv.Error,
        RecursionError,
    ) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
