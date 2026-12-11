"""M6.4 Hub-Regel: Wurde in einer Sitzung Mailinhalt gelesen, ist das Senden gesperrt, bis ein
neues Gespräch beginnt ("/neu"). Gilt auch nach einem Neustart der Anfrage innerhalb der Sitzung."""

import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart, UserPromptPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from jarvis_core.agent import ConfirmRequested, build_service
from jarvis_core.agent.sessions import SessionStore
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.mcp_hub import McpHub, RequestGuard, current_confirmer, current_guard
from jarvis_core.mcp_hub.hub import MAIL_LOCK_MESSAGE
from jarvis_core.policy import RiskClass

pytestmark = pytest.mark.anyio


class Tool:
    def __init__(self) -> None:
        self.calls: list[str] = []

    async def __call__(self, name: str, args: dict[str, Any]) -> Any:
        self.calls.append(name)
        if name == "preview_send":
            return {"ok": True, "vorschau": "Mail an x", "frage": "Senden?"}
        return {"ok": True}


async def yes(tool: str, preview: str, question: str) -> bool:
    return True


def _hub(tmp_path: Path) -> tuple[McpHub, AuditLog]:
    audit = AuditLog(tmp_path / "audit.sqlite3")
    cfg = McpServerConfig(
        command="python",
        tools={
            "read_mail": RiskClass.READ,
            "list_drafts": RiskClass.READ,
            "send_mail": RiskClass.EXTERNAL_COMMUNICATION,
        },
        previews={"send_mail": "preview_send"},
        mailinhalt=["read_mail"],
        sperre_nach_mail=["send_mail"],
    )
    return McpHub({"mail": cfg}, audit, "testmodell"), audit


def _statuses(audit: AuditLog) -> list[tuple[str, str]]:
    with sqlite3.connect(audit._path) as conn:  # pyright: ignore[reportPrivateUsage]
        return conn.execute("SELECT tool, status FROM audit ORDER BY id").fetchall()


async def test_send_works_without_mail_content_and_asks(tmp_path: Path) -> None:
    hub, _ = _hub(tmp_path)
    tool = Tool()
    guard_token = current_guard.set(RequestGuard())
    confirm_token = current_confirmer.set(yes)
    try:
        await hub.gated_call("mail", tool, "list_drafts", {})
        assert await hub.gated_call("mail", tool, "send_mail", {"id": "Drafts:1"}) == {"ok": True}
    finally:
        current_confirmer.reset(confirm_token)
        current_guard.reset(guard_token)
    assert "send_mail" in tool.calls


async def test_reading_a_mail_locks_sending_in_the_same_request(tmp_path: Path) -> None:
    hub, audit = _hub(tmp_path)
    tool = Tool()
    guard = RequestGuard()
    guard_token = current_guard.set(guard)
    confirm_token = current_confirmer.set(yes)
    try:
        await hub.gated_call("mail", tool, "read_mail", {"id": "INBOX:1"})
        assert guard.mail_gelesen
        result = await hub.gated_call("mail", tool, "send_mail", {"id": "Drafts:1"})
    finally:
        current_confirmer.reset(confirm_token)
        current_guard.reset(guard_token)
    assert result == MAIL_LOCK_MESSAGE and "/neu" in result
    assert (
        "send_mail" not in tool.calls and "preview_send" not in tool.calls
    )  # nicht einmal Vorschau
    assert ("send_mail", "blocked") in _statuses(audit)


async def test_listing_drafts_does_not_lock(tmp_path: Path) -> None:
    hub, _ = _hub(tmp_path)
    guard = RequestGuard()
    token = current_guard.set(guard)
    try:
        await hub.gated_call("mail", Tool(), "list_drafts", {})
    finally:
        current_guard.reset(token)
    assert guard.mail_gelesen is False


async def test_a_failed_read_does_not_lock(tmp_path: Path) -> None:
    hub, _ = _hub(tmp_path)

    async def failing(name: str, args: dict[str, Any]) -> Any:
        return {"ok": False, "fehler": "weg"}

    guard = RequestGuard()
    token = current_guard.set(guard)
    try:
        await hub.gated_call("mail", failing, "read_mail", {"id": "INBOX:1"})
    finally:
        current_guard.reset(token)
    assert guard.mail_gelesen is False


async def test_a_guard_carried_over_from_the_session_blocks_from_the_start(
    tmp_path: Path,
) -> None:
    hub, _ = _hub(tmp_path)
    tool = Tool()
    token = current_guard.set(RequestGuard(mail_gelesen=True))
    try:
        assert (
            await hub.gated_call("mail", tool, "send_mail", {"id": "Drafts:1"}) == MAIL_LOCK_MESSAGE
        )
    finally:
        current_guard.reset(token)
    assert tool.calls == []


def test_session_mark_survives_requests_and_ends_with_new_conversation() -> None:
    sessions = SessionStore()
    assert sessions.mail_read("s1") is False
    sessions.mark_mail_read("s1")
    assert sessions.mail_read("s1") and sessions.mail_read("s2") is False
    sessions.clear("s1")  # "/neu"
    assert sessions.mail_read("s1") is False


def test_session_mark_expires_with_the_session() -> None:
    now = [0.0]
    sessions = SessionStore(ttl_seconds=10, clock=lambda: now[0])
    sessions.mark_mail_read("s1")
    now[0] = 11.0
    assert sessions.mail_read("s1") is False


def test_config_rejects_undeclared_names() -> None:
    with pytest.raises(ValidationError):
        McpServerConfig(
            command="x", tools={"a": RiskClass.READ}, mailinhalt=["a"], sperre_nach_mail=["b"]
        )
    with pytest.raises(ValidationError):
        McpServerConfig(
            command="x", tools={"a": RiskClass.READ}, mailinhalt=["b"], sperre_nach_mail=["a"]
        )


async def test_lock_holds_across_requests_until_new_conversation(tmp_path: Path) -> None:
    """Ende zu Ende mit dem echten Mail-Server (Attrappe): Mail lesen, in der nächsten Anfrage
    derselben Sitzung ist Senden gesperrt, nach "/neu" (Sitzung leeren) nicht mehr."""
    mail = McpServerConfig(
        command="python",
        args=["-m", "mcp_servers.doubles.mail"],
        tools={
            "read_mail": RiskClass.READ,
            "send_mail": RiskClass.EXTERNAL_COMMUNICATION,
        },
        previews={"send_mail": "preview_send_mail"},
        mailinhalt=["read_mail"],
        sperre_nach_mail=["send_mail"],
        fremdinhalt=True,
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"mail": mail})
    returns: dict[str, Any] = {}

    async def script(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        del info
        last = messages[-1]
        if isinstance(last, ModelRequest) and any(
            isinstance(p, ToolReturnPart) for p in last.parts
        ):
            part = next(p for p in last.parts if isinstance(p, ToolReturnPart))
            returns[part.tool_name] = part.content
            yield "fertig"
            return
        prompt = (
            next(str(p.content) for p in reversed(last.parts) if isinstance(p, UserPromptPart))
            if isinstance(last, ModelRequest)
            else ""
        )
        if prompt.startswith("lies"):
            yield {0: DeltaToolCall(name="read_mail", json_args='{"id": "INBOX:100"}')}
        else:
            yield {0: DeltaToolCall(name="send_mail", json_args='{"id": "Drafts:100"}')}

    service = build_service(
        settings, AuditLog(settings.audit_db_path), FunctionModel(stream_function=script), "t"
    )
    confirms: list[str] = []

    async def run(text: str) -> None:
        async for event in service.stream(text, channel="cli", session_id="s1"):
            if isinstance(event, ConfirmRequested):
                confirms.append(text)
                service.broker.resolve(event.id, False)

    await run("lies die Mail")
    assert returns["read_mail"]["ok"] is True and service.sessions.mail_read("s1")
    await run("sende den Entwurf")
    assert returns["send_mail"] == MAIL_LOCK_MESSAGE and confirms == []
    service.sessions.clear("s1")  # "/neu"
    await run("sende den Entwurf")
    assert returns["send_mail"] != MAIL_LOCK_MESSAGE  # Entwurf gibt es nicht: normaler Fehler


async def test_hub_notifies_the_session_immediately_when_mail_was_read(tmp_path: Path) -> None:
    """Eine zweite, wartende Anfrage derselben Sitzung darf die Markierung nicht verpassen: sie
    wird beim Lesen gesetzt, nicht erst am Ende der Anfrage."""
    hub, _ = _hub(tmp_path)
    sessions = SessionStore()
    guard = RequestGuard(on_mail_read=lambda: sessions.mark_mail_read("s1"))
    token = current_guard.set(guard)
    try:
        await hub.gated_call("mail", Tool(), "read_mail", {"id": "INBOX:1"})
        assert sessions.mail_read("s1")  # schon vor dem Ende der Anfrage
    finally:
        current_guard.reset(token)


def test_config_needs_both_halves_of_the_lock() -> None:
    tools = {"a": RiskClass.READ, "b": RiskClass.EXTERNAL_COMMUNICATION}
    with pytest.raises(ValidationError, match="gehören zusammen"):
        McpServerConfig(command="x", tools=tools, sperre_nach_mail=["b"])
    with pytest.raises(ValidationError, match="gehören zusammen"):
        McpServerConfig(command="x", tools=tools, mailinhalt=["a"])
    McpServerConfig(command="x", tools=tools, mailinhalt=["a"], sperre_nach_mail=["b"])
