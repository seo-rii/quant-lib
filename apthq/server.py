"""Sequential, tools-only MCP stdio server. No app state outside each session.
Protocol reference https://modelcontextprotocol.io/specification/2025-11-25
"""

import json
import sys

from . import __version__
from .tools import call, descriptors

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_LINE = 2 * 1024 * 1024


def _encoded(obj):
    return json.dumps(obj, allow_nan=False, separators=(",", ":"))


def _error(rid, code, message):
    return {"jsonrpc": "2.0", "id": rid, "error": {"code": code, "message": message}}


class Session:
    def __init__(self, columns=None, group=None):
        self.services = descriptors(group)
        self.keys = {d["name"] for d in self.services}
        self.columns = columns
        self.version = None
        self.ready = False

    def respond(self, request):
        if not isinstance(request, dict):
            return _error(None, -32600, "Invalid request")
        rid = request.get("id")
        method = request.get("method")
        params = request.get("params", {})
        if request.get("jsonrpc") != "2.0" or not isinstance(method, str):
            return _error(None, -32600, "Invalid request")
        if "id" not in request:
            if method == "notifications/initialized" and self.version:
                self.ready = True
            return None
        if type(rid) not in (int, str):
            return _error(None, -32600, "Invalid id")
        if not isinstance(params, dict):
            return _error(rid, -32602, "Expected object params")
        if method == "ping":
            result = {}
        elif method == "initialize":
            version = params.get("protocolVersion")
            if not isinstance(version, str) or self.version:
                return _error(rid, -32602, "Expected one initialize with protocolVersion")
            self.version = version if version in VERSIONS else VERSIONS[0]
            result = {
                "protocolVersion": self.version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "apthq", "version": __version__},
            }
        elif not self.ready:
            return _error(rid, -32002, "Session not initialized")
        elif method == "tools/list":
            result = {"tools": self.services}
        elif method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in self.keys:
                return _error(rid, -32602, "Unknown tool")
            try:
                data = call(name, params.get("arguments", {}), self.columns)
                result = {
                    "content": [{"type": "text", "text": _encoded(data)}],
                    "isError": False,
                }
                if self.version >= "2025-06-18":
                    result["structuredContent"] = data
            except (ValueError, ArithmeticError, TypeError, IndexError) as exc:
                result = {
                    "content": [{"type": "text", "text": str(exc)[:400]}],
                    "isError": True,
                }
        else:
            return _error(rid, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": rid, "result": result}


def serve(columns=None, group=None):
    session = Session(columns, group)
    stream = sys.stdin.buffer
    while True:
        line = stream.readline(MAX_LINE + 1)
        if not line:
            return
        if len(line) > MAX_LINE:
            while line and not line.endswith(b"\n"):
                line = stream.readline(MAX_LINE + 1)
            response = _error(None, -32600, "Frame exceeds 2 MiB")
        else:
            try:
                request = json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError):
                response = _error(None, -32700, "Parse error")
            else:
                try:
                    response = session.respond(request)
                except Exception:
                    # Never expose environment, local paths or tracebacks to a client.
                    response = _error(
                        request.get("id") if isinstance(request, dict) else None,
                        -32603,
                        "Calculation failed",
                    )
        if response is not None:
            print(_encoded(response), flush=True)
