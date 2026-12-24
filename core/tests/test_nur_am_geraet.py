"""Bildschirm und Kamera nur am Gerät selbst, nie vom Handy oder einem anderen Gerät im Tailnet, auf
allen Wegen: feste Befehle, Modell, Pilot, "Was hast du gesagt?" und der gemeinsame Verlauf."""

import sqlite3
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, FunctionModel
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ChatService, ConfirmRequested, TextDelta, build_service
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.policy import RiskClass

SEEN = ("Kontoauszug", "Stift", "Rechnung")
ONLY_HERE = "nur am Gerät selbst"
PHONE = ("100.64.0.7", 50000)


def _settings(tmp_path: Path) -> Settings:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    screen = McpServerConfig(
        command="python", args=[fake], tools={"read_screen": RiskClass.READ}, requires="screen"
    )
    camera = McpServerConfig(
        command="python",
        args=[fake],
        tools={
            "look_at_camera": RiskClass.WRITE_REVERSIBLE,
            "scan_document": RiskClass.WRITE_REVERSIBLE,
        },
        previews={"look_at_camera": "preview_look_at_camera"},
    )
    pilot = McpServerConfig(
        command="python",
        args=[fake],
        tools={"read_controls": RiskClass.READ, "pilot_steps": RiskClass.WRITE_LOCAL},
        eingabe=True,
    )
    servers = {"screen": screen, "camera": camera, "input": pilot}
    return Settings(data_dir=tmp_path / "data", mcp_servers=servers)


def _service(tmp_path: Path, model: Model | None = None) -> ChatService:
    settings = _settings(tmp_path)
    model = model or TestModel(custom_output_text="MODELL", call_tools=[])
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "t")
    service.set_screen(True, "test")
    return service


async def _say(
    service: ChatService, said: str, local: bool, channel: str = "api"
) -> tuple[str, int]:
    """(Antwort, Zahl der Rückfragen); jede Rückfrage bekommt ein Ja."""
    text, asked = "", 0
    async for event in service.stream(said, channel=channel, session_id="s", local=local):
        if isinstance(event, TextDelta):
            text += event.text
        if isinstance(event, ConfirmRequested):
            asked += 1
            assert service.broker.resolve(event.id, True)
    return text, asked


def _audit(tmp_path: Path, tool: str) -> list[tuple[str, str]]:
    with sqlite3.connect(Settings(data_dir=tmp_path / "data").audit_db_path) as conn:
        query = "SELECT decision, status FROM audit WHERE tool = ? ORDER BY id"
        return conn.execute(query, (tool,)).fetchall()


@pytest.mark.anyio
@pytest.mark.parametrize("channel", ["api", "voice"])
@pytest.mark.parametrize(
    ("said", "tool", "seen"),
    [
        ("Was ist auf meinem Bildschirm?", "read_screen", "Kontoauszug"),
        ("Was halte ich in der Hand?", "look_at_camera", "Stift"),
        ("Scann das Blatt", "scan_document", "Rechnung"),
    ],
)
async def test_a_fixed_command_works_here_but_not_from_the_phone(
    tmp_path: Path, channel: str, said: str, tool: str, seen: str
) -> None:
    service = _service(tmp_path)
    text, asked = await _say(service, said, local=False, channel=channel)
    assert ONLY_HERE in text and seen not in text
    assert asked == 0  # sonst bestätigte das Handy sein eigenes Foto
    assert _audit(tmp_path, tool) == [("DENY", "blocked")]
    text, _ = await _say(service, said, local=True, channel=channel)
    assert seen in text


@pytest.mark.anyio
@pytest.mark.parametrize(
    "tool", ["read_screen", "look_at_camera", "scan_document", "read_controls"]
)
async def test_the_model_cannot_look_for_the_phone_either(tmp_path: Path, tool: str) -> None:
    for local in (False, True):
        model = TestModel(custom_output_text="MODELL", call_tools=[tool])
        service = _service(tmp_path / str(local), model)
        _, asked = await _say(service, "Erledige das bitte mit deinen Werkzeugen", local)
        history = str(service.sessions.history("s"))
        assert any(word in history for word in SEEN) is local
        assert local or (asked == 0 and ONLY_HERE in history)


@pytest.mark.anyio
async def test_typing_still_works_from_afar_but_shows_no_window(tmp_path: Path) -> None:
    """Vom Mac: "Schreib in den Editor am PC: ..." kommt beim PC genau so an."""
    text, _ = await _say(_service(tmp_path), "Schreib in den Editor: Hallo", local=False)
    assert text.startswith("Steht in ")
    model = TestModel(custom_output_text="MODELL", call_tools=["pilot_steps"])
    service = _service(tmp_path / "modell", model)
    await _say(service, "Erledige das bitte mit deinen Werkzeugen", local=False)
    history = str(service.sessions.history("s"))
    assert "ausgeführt" in history and "Kontoauszug" not in history


@pytest.mark.anyio
@pytest.mark.parametrize("said", ["Was ist auf meinem Bildschirm?", "Was halte ich in der Hand?"])
async def test_the_phone_does_not_get_it_by_asking_again(tmp_path: Path, said: str) -> None:
    service = _service(tmp_path)
    seen, _ = await _say(service, said, local=True)
    again, _ = await _say(service, "Was hast du gesagt?", local=False)
    assert ONLY_HERE in again and not any(word in again for word in SEEN)
    # Am Gerät selbst geht es weiter, auch nach der Frage vom Handy.
    await _say(service, said, local=True)
    again, _ = await _say(service, "Was hast du gesagt?", local=True)
    assert again == seen
    again, _ = await _say(service, "Was hast du gesagt?", local=False)  # auch die Wiederholung
    assert ONLY_HERE in again


@pytest.mark.anyio
async def test_the_shared_conversation_hides_what_was_seen(tmp_path: Path) -> None:
    """HUD und Handy teilen sich ein Gespräch: nach einem Blick auf den Bildschirm bekommt das Modell
    für das Handy den Verlauf nicht mehr."""
    looks: list[str] = []

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        del info
        looks.append(str(messages))
        yield "Gut."

    model = TestModel(custom_output_text="MODELL", call_tools=["read_screen"])
    service = _service(tmp_path, model)
    await _say(service, "Erledige das bitte mit deinen Werkzeugen", local=True)
    watching = _service(tmp_path / "zwei", FunctionModel(stream_function=answer))
    watching.sessions = service.sessions
    await _say(watching, "Erzähl mir etwas über Zitronen", local=False)
    await _say(watching, "Erzähl mir etwas über Melonen", local=True)
    assert "Kontoauszug" not in looks[0] and "Kontoauszug" in looks[1]


@pytest.mark.anyio
async def test_an_ordinary_conversation_stays_shared(tmp_path: Path) -> None:
    service = _service(tmp_path)
    await _say(service, "Erzähl mir etwas über Zitronen", local=True)
    again, _ = await _say(service, "Was hast du gesagt?", local=False)
    assert again == "MODELL"


def test_the_phone_is_refused_on_both_addresses(tmp_path: Path) -> None:
    model = TestModel(custom_output_text="MODELL", call_tools=[])
    app = create_app(_settings(tmp_path), model, "t")
    app.state.service.set_screen(True, "test")
    base = "http://127.0.0.1"
    with TestClient(app, base_url=base) as here:
        phone = TestClient(app, base_url=base, client=PHONE)
        for said in ("Was ist auf meinem Bildschirm?", "Was halte ich in der Hand?"):
            for body in ({"message": said}, {"message": said, "voice": True}):
                answer = phone.post("/v1/chat", json=body).text
                assert ONLY_HERE in answer and not any(word in answer for word in SEEN)
            answer = phone.post("/v1/ask", json={"text": said}).json()
            assert ONLY_HERE in answer["antwort"] and answer["bestaetigung_noetig"] is False
        look = {"message": "Was ist auf meinem Bildschirm?"}
        assert "Kontoauszug" in here.post("/v1/chat", json=look).text
