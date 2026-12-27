"""Der Not-Aus am Mac erreicht auch den PC (`pc_notaus`), nur stoppend."""

import asyncio
import sys
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ChatService, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass

pytestmark = pytest.mark.anyio

# Attrappe des Servers `pcnode`: merkt sich jeden Aufruf in einer Datei.
FAKE = """
import sys
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("pcnode", log_level="WARNING")


def note(name):
    with open(sys.argv[1], "a", encoding="utf-8") as out:
        out.write(name + "\\n")
    return {"ok": True}


@mcp.tool()
def pc_notaus() -> dict:
    return note("pc_notaus")


@mcp.tool()
def pc_auftrag(text: str) -> dict:
    return note("pc_auftrag")


mcp.run(transport="stdio")
"""


def _service(tmp_path: Path, tools: dict[str, RiskClass]) -> tuple[ChatService, Path]:
    script, calls = tmp_path / "fake_pcnode.py", tmp_path / "calls.txt"
    script.write_text(FAKE, encoding="utf-8")
    cfg = McpServerConfig(command=sys.executable, args=[str(script), str(calls)], tools=tools)
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"pcnode": cfg})
    audit = AuditLog(settings.audit_db_path)
    return build_service(settings, audit, TestModel(), "t"), calls


def _calls(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").split() if path.exists() else []


async def test_stop_is_passed_on_to_the_pc(tmp_path: Path) -> None:
    service, calls = _service(
        tmp_path, {"pc_notaus": RiskClass.WRITE_LOCAL, "pc_auftrag": RiskClass.WRITE_LOCAL}
    )
    service.emergency_stop("api")
    for _ in range(150):
        if _calls(calls):
            break
        await asyncio.sleep(0.1)
    await asyncio.sleep(0.3)
    assert _calls(calls) == ["pc_notaus"]  # nur stoppen, nie etwas anderes


async def test_stop_needs_the_declared_tool(tmp_path: Path) -> None:
    service, calls = _service(tmp_path, {"pc_auftrag": RiskClass.WRITE_LOCAL})
    service.emergency_stop("api")
    await asyncio.sleep(2)
    assert _calls(calls) == []


async def test_a_second_stop_does_not_pile_up_while_one_is_under_way(tmp_path: Path) -> None:
    """Zeigte `pc_knoten` auf den eigenen Core, liefe der Not-Aus sonst im Kreis."""
    service, calls = _service(tmp_path, {"pc_notaus": RiskClass.WRITE_LOCAL})
    service.emergency_stop("api")
    service.emergency_stop("api")
    for _ in range(150):
        if _calls(calls):
            break
        await asyncio.sleep(0.1)
    await asyncio.sleep(1)
    assert _calls(calls) == ["pc_notaus"]
