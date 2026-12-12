"""Optional integration check. Run from the checkout with the official mcp 1.x SDK installed."""

import asyncio
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]


async def verify():
    params = StdioServerParameters(
        command=sys.executable,
        args=[
            "-I",
            "-S",
            str(ROOT / "run.py"),
            "mcp",
            "--csv",
            str(ROOT / "examples/market.csv"),
        ],
    )
    cases = json.loads((ROOT / "examples/calls.json").read_text(encoding="utf-8"))
    async with (
        stdio_client(params) as (reader, writer),
        ClientSession(reader, writer) as client,
    ):
        hello = await client.initialize()
        entries = (await client.list_tools()).tools
        assert {tool.name for tool in entries} == set(cases)
        for tool in entries:
            args = cases[tool.name]
            Draft202012Validator.check_schema(tool.inputSchema)
            Draft202012Validator(tool.inputSchema).validate(args)
            result = await client.call_tool(tool.name, args)
            assert not result.isError, (tool.name, result.content)
            assert json.loads(result.content[0].text) == result.structuredContent
        print(hello.protocolVersion, len(entries), "verified")


if __name__ == "__main__":
    asyncio.run(verify())
