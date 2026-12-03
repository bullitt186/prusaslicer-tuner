# /// script
# requires-python = ">=3.10"
# dependencies = ["mcp>=2.3,<3"]
# ///
"""Run: uv run test_server.py — starts server.py over stdio as an MCP client would and checks its tools.

Expected tool names and hints come from SKILL.md and the README (set_profile is the only tool that
writes); profile values follow the `[user]` source tag documented in SKILL.md.
"""

import os
import sys
import tempfile
from pathlib import Path

import anyio
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parent
TOOLS = {
    "list_profiles",
    "show_profile",
    "diff_profiles",
    "set_profile",
    "lookup",
    "card",
    "read_knowledge",
    "test_prints",
}


def text(result):
    assert not result.is_error, result
    return "".join(c.text for c in result.content)


async def session_check(data_dir):
    env = {**os.environ, "PRUSASLICER_DIR": str(data_dir)}
    params = StdioServerParameters(command=sys.executable, args=[str(ROOT / "server.py")], env=env, cwd=ROOT)
    async with stdio_client(params) as (read, write), ClientSession(read, write) as s:
        await s.initialize()
        tools = {t.name: t for t in (await s.list_tools()).tools}
        assert set(tools) == TOOLS
        for name, t in tools.items():
            assert t.annotations is not None
            assert t.annotations.read_only_hint is (name != "set_profile"), name
            assert t.annotations.destructive_hint is (True if name == "set_profile" else None), name

        shown = text(await s.call_tool("show_profile", {"type": "print", "name": "Test", "grep": "^layer_height$"}))
        assert shown == "layer_height = 0.2    [user]", shown
        assert "Test" in text(await s.call_tool("list_profiles", {}))
        assert text(await s.call_tool("read_knowledge", {"path": "index.md"})).startswith("---")
        assert "defects/stringing" in text(await s.call_tool("lookup", {"term": "stringing"}))
        assert text(await s.call_tool("card", {"id": "defects/stringing"})).startswith("defects/stringing [")
        assert "no test prints matching" in text(await s.call_tool("test_prints", {"match": "no-such-file"}))

        # Sync tools run on worker threads in mcp 2; parallel calls must not mix their captured output.
        outs: list[str] = []

        async def call():
            outs.append(
                text(await s.call_tool("show_profile", {"type": "print", "name": "Test", "grep": "^layer_height$"}))
            )

        async with anyio.create_task_group() as tg:
            for _ in range(8):
                tg.start_soon(call)
        assert outs == [shown] * 8, outs


with tempfile.TemporaryDirectory() as tmp:
    (Path(tmp) / "print").mkdir()
    (Path(tmp) / "print" / "Test.ini").write_text("layer_height = 0.2\n", encoding="utf-8")
    anyio.run(session_check, Path(tmp))
print("ok")
