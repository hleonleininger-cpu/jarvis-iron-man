"""ADR-025: Bestätigung per Stimme je Werkzeug (`voice_confirm`), "Ja, ausführen" für
Unumkehrbares, Frist im Core, kein Ja per Stimme nach Fremdinhalt, Weg im Audit."""

import sqlite3
import threading
import time
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ChatService, ConfirmationBroker, ConfirmRequested, build_service
from jarvis_core.agent.confirmation import ConfirmRequest
from jarvis_core.api import app as api_module
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass

FAKE_SERVER = str(Path(__file__).parent / "fake_mcp_server.py")


def _settings(tmp_path: Path, risk: RiskClass, voice: dict[str, bool] | None = None) -> Settings:
    cal = McpServerConfig(
        command="python",
        args=[FAKE_SERVER, str(tmp_path / "writes.log")],
        tools={"create_event": risk},
        previews={"create_event": "preview_create_event"},
        voice_confirm=voice or {},
    )
    web = McpServerConfig(
        command="python", args=[FAKE_SERVER], tools={"get_weather": RiskClass.READ},
        fremdinhalt=True,
    )  # fmt: skip
    return Settings(data_dir=tmp_path / "data", mcp_servers={"cal": cal, "web": web})


def _client(
    tmp_path: Path, risk: RiskClass, voice: dict[str, bool] | None = None
) -> tuple[TestClient, Settings, ConfirmationBroker]:
    settings = _settings(tmp_path, risk, voice)
    app = create_app(settings, TestModel(call_tools=["create_event"]), "t")
    service: ChatService = app.state.service
    return TestClient(app, base_url="http://127.0.0.1"), settings, service.broker


def _chat_in_thread(client: TestClient) -> threading.Thread:
    def run() -> None:
        with client.stream("POST", "/v1/chat", json={"message": "Fahr runter", "voice": True}) as r:
            for _ in r.iter_lines():
                pass

    thread = threading.Thread(target=run)
    thread.start()
    return thread


def _wait_for_open(broker: ConfirmationBroker) -> ConfirmRequest:
    for _ in range(600):  # bis 30 s: mit parallelen Testläufen startet der Server langsam
        if broker.open_requests():
            return broker.open_requests()[0]
        time.sleep(0.05)
    raise AssertionError("keine Rückfrage")


def _decisions(settings: Settings) -> list[str]:
    with sqlite3.connect(settings.audit_db_path) as conn:
        rows = conn.execute(
            "SELECT decision FROM audit WHERE tool = 'create_event' ORDER BY id"
        ).fetchall()
    return [row[0] for row in rows]


def test_irreversible_by_voice_needs_the_mark_and_the_execute_phrase(tmp_path: Path) -> None:
    client, settings, broker = _client(tmp_path, RiskClass.IRREVERSIBLE, {"create_event": True})
    thread = _chat_in_thread(client)
    request = _wait_for_open(broker)
    assert request.voice_allowed is True
    url = f"/v1/confirm/{request.id}"
    assert client.post(url, json={"approve": True, "via": "voice"}).status_code == 403
    plain = {"approve": True, "via": "voice", "phrase": "bestaetigt"}
    assert client.post(url, json=plain).status_code == 403  # "Ja, bestätigt" reicht nicht
    execute = {"approve": True, "via": "voice", "phrase": "ausfuehren"}
    assert client.post(url, json=execute).status_code == 200
    thread.join(10)
    assert (tmp_path / "writes.log").exists()
    assert _decisions(settings)[-1] == "CONFIRMED_VOICE"  # der Weg steht im Audit


def test_mark_can_forbid_voice_for_reversible_tools(tmp_path: Path) -> None:
    client, settings, broker = _client(
        tmp_path, RiskClass.WRITE_REVERSIBLE, {"create_event": False}
    )
    thread = _chat_in_thread(client)
    request = _wait_for_open(broker)
    url = f"/v1/confirm/{request.id}"
    answer = {"approve": True, "via": "voice", "phrase": "bestaetigt"}
    assert client.post(url, json=answer).status_code == 403
    assert client.post(url, json={"approve": True}).status_code == 200  # Bildschirm geht
    thread.join(10)
    assert _decisions(settings)[-1] == "CONFIRMED"


def test_late_voice_answer_is_refused_by_the_core(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Negativ statt 0,0: unter Windows ist die Uhr grob, "null Sekunden vergangen" wäre möglich
    monkeypatch.setattr(api_module, "VOICE_CONFIRM_SECONDS", -1.0)
    client, _settings_, broker = _client(tmp_path, RiskClass.WRITE_REVERSIBLE)
    thread = _chat_in_thread(client)
    request = _wait_for_open(broker)
    answer = {"approve": True, "via": "voice", "phrase": "bestaetigt"}
    response = client.post(f"/v1/confirm/{request.id}", json=answer)
    assert response.status_code == 403 and "spät" in response.json()["detail"]
    client.post(f"/v1/confirm/{request.id}", json={"approve": False})
    thread.join(10)


@pytest.mark.anyio
async def test_no_voice_after_foreign_content_in_the_same_request(tmp_path: Path) -> None:
    """Erst Webinhalt lesen, dann schreiben: diese Rückfrage nur am Bildschirm (Fremdinhalt
    könnte das Modell gesteuert haben)."""
    settings = _settings(tmp_path, RiskClass.WRITE_REVERSIBLE)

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
            yield {0: DeltaToolCall(name="get_weather", json_args='{"ort": "Dortmund"}')}
        elif "create_event" not in done:
            yield {0: DeltaToolCall(name="create_event", json_args='{"titel": "x"}')}
        else:
            yield "fertig"

    service = build_service(
        settings, AuditLog(settings.audit_db_path), FunctionModel(stream_function=stream_fn), "t"
    )
    seen: list[bool] = []
    async for event in service.stream("Lies und trag ein", channel="voice"):
        if isinstance(event, ConfirmRequested):
            seen.append(event.voice_allowed)
            service.broker.resolve(event.id, False)
    assert seen == [False]

    plain = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(call_tools=["create_event"]), "t"
    )
    async for event in plain.stream("Trag ein", channel="voice"):
        if isinstance(event, ConfirmRequested):
            seen.append(event.voice_allowed)
            plain.broker.resolve(event.id, False)
    assert seen == [False, True]  # ohne Fremdinhalt wie bisher


def test_voice_confirm_only_for_declared_tools() -> None:
    with pytest.raises(ValidationError, match="voice_confirm"):
        McpServerConfig(command="python", tools={"a": RiskClass.READ}, voice_confirm={"b": True})
