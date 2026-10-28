import importlib
import json
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parent.parent


def _load(path: str) -> Any:
    return json.loads((ROOT / path).read_text())


@pytest.mark.anyio
async def test_mcpb_manifest_lists_the_servers_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    # Mounting XcodeBuildMCP at import adds its tools, which the manifest doesn't list.
    monkeypatch.delenv("AIRSHIP_MCP_MOUNT_XCODE", raising=False)
    # The manifest lists pilot APIs' tools too, which are hidden unless opted in.
    monkeypatch.setenv("AIRSHIP_PILOT_APIS", "true")
    server = importlib.import_module("server")

    served = {tool.name for tool in await server.mcp.list_tools()}
    listed = {tool["name"] for tool in _load("manifest.json")["tools"]}

    assert listed == served


def test_plugin_lists_every_skill() -> None:
    skills = {
        f"./{path.parent.relative_to(ROOT).as_posix()}"
        for path in (ROOT / "skills").rglob("SKILL.md")
    }

    assert set(_load(".claude-plugin/plugin.json")["skills"]) == skills
