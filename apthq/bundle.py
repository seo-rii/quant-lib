"""Produce inspectable source for local review without running the entry point."""

import ast
import io
import re
import textwrap
import tokenize
from pathlib import Path

MODULES = (
    "metrics",
    "decision",
    "shortfall",
    "indicators",
    "signals",
    "portfolio",
    "execution",
    "making",
    "pricing",
    "backtest",
    "research",
    "ledger",
    "nulls",
    "overfit",
    "audit",
    "inference",
    "factors",
    "alpha",
    "multiple",
    "volatility",
    "technical",
    "forecast",
    "autoreg",
    "stopping",
    "probability",
    "derivatives",
    "options",
    "allocation",
    "pairs",
    "change",
    "slicing",
    "data",
    "learning",
)
PACKAGE = Path(__file__).resolve().parent
CREDIT = """# Uses quant-lib from https://github.com/seo-rii/quant-lib
# Prepared with Codex, bundled locally from Python sources.
# Retain applicable sources. Add how you accessed them and any other material used.
"""


def _library():
    # A closed set of acyclic modules, ordered by dependency. One private scope
    # keeps imported library globals separate from the participant's variables.
    nodes, headers, exports = {}, {}, {}
    for name in MODULES:
        lines = (PACKAGE / (name + ".py")).read_text(encoding="utf-8").splitlines(keepends=True)
        tree = ast.parse("".join(lines))
        headers[name] = "".join(lines[: tree.body[1].lineno - 1])
        exports[name] = set()
        for node in tree.body[1:]:
            if isinstance(node, ast.ImportFrom) and node.level:
                if any(
                    alias.asname or alias.name not in exports[node.module]
                    for alias in node.names
                ):
                    raise ValueError("unsupported internal import")
                continue
            if isinstance(node, (ast.ImportFrom, ast.Import)):
                names = [alias.asname or alias.name for alias in node.names]
            elif isinstance(node, ast.Assign):
                names = [node.targets[0].id]
            elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                names = [node.name]
            else:
                raise ValueError("unsupported library statement in " + name)
            source = "".join(lines[node.lineno - 1 : node.end_lineno])
            for symbol in names:
                if isinstance(node, ast.ImportFrom):
                    source = "from " + node.module + " import " + symbol + "\n"
                if symbol in nodes and nodes[symbol][2] != source:
                    raise ValueError("library name collision " + symbol)
                nodes.setdefault(symbol, (name, node, source))
                exports[name].add(symbol)
    return nodes, headers, exports


def _python(source):
    tree = ast.parse(source)
    nodes, headers, exports = _library()
    lines = source.splitlines(keepends=True)
    imports = []
    tokens = list(tokenize.generate_tokens(io.StringIO(source).readline))
    names = {t.string for t in tokens if t.type == tokenize.NAME}
    factory = "_apthq_imports"
    while factory in names:
        factory += "_"
    comments = {t.start[0]: t.string for t in tokens if t.type == tokenize.COMMENT}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import) and any(
            a.name.split(".")[0] == "apthq" for a in node.names
        ):
            raise ValueError("use top-level from apthq.module import symbol")
        if not isinstance(node, ast.ImportFrom) or (node.module or "").split(".")[0] != "apthq":
            continue
        name = node.module.partition(".")[2]
        if node not in tree.body or node.level or name not in exports:
            raise ValueError("use top-level from apthq.module import symbol")
        if (
            lines[node.lineno - 1][: node.col_offset].strip()
            or lines[node.end_lineno - 1]
            .encode()[node.end_col_offset :]
            .strip()
            .split(b"#")[0]
            .strip()
        ):
            raise ValueError("keep each library import on its own line")
        bindings = []
        for alias in node.names:
            if alias.name.startswith("_") or alias.name not in exports[name]:
                raise ValueError("unknown public symbol " + alias.name)
            bindings.append((alias.asname or alias.name, alias.name))
        imports.append((node, bindings))
    if not imports:
        raise ValueError("no apthq imports")
    pending = [k for _, group in imports for _, k in group]
    needed = set()
    while pending:
        key = pending.pop()
        if key in needed:
            continue
        needed.add(key)
        pending.extend(
            n.id
            for n in ast.walk(nodes[key][1])
            if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id in nodes
        )
    body, emitted = [], set()
    for name in MODULES:
        pieces = []
        for key, (owner, _, code) in nodes.items():
            if owner == name and key in needed and code not in emitted:
                pieces.append(code)
                emitted.add(code)
        if pieces:
            body.append("# apthq/" + name + ".py\n" + headers[name] + "\n".join(pieces))
    # Build a single private table, then bind each name where the import occurred.
    # Re-importing an alias after assignment is valid. Comments stay on their row.
    symbols = list(dict.fromkeys(k for _, group in imports for _, k in group))
    setup = (
        CREDIT
        + "def "
        + factory
        + "():\n"
        + textwrap.indent("\n".join(body), "    ")
        + "\n    return {"
        + ", ".join(repr(k) + ": " + k for k in symbols)
        + "}\n"
        + factory
        + " = "
        + factory
        + "()\n"
    )
    for idx, (node, group) in enumerate(imports):
        a, b = node.lineno - 1, node.end_lineno
        repl = [comments.get(n, "") + "\n" for n in range(a + 1, b + 1)]
        binding = "\n".join(f"{alias} = {factory}[{key!r}]" for alias, key in group)
        repl[0] = binding + ("  " if repl[0].strip() else "") + repl[0]
        if idx == 0:
            repl[0] = setup + repl[0]
        if idx == len(imports) - 1:
            repl[-1] += "del " + factory + "\n"
        lines[a:b] = repl
    result = "".join(lines)
    compile(result, "<bundle>", "exec")
    return result


def bundle(entry, output):
    path, destination = Path(entry), Path(output)
    source = path.read_text(encoding="utf-8")
    if path.suffix == ".py":
        content = _python(source)
    elif path.suffix in (".cc", ".cpp", ".cxx"):
        header = path.with_name("apthq.hpp")
        if not header.is_file():
            header = PACKAGE.parent / "cpp" / "apthq.hpp"
        pattern = r'(?m)^[ \t]*#include[ \t]+"apthq\.hpp"[ \t]*$'
        content, count = re.subn(pattern, lambda m: header.read_text(encoding="utf-8"), source)
        if count != 1:
            raise ValueError('expected one #include "apthq.hpp"')
    else:
        raise ValueError("expected .py, .cpp, .cc or .cxx")
    destination.parent.mkdir(parents=True, exist_ok=True)
    with destination.open("x", encoding="utf-8", newline="\n") as file:
        file.write(content)
    return {"output": str(destination), "bytes": len(content.encode())}
