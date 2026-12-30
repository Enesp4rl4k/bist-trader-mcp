"""Start the server over stdio, run initialize + tools/list, print the tool count.

No tool is called, so nothing goes to the network.
Usage: python scripts/stdio_smoke.py [command [args...]]   (default: bist-trader-mcp)
BIST_MCP_TOOLSET is passed through to the server.
"""

from __future__ import annotations

import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def main(command: list[str]) -> None:
    params = StdioServerParameters(command=command[0], args=command[1:], env=dict(os.environ))
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            info = await session.initialize()
            tools = (await session.list_tools()).tools
    size = sum(len(t.model_dump_json(exclude_none=True)) for t in tools)
    print(f"server={info.serverInfo.name} version={info.serverInfo.version} "
          f"tools={len(tools)} chars={size}")
    if not tools:
        raise SystemExit("no tools listed")


if __name__ == "__main__":
    asyncio.run(asyncio.wait_for(main(sys.argv[1:] or ["bist-trader-mcp"]), timeout=60))
