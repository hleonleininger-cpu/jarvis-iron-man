"""Bildschirm und Kamera nur am Gerät selbst, nie vom Handy oder einem anderen Gerät im Tailnet, auf
allen Wegen: feste Befehle, Modell, Pilot, "Was hast du gesagt?" und der gemeinsame Verlauf."""

import json
import sqlite3
import threading
import time
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models import Model
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, DeltaToolCalls, FunctionModel
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ChatService, ConfirmRequested, TextDelta, build_service
from jarvis_core.agent.befehle import prospects_text
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.mcp_hub.hub import AWAY_MESSAGE, RequestGuard, current_guard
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
        tools={
            "read_controls": RiskClass.READ,
            "pilot_steps": RiskClass.WRITE_LOCAL,
            "list_flows": RiskClass.READ,
            "run_steps": RiskClass.WRITE_REVERSIBLE,
        },
        previews={"run_steps": "preview_run_steps"},
        eingabe=True,
    )
    calendar = McpServerConfig(
        command="python",
        args=[fake],
        tools={"create_event": RiskClass.WRITE_REVERSIBLE},
        previews={"create_event": "preview_create_event"},
    )
    pc = McpServerConfig(
        command="python",
        args=[fake],
        tools={
            "run_windows_command": RiskClass.IRREVERSIBLE,
            "run_mac_command": RiskClass.IRREVERSIBLE,
            "open_app": RiskClass.WRITE_LOCAL,
        },
    )
    servers = {"screen": screen, "camera": camera, "input": pilot, "calendar": calendar, "pc": pc}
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


def _script(*calls: tuple[str, dict[str, object]], answer: str = "Fertig.") -> FunctionModel:
    """Ruft die Werkzeuge der Reihe nach auf und antwortet dann."""

    async def stream(
        messages: list[ModelMessage], info: AgentInfo
    ) -> AsyncIterator[str | DeltaToolCalls]:
        del info
        done = sum(part.part_kind == "tool-return" for m in messages for part in m.parts)
        if done < len(calls):
            name, args = calls[done]
            yield {0: DeltaToolCall(name, json.dumps(args), tool_call_id=f"c{done}")}
        else:
            yield answer

    return FunctionModel(stream_function=stream)


async def _retell(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
    """Erzählt nach, was im Verlauf steht."""
    del info
    yield "Da stand: Kontoauszug." if "Kontoauszug" in str(messages) else "Nichts bekannt."


@pytest.mark.anyio
async def test_an_answer_drawn_from_what_was_seen_stays_here(tmp_path: Path) -> None:
    """Die Folgefrage am Rechner sieht selbst nicht hin, erzählt aber aus dem Verlauf nach."""
    first = _service(tmp_path, TestModel(custom_output_text="MODELL", call_tools=["read_screen"]))
    await _say(first, "Erledige das bitte mit deinen Werkzeugen", local=True)
    service = _service(tmp_path / "zwei", FunctionModel(stream_function=_retell))
    service.sessions = first.sessions
    for question in ("Fass das noch einmal kurz zusammen", "Und noch kürzer bitte"):
        told, _ = await _say(service, question, local=True)
        assert "Kontoauszug" in told
    again, _ = await _say(service, "Was hast du gesagt?", local=True)
    assert "Kontoauszug" in again  # am Rechner wie bisher
    again, _ = await _say(service, "Was hast du gesagt?", local=False)
    assert again == AWAY_MESSAGE
    told, _ = await _say(service, "Fass das noch einmal kurz zusammen", local=False)
    assert told == "Nichts bekannt."


@pytest.mark.anyio
async def test_the_phone_keeps_the_harmless_part_of_the_conversation(tmp_path: Path) -> None:
    looks: list[str] = []

    async def answer(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        del info
        looks.append(str(messages))
        yield "Gut."

    service = _service(tmp_path, FunctionModel(stream_function=answer))
    await _say(service, "Erzähl mir etwas über Zitronen", local=False)
    look = _service(tmp_path / "zwei", _script(("read_screen", {})))
    look.sessions = service.sessions
    await _say(look, "Erledige das bitte mit deinen Werkzeugen", local=True)
    await _say(service, "Erzähl mir etwas über Melonen", local=False)
    assert "Kontoauszug" in str(service.sessions.history("s"))
    assert "Zitronen" in looks[1] and "Kontoauszug" not in looks[1]


@pytest.mark.anyio
async def test_a_list_read_from_the_screen_is_no_choice_for_the_phone(tmp_path: Path) -> None:
    """ "Nummer 1" greift auf die letzte Antwort zurück, ohne Modell."""
    listed = prospects_text(
        {
            "ok": True,
            "ort": "Dortmund",
            "branche": "restaurant",
            "betriebe": [{"name": "Kontoauszug"}],
            "stand": "2026-12-24",
            "quelle": "OpenStreetMap",
        }
    )
    service = _service(tmp_path, _script(("read_screen", {}), answer=listed))
    service.hub._servers["forge"] = McpServerConfig(  # pyright: ignore[reportPrivateUsage]
        command="python",
        args=[str(Path(__file__).parent / "fake_mcp_server.py")],
        tools={"claude_task": RiskClass.WRITE_REVERSIBLE},
    )
    await _say(service, "Erledige das bitte mit deinen Werkzeugen", local=True)
    phone, _ = await _say(service, "Bau eine Seite für Nummer 1", local=False)
    assert "Kontoauszug" not in phone
    here, _ = await _say(service, "Bau eine Seite für Nummer 1", local=True)
    assert "Kontoauszug" in here
    again, _ = await _say(service, "Was hast du gesagt?", local=False)
    assert again == AWAY_MESSAGE


@pytest.mark.anyio
async def test_the_phone_confirms_steps_without_reading_the_window(tmp_path: Path) -> None:
    steps: dict[str, object] = {
        "fenster": "Editor",
        "schritte": [{"aktion": "klick", "element": "1"}],
    }
    for local in (True, False):
        service = _service(tmp_path / str(local), _script(("run_steps", steps), ("list_flows", {})))
        previews: list[str] = []
        async for event in service.stream(
            "Klick bitte an", channel="api", session_id="s", local=local
        ):
            if isinstance(event, ConfirmRequested):
                previews.append(event.preview)
                service.broker.resolve(event.id, True)
        assert len(previews) == 1 and "Editor" in previews[0]
        assert ("Kontoauszug" in previews[0]) is local
        history = str(service.sessions.history("s"))
        assert "Ablauf eins" in history and ("Kontoauszug" in history) is local
        assert "_fern" not in history


SHOWING: list[list[tuple[str, dict[str, object]]]] = [
    [("read_screen", {}), ("create_event", {"titel": "Kontoauszug"})],
    [("run_steps", {"fenster": "Editor", "schritte": []})],
    [("run_windows_command", {"befehl": "Get-Content Kontoauszug.txt"})],
    [("run_mac_command", {"befehl": "cat Kontoauszug.txt"})],
]


@pytest.mark.parametrize("calls", SHOWING)
def test_the_event_stream_shows_the_phone_no_preview_of_what_was_seen(
    tmp_path: Path, calls: list[tuple[str, dict[str, object]]]
) -> None:
    app = create_app(_settings(tmp_path), _script(*calls), "t")
    service: ChatService = app.state.service
    service.set_screen(True, "test")
    base = "http://127.0.0.1"
    heard: dict[str, list[str]] = {"phone": [], "here": []}
    with TestClient(app, base_url=base) as here:
        phone = TestClient(app, base_url=base, client=PHONE)

        def listen(name: str, client: TestClient) -> None:
            with client.stream("GET", "/v1/events") as response:
                for line in response.iter_lines():
                    heard[name].append(line)
                    if line == "event: stop":
                        return

        def ask() -> None:
            here.post("/v1/chat", json={"message": "Erledige das bitte mit deinen Werkzeugen"})

        chat = threading.Thread(target=ask)
        early = threading.Thread(target=listen, args=("phone", phone))
        early.start()
        chat.start()
        for _ in range(200):
            if service.broker.open_requests():
                break
            time.sleep(0.05)
        request = service.broker.open_requests()[0]
        late = threading.Thread(target=listen, args=("phone", phone))  # erst danach verbunden
        local = threading.Thread(target=listen, args=("here", here))
        late.start()
        local.start()
        time.sleep(0.5)
        refused = phone.post(f"/v1/confirm/{request.id}", json={"approve": True})
        approved = here.post(f"/v1/confirm/{request.id}", json={"approve": True})
        chat.join(20)
        here.post("/v1/stop")
        for thread in (early, late, local):
            thread.join(20)
    assert "Kontoauszug" in request.preview
    assert refused.status_code == 403 and "Kontoauszug" not in refused.text
    assert approved.status_code == 200
    assert "event: confirm" in heard["here"] and "Kontoauszug" in str(heard["here"])
    assert "event: stop" in heard["phone"]
    assert "event: confirm" not in heard["phone"] and "Kontoauszug" not in str(heard["phone"])


@pytest.mark.anyio
@pytest.mark.parametrize("channel", ["api", "voice"])
@pytest.mark.parametrize("tool", ["run_windows_command", "run_mac_command"])
async def test_free_commands_run_only_for_this_device(
    tmp_path: Path, tool: str, channel: str
) -> None:
    """Masters Entscheidung vom 25.12.2026: auch mit Ja nicht von einem anderen Gerät."""
    model = _script((tool, {"befehl": "Get-Clipboard"}), ("open_app", {"name": "Editor"}))
    away = _service(tmp_path / "fern", model)
    _, asked = await _say(away, "Erledige das bitte mit deinen Werkzeugen", False, channel)
    history = str(away.sessions.history("s"))
    assert asked == 0 and "Kontoauszug" not in history
    assert "Freie Befehle gibt es nur am Gerät selbst" in history
    assert "Editor wird geöffnet" in history  # normale Befehle gehen weiter
    assert _audit(tmp_path / "fern", tool) == [("DENY", "blocked")]

    here = _service(tmp_path / "hier", model)
    _, asked = await _say(here, "Erledige das bitte mit deinen Werkzeugen", True, channel)
    assert asked == 1 and "Kontoauszug" in str(here.sessions.history("s"))
    again, _ = await _say(here, "Was hast du gesagt?", local=False)
    assert ONLY_HERE in again  # die Ausgabe kann die Zwischenablage sein


@pytest.mark.anyio
@pytest.mark.parametrize("tool", ["run_windows_command", "run_mac_command"])
async def test_free_commands_are_refused_on_every_way_to_the_tool(
    tmp_path: Path, tool: str
) -> None:
    """Auch wenn jarvis.toml sie einmal ohne Rückfrage erlaubt."""
    for risk in (RiskClass.READ, RiskClass.IRREVERSIBLE):
        hub = _service(tmp_path / str(risk)).hub
        hub._servers["pc"].tools[tool] = risk  # pyright: ignore[reportPrivateUsage]
        token = current_guard.set(RequestGuard(fern=True))
        try:
            async with hub:
                args = {"befehl": "Get-Clipboard"}
                answers = [
                    await hub.call_confirmed(tool, args),
                    await hub.read_tool(tool, args),
                    await hub.call_internal_args(tool, args),
                ]
        finally:
            current_guard.reset(token)
        assert "Freie Befehle" in answers[0] and answers[1:] == [None, None]


TERMIN: dict[str, object] = {"titel": "Zahnarzt"}
ARGS: dict[str, dict[str, object]] = {
    "create_event": TERMIN,
    "run_steps": {"fenster": "Editor", "schritte": []},
}


async def _only_here(service: ChatService, said: str) -> list[tuple[str, bool]]:
    """(Werkzeug, "zählt das Ja nur am Gerät?") je Rückfrage; jede bekommt ein Ja."""
    asked: list[tuple[str, bool]] = []
    async for event in service.stream(said, channel="api", session_id="s", local=True):
        if isinstance(event, ConfirmRequested):
            waiting = {r.id: r for r in service.broker.open_requests()}
            asked.append((event.tool, waiting[event.id].only_here))
            assert service.broker.resolve(event.id, True)
    return asked


@pytest.mark.anyio
async def test_a_later_harmless_question_reaches_the_phone_again(tmp_path: Path) -> None:
    """Masters Entscheidung vom 26.12.2026: Nur die Anfrage, in der hingesehen wurde, bleibt am
    Gerät. Verlauf und "Was hast du gesagt?" bleiben für andere Geräte gesperrt."""
    service = _service(tmp_path, TestModel(custom_output_text="MODELL", call_tools=["read_screen"]))
    await _say(service, "Erledige das bitte mit deinen Werkzeugen", True)

    # _script zählt die Werkzeugantworten im Verlauf mit: der erste Aufruf ist schon geschehen.
    model = _script(("read_screen", {}), ("create_event", TERMIN), answer="Kontoauszug notiert")
    service._model = model  # pyright: ignore[reportPrivateUsage]
    assert await _only_here(service, "Trag bitte den Zahnarzt ein") == [("create_event", False)]

    text, _ = await _say(service, "Was hast du gesagt?", local=False)
    assert ONLY_HERE in text and "Kontoauszug" not in text


@pytest.mark.anyio
@pytest.mark.parametrize("tool", ["create_event", "run_steps"])
async def test_a_question_in_the_looking_request_stays_here(tmp_path: Path, tool: str) -> None:
    service = _service(tmp_path, _script(("read_screen", {}), (tool, ARGS[tool])))
    asked = await _only_here(service, "Erledige das bitte mit deinen Werkzeugen")
    assert asked == [(tool, True)]


@pytest.mark.anyio
async def test_mouse_and_keyboard_stay_here_after_an_earlier_look(tmp_path: Path) -> None:
    service = _service(tmp_path, TestModel(custom_output_text="MODELL", call_tools=["read_screen"]))
    await _say(service, "Erledige das bitte mit deinen Werkzeugen", True)
    service._model = _script(("read_screen", {}), ("run_steps", ARGS["run_steps"]))  # pyright: ignore[reportPrivateUsage]
    assert await _only_here(service, "Mach das bitte am Bildschirm") == [("run_steps", True)]
