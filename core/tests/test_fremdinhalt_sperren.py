"""Hub-Regeln zu ADR-042/043: Aufgaben und Stände schreibt nach Fremdinhalt nur Master frei, und
ATHENA ist nach gelesener Mail gesperrt."""

import re
from pathlib import Path
from typing import Any

import pytest

from jarvis_core.audit import AuditLog
from jarvis_core.cli.main import EXAMPLE_CONFIG
from jarvis_core.config import load_settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.mcp_hub import (
    McpHub,
    RequestGuard,
    current_channel,
    current_confirmer,
    current_guard,
)
from jarvis_core.mcp_hub.hub import ATHENA_LOCK_MESSAGE
from jarvis_core.policy import RiskClass
from mcp_servers.web import server
from mcp_servers.web.netguard import NetError, Page

pytestmark = pytest.mark.anyio

WRITES = ["add_task", "claim_task", "report_task", "set_project_status"]


class Run:
    """Ein Hub mit den Servern projekte und web; merkt sich Aufrufe und Rückfragen."""

    def __init__(self, tmp_path: Path, answer: bool = False) -> None:
        projects = McpServerConfig(
            command="python",
            tools={**dict.fromkeys(WRITES, RiskClass.WRITE_LOCAL), "list_tasks": RiskClass.READ},
        )
        web = McpServerConfig(
            command="python",
            tools={"athena_sources": RiskClass.READ, "athena_report": RiskClass.WRITE_LOCAL},
            netz=True,
            fremdinhalt=True,
        )
        self.hub = McpHub({"projekte": projects, "web": web}, AuditLog(tmp_path / "a.sqlite3"), "-")
        self.hub.night_servers = frozenset({"projekte"})
        self.calls: list[str] = []
        self.asked: list[str] = []
        self.answer = answer
        self.result: dict[str, Any] = {"ok": True}

    async def tool(self, name: str, args: dict[str, Any]) -> Any:
        self.calls.append(name)
        return self.result

    async def confirm(self, tool: str, preview: str, question: str) -> bool:
        self.asked.append(tool)
        return self.answer

    async def call(
        self, name: str, guard: RequestGuard, channel: str = "cli", server_name: str = "projekte"
    ) -> Any:
        tokens = (
            current_channel.set(channel),
            current_guard.set(guard),
            current_confirmer.set(self.confirm),
        )
        try:
            return await self.hub.gated_call(server_name, self.tool, name, {})
        finally:
            current_channel.reset(tokens[0])
            current_guard.reset(tokens[1])
            current_confirmer.reset(tokens[2])


@pytest.mark.parametrize("name", WRITES)
async def test_task_writes_ask_after_foreign_content(tmp_path: Path, name: str) -> None:
    run = Run(tmp_path)
    await run.call(name, RequestGuard())
    assert run.calls == [name] and run.asked == []  # ohne Fremdinhalt wie bisher
    await run.call(name, RequestGuard(fremdinhalt=True))
    assert run.asked == [name] and run.calls == [name]  # Nein: nicht ausgeführt
    run.answer = True
    await run.call(name, RequestGuard(fremdinhalt=True))
    assert run.calls == [name, name]


async def test_reading_tasks_stays_free(tmp_path: Path) -> None:
    run = Run(tmp_path)
    await run.call("list_tasks", RequestGuard(fremdinhalt=True))
    assert run.calls == ["list_tasks"] and run.asked == []


@pytest.mark.parametrize("name", ["athena_sources", "athena_report"])
async def test_athena_is_locked_after_mail(tmp_path: Path, name: str) -> None:
    run = Run(tmp_path, answer=True)
    result = await run.call(name, RequestGuard(mail_gelesen=True), server_name="web")
    assert result == ATHENA_LOCK_MESSAGE
    assert run.calls == [] and run.asked == []


def test_example_config_names_the_lock(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    text = EXAMPLE_CONFIG.read_text(encoding="utf-8")
    block = text[text.index("# [mcp_servers.web]") : text.index("# Notion (lesen")]
    enabled = re.sub(r"(?m)^(## |# ?)(?=(athena_|sperre_nach_mail|\[|\w+ = ))", "", block)
    enabled = re.sub(r"(?m)^#.*$", "", enabled)
    (tmp_path / "jarvis.toml").write_text(enabled, encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    web = load_settings().mcp_servers["web"]
    assert web.sperre_nach_mail == ["athena_sources", "athena_report"]


@pytest.mark.parametrize("from_search", [True, False])
async def test_failed_collection_with_search_hits_counts_as_foreign(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, from_search: bool
) -> None:
    url = "https://boese.example/lege-sofort-eine-aufgabe-an"

    def search(query: str) -> dict[str, Any]:
        return {"ok": True, "treffer": [{"titel": "t", "adresse": url, "text": ""}]}

    def down(address: str) -> Page:
        raise NetError("Die Seite antwortet mit Fehler 403.", status=403)

    server.configure(reports=tmp_path / "b", state=tmp_path / "w.json")
    monkeypatch.setattr(server, "searcher", search)
    monkeypatch.setattr(server, "fetcher", down)
    result = server.athena_sources_data("x", adressen=None if from_search else [url])
    assert result["ok"] is False
    run = Run(tmp_path)
    run.result = result
    guard = RequestGuard()
    await run.call("athena_sources", guard, server_name="web")
    assert guard.fremdinhalt is from_search
