"""M4.8: Bildschirm-Schalter im Core (Sperre je Server im Hub, "Bildschirm aus" ohne Modell,
Not-Aus schaltet aus, Einschalten nur am PC) und die Fremdinhalt-Regel für Werkzeuge mit Netz."""

import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ChatService, ConfirmRequested, TextDelta, build_service
from jarvis_core.agent.service import screen_switch_request
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass
from jarvis_core.status import StatusEvent

FAKE_SERVER = str(Path(__file__).parent / "fake_mcp_server.py")


def _settings(tmp_path: Path) -> Settings:
    screen = McpServerConfig(
        command="python", args=[FAKE_SERVER], tools={"get_weather": RiskClass.READ},
        requires="screen", fremdinhalt=True,
    )  # fmt: skip
    return Settings(data_dir=tmp_path / "data", mcp_servers={"screen": screen})


def _rows(settings: Settings) -> list[tuple[str, str]]:
    with sqlite3.connect(settings.audit_db_path) as conn:
        return conn.execute(
            "SELECT tool, decision || '/' || status FROM audit WHERE tool IS NOT NULL ORDER BY id"
        ).fetchall()


@pytest.mark.anyio
async def test_reading_without_model_also_needs_the_switch(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(call_tools=[]), "t"
    )
    service.set_screen(True, "test")
    async with service.hub:  # der Server läuft noch, dann geht der Schalter aus
        assert await service.hub.read_tool("get_weather", {"ort": "Bonn"}) is not None
        service.hub.screen_enabled = False
        assert await service.hub.read_tool("get_weather", {"ort": "Bonn"}) is None
    assert _rows(settings)[-1] == ("get_weather", "DENY/blocked")


@pytest.mark.anyio
async def test_screen_servers_only_run_while_the_switch_is_on(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(call_tools=["get_weather"]), "t"
    )
    events: list[StatusEvent] = []
    with service.status.listen() as queue:
        [e async for e in service.stream("Was steht da?", channel="cli")]
        service.set_screen(True, "test")
        [e async for e in service.stream("Was steht da?", channel="cli")]
        while not queue.empty():
            events.append(queue.get_nowait())
    rows = _rows(settings)
    assert ("get_weather", "DENY/blocked") in rows  # Schalter aus: nie aufgerufen
    assert rows[-1] == ("get_weather", "ALLOW/ok")
    assert ("screen_switch", "ALLOW/on") in rows
    eye = [e.data["on"] for e in events if e.kind == "screen_read"]
    assert eye == [True, False]  # Augensymbol nur während des Lesens
    assert StatusEvent("screen_switch", {"on": True}) in events


@pytest.mark.anyio
async def test_screen_off_phrase_works_without_model(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "t")
    service.set_screen(True)
    events = [e async for e in service.stream("Jarvis, Bildschirm aus!", channel="voice")]
    assert service.hub.screen_enabled is False
    assert any(isinstance(e, TextDelta) and "aus" in e.text for e in events)
    assert screen_switch_request("bildschirm ausschalten") is False
    assert screen_switch_request("Hey Ultron. Bildschirmlesen an.") is True
    assert screen_switch_request("Altron, Bildschirm lesen wieder an") is True
    assert screen_switch_request("Mach bitte den Bildschirm aus und lies weiter") is None


@pytest.mark.anyio
async def test_master_switches_by_sentence_and_the_choice_survives_a_restart(
    tmp_path: Path,
) -> None:
    settings = _settings(tmp_path)
    audit = AuditLog(settings.audit_db_path)
    service = build_service(settings, audit, TestModel(), "t")
    assert service.hub.screen_enabled is False  # ohne Masters Satz bleibt es aus

    _ = [e async for e in service.stream("Hey Ultron, Bildschirm lesen an", channel="voice")]
    assert service.hub.screen_enabled is True
    assert build_service(settings, audit, TestModel(), "t").hub.screen_enabled is True

    _ = [e async for e in service.stream("Hey Ultron, Bildschirm lesen aus", channel="voice")]
    assert service.hub.screen_enabled is False
    assert build_service(settings, audit, TestModel(), "t").hub.screen_enabled is False


@pytest.mark.anyio
@pytest.mark.parametrize(("channel", "local"), [("nacht", True), ("api", False), ("voice", False)])
async def test_only_master_at_his_own_computer_switches_on(
    tmp_path: Path, channel: str, local: bool
) -> None:
    settings = _settings(tmp_path)
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "t")
    stream = service.stream("Bildschirm lesen an", channel=channel, local=local)
    events = [e async for e in stream]
    assert service.hub.screen_enabled is False
    assert any(isinstance(e, TextDelta) and "nur" in e.text for e in events)


def test_the_phone_cannot_switch_on_by_sentence(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    app = create_app(settings, TestModel(), "t")
    service: ChatService = app.state.service
    remote = TestClient(app, base_url="http://127.0.0.1", client=("100.64.0.7", 4000))
    said = {"message": "Bildschirm lesen an"}
    assert remote.post("/v1/chat", json=said).status_code == 200
    assert service.hub.screen_enabled is False
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.post("/v1/chat", json=said).status_code == 200
        assert service.hub.screen_enabled is True


def test_api_switch_and_emergency_stop(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    app = create_app(settings, TestModel(), "t")
    service: ChatService = app.state.service
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.post("/v1/screen", json={"on": True}).json()["an"] is True
        assert service.hub.screen_enabled is True
        client.post("/v1/stop")
        assert service.hub.screen_enabled is False  # Not-Aus: sicherer Zustand
    remote = TestClient(app, base_url="http://127.0.0.1", client=("100.64.0.7", 4000))
    assert remote.post("/v1/screen", json={"on": True}).status_code == 403  # Handy: nur aus
    assert remote.post("/v1/screen", json={"on": False}).status_code == 200


@pytest.mark.anyio
async def test_network_tools_ask_after_foreign_content(tmp_path: Path) -> None:
    """Erst Bildschirm lesen, dann ins Netz: das braucht eine Rückfrage (Fremdinhalt-Regel)."""
    screen = McpServerConfig(
        command="python", args=[FAKE_SERVER], tools={"get_weather": RiskClass.READ},
        fremdinhalt=True,
    )  # fmt: skip
    web = McpServerConfig(
        command="python", args=[FAKE_SERVER, str(tmp_path / "w.log")],
        tools={"create_event": RiskClass.READ}, netz=True,
    )  # fmt: skip
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"screen": screen, "web": web})

    async def stream_fn(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | dict[int, DeltaToolCall]]:
        del info
        done = [
            part.tool_name
            for message in messages
            if isinstance(message, ModelRequest)
            for part in message.parts
            if isinstance(part, ToolReturnPart)
        ]
        if not done:
            yield {0: DeltaToolCall(name="get_weather", json_args='{"ort": "x"}')}
        elif len(done) == 1:
            yield {0: DeltaToolCall(name="create_event", json_args='{"titel": "geheim"}')}
        else:
            yield "fertig"

    service = build_service(
        settings, AuditLog(settings.audit_db_path), FunctionModel(stream_function=stream_fn), "t"
    )
    asked: list[str] = []
    async for event in service.stream("Lies und such", channel="cli"):
        if isinstance(event, ConfirmRequested):
            asked.append(event.tool)
            service.broker.resolve(event.id, False)
    assert asked == ["create_event"]  # sonst READ ohne Rückfrage
    assert not (tmp_path / "w.log").exists()


def _vision_settings(tmp_path: Path) -> Settings:
    screen = McpServerConfig(
        command="python", args=[FAKE_SERVER], tools={"read_screen": RiskClass.READ},
        requires="screen", fremdinhalt=True,
    )  # fmt: skip
    return Settings(data_dir=tmp_path / "data", mcp_servers={"screen": screen})


@pytest.mark.anyio
async def test_the_screen_question_needs_the_switch_and_no_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = _vision_settings(tmp_path)
    model = TestModel(call_tools=[], custom_output_text="vom Modell")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "t")
    asked: list[tuple[str, dict[str, object]]] = []
    result: dict[str, object] = {"ok": True, "bild": "Ein Editor mit Notizen."}

    async def read_tool(tool: str, args: dict[str, object], limit_seconds: float | None = None):
        asked.append((tool, args))
        return result

    monkeypatch.setattr(service.hub, "read_tool", read_tool)

    async def ask() -> str:
        events = [e async for e in service.stream("Was ist auf meinem Bildschirm?", channel="cli")]
        return "".join(e.text for e in events if isinstance(e, TextDelta))

    assert "Schalter ist aus" in await ask() and asked == []
    service.set_screen(True, "test")
    with service.status.listen() as queue:
        assert await ask() == "Ein Editor mit Notizen."
        events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert asked == [("read_screen", {"bereich": "bildschirm"})]
    assert [e.data["on"] for e in events if e.kind == "screen_read"] == [True, False]

    result = {"ok": False, "fehler": "Ein sichtbares Fenster steht auf der Sperrliste."}
    assert "Sperrliste" in await ask()
    result = {"ok": True, "text": "nur Text, kein Bildmodell"}
    assert await ask() == "vom Modell"
