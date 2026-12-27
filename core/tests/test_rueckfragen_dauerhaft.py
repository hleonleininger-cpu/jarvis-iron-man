"""S3 (ADR-046, ADR-047): Rückfragen überdauern einen Neustart, gelten danach nie als Ja, und eine
wiederholte Nachricht mit derselben Anfrage-Nummer läuft nicht noch einmal."""

import asyncio
import json
import sqlite3
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import (
    ChatService,
    ConfirmationBroker,
    ConfirmRequest,
    ConfirmRequested,
    Notice,
)
from jarvis_core.api import create_app
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass

pytestmark = pytest.mark.anyio

FAKE_SERVER = str(Path(__file__).parent / "fake_mcp_server.py")
SAID = "Trag am Montag 15 Uhr Zahnarzt ein"
LEDGER = "rueckfragen.json"


def _settings(tmp_path: Path) -> Settings:
    cfg = McpServerConfig(
        command="python",
        args=[FAKE_SERVER, str(tmp_path / "writes.log")],
        tools={"get_weather": RiskClass.READ, "create_event": RiskClass.WRITE_REVERSIBLE},
        previews={"create_event": "preview_create_event"},
    )
    return Settings(data_dir=tmp_path / "data", mcp_servers={"cal": cfg})


def _app(settings: Settings, model: TestModel | None = None) -> FastAPI:
    return create_app(settings, model or TestModel(call_tools=["create_event"]), "test")


def _client(app: FastAPI, address: str = "127.0.0.1") -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1", client=(address, 5000))


def _writes(tmp_path: Path) -> list[str]:
    path = tmp_path / "writes.log"
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _chat_rows(settings: Settings) -> int:
    with sqlite3.connect(settings.audit_db_path) as conn:
        return conn.execute("SELECT COUNT(*) FROM audit WHERE tool IS NULL").fetchone()[0]


def _listed(client: TestClient) -> list[dict[str, object]]:
    response = client.get("/v1/confirm")
    assert response.status_code == 200
    return response.json()["rueckfragen"]


async def _until_asked(service: ChatService) -> tuple[asyncio.Task[list[object]], str]:
    """Startet eine Anfrage und wartet, bis ihre Rückfrage offen ist."""
    events: list[object] = []
    asked: asyncio.Future[str] = asyncio.get_running_loop().create_future()

    async def consume() -> list[object]:
        async for event in service.stream(SAID, channel="api"):
            events.append(event)
            if isinstance(event, ConfirmRequested):
                asked.set_result(event.id)
        return events

    task = asyncio.create_task(consume())
    return task, await asyncio.wait_for(asked, 30)


async def _drop(task: "asyncio.Task[list[object]]") -> None:
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task


async def test_open_question_is_stored_without_content(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    app = _app(settings)
    task, request_id = await _until_asked(app.state.service)

    [entry] = _listed(_client(app))
    assert (entry["id"], entry["status"], entry["antwort_noetig"]) == (request_id, "offen", True)
    assert entry["tool"] == "create_event"
    stored = (settings.data_dir / LEDGER).read_text(encoding="utf-8")
    assert request_id in stored
    for secret in ("Zahnarzt", "Neuer Termin", "Anlegen"):
        assert secret not in stored
    await _drop(task)


async def test_after_restart_a_yes_does_nothing_and_says_so(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    old = _app(settings)
    task, request_id = await _until_asked(old.state.service)

    client = _client(_app(settings))  # neuer Prozess, die alte Frage liegt nur noch in der Datei
    [entry] = _listed(client)
    assert (entry["id"], entry["status"], entry["antwort_noetig"]) == (
        request_id,
        "neustart",
        False,
    )
    response = client.post(f"/v1/confirm/{request_id}", json={"approve": True})
    assert response.status_code == 410
    assert "nichts" in response.json()["detail"]
    assert _writes(tmp_path) == []
    await _drop(task)
    assert _writes(tmp_path) == []


async def test_dropped_connection_closes_the_question(tmp_path: Path) -> None:
    app = _app(_settings(tmp_path))
    task, request_id = await _until_asked(app.state.service)
    await _drop(task)

    client = _client(app)
    [entry] = _listed(client)
    assert (entry["status"], entry["antwort_noetig"]) == ("abgebrochen", False)
    assert client.post(f"/v1/confirm/{request_id}", json={"approve": True}).status_code == 410
    assert _writes(tmp_path) == []


async def test_answered_question_stays_answered(tmp_path: Path) -> None:
    app = _app(_settings(tmp_path))
    task, request_id = await _until_asked(app.state.service)
    app.state.service.broker.resolve(request_id, True)
    await task

    client = _client(app)
    [entry] = _listed(client)
    assert (entry["status"], entry["antwort_noetig"]) == ("beantwortet", False)
    assert client.post(f"/v1/confirm/{request_id}", json={"approve": True}).status_code == 404
    assert len(_writes(tmp_path)) == 1


async def test_late_yes_counts_as_no_answer_even_if_the_timer_slept(tmp_path: Path) -> None:
    """Ruht der Rechner, steht die Uhr des Zeitgebers; die Wanduhr entscheidet mit."""
    now = [1000.0]
    app = _app(_settings(tmp_path))
    service: ChatService = app.state.service
    service.broker.clock = lambda: now[0]
    task, request_id = await _until_asked(service)
    now[0] += 3600

    client = _client(app)
    assert client.post(f"/v1/confirm/{request_id}", json={"approve": True}).status_code == 410
    events = await asyncio.wait_for(task, 30)
    assert any(isinstance(e, Notice) and "Keine Antwort" in e.message for e in events)
    assert _writes(tmp_path) == []
    assert _listed(client)[0]["status"] == "abgelaufen"


async def test_broker_without_timeout_keeps_accepting_late_answers() -> None:
    now = [0.0]
    broker = ConfirmationBroker(timeout=None)
    broker.clock = lambda: now[0]

    def answer(request_id: str) -> None:
        now[0] += 10_000
        assert broker.resolve(request_id, True)

    loop = asyncio.get_running_loop()

    def later(request: ConfirmRequest) -> None:
        loop.call_soon(answer, request.id)

    assert await broker.ask("t", "p", "q", later) is True


async def test_screen_questions_are_listed_only_at_the_device(tmp_path: Path) -> None:
    app = _app(_settings(tmp_path))
    broker: ConfirmationBroker = app.state.service.broker
    asked: list[str] = []
    waiting = asyncio.create_task(
        broker.ask("look", "p", "q", lambda r: asked.append(r.id), only_here=True)
    )
    await asyncio.sleep(0)

    assert [e["id"] for e in _listed(_client(app))] == asked
    assert _listed(_client(app, "100.64.0.7")) == []
    broker.resolve(asked[0], False)
    await waiting


async def test_reconnecting_listener_learns_that_the_question_is_stale(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    old = _app(settings)
    task, request_id = await _until_asked(old.state.service)

    app = _app(settings)
    async with asyncio.timeout(30):
        response = await _events_endpoint(app)
    assert ("confirm_done", {"id": request_id, "approved": None, "veraltet": True,
                             "tool": "create_event"}) in response  # fmt: skip
    await _drop(task)


async def _events_endpoint(app: FastAPI) -> list[tuple[str, dict[str, object]]]:
    """/v1/events endet nie: die ersten Blöcke direkt über ASGI lesen und dann trennen."""
    blocks: list[tuple[str, dict[str, object]]] = []
    seen = asyncio.Event()

    async def receive() -> dict[str, object]:
        await seen.wait()
        return {"type": "http.disconnect"}

    async def send(message: MutableMapping[str, Any]) -> None:
        body = message.get("body")
        if isinstance(body, bytes):
            for block in body.decode().strip().split("\n\n"):
                if block.startswith("event: "):
                    event, data = block.split("\n")
                    blocks.append((event[7:], json.loads(data[6:])))
                    if event[7:] == "confirm_done":
                        seen.set()

    scope = {
        "type": "http", "method": "GET", "path": "/v1/events", "raw_path": b"/v1/events",
        "query_string": b"", "headers": [(b"host", b"127.0.0.1")], "client": ("127.0.0.1", 5000),
        "server": ("127.0.0.1", 8765), "scheme": "http", "http_version": "1.1", "root_path": "",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
    }  # fmt: skip
    await app(scope, receive, send)
    return blocks


# --- Anfrage-Nummer ---


def _say(client: TestClient, request_id: str | None, text: str = "Erzähl mir etwas") -> str:
    body: dict[str, object] = {"message": text}
    if request_id:
        body["request_id"] = request_id
    response = client.post("/v1/chat", json=body)
    assert response.status_code == 200
    spoken, done = "", ""
    for block in response.text.strip().split("\n\n"):
        event, data = block.split("\n")
        if event == "event: delta":
            spoken += json.loads(data[6:])["text"]
        elif event == "event: done":
            done = data
    return f"{spoken}\n{done}"


def test_same_number_runs_once_even_after_restart(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    model = TestModel(call_tools=[], custom_output_text="Antwort")
    client = _client(_app(settings, model))

    assert "Antwort" in _say(client, "nummer-0001")
    again = _say(client, "nummer-0001")
    assert "Antwort" not in again and "schon angenommen" in again and '"doppelt": true' in again
    restarted = _client(_app(settings, model))
    assert "schon angenommen" in _say(restarted, "nummer-0001")
    assert _chat_rows(settings) == 1
    assert "Antwort" in _say(restarted, "nummer-0002")
    assert _chat_rows(settings) == 2


def test_without_number_nothing_changes(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    client = _client(_app(settings, TestModel(call_tools=[], custom_output_text="Antwort")))
    for _ in range(2):
        assert "Antwort" in _say(client, None)
    assert _chat_rows(settings) == 2
    assert not (settings.data_dir / LEDGER).exists()


def test_ask_with_same_number_runs_once(tmp_path: Path) -> None:
    settings = _settings(tmp_path)
    client = _client(_app(settings, TestModel(call_tools=[], custom_output_text="Antwort")))
    body = {"text": "Erzähl mir etwas", "request_id": "kurzbefehl-1"}

    assert client.post("/v1/ask", json=body).json()["antwort"] == "Antwort"
    second = client.post("/v1/ask", json=body).json()
    assert second["doppelt"] is True and "schon angenommen" in second["antwort"]
    assert _chat_rows(settings) == 1
    stored = (settings.data_dir / LEDGER).read_text(encoding="utf-8")
    assert "Erzähl" not in stored and "Antwort" not in stored


def test_run_cut_off_by_restart_is_not_repeated(tmp_path: Path) -> None:
    from jarvis_core.agent.rueckfragen import Ledger

    settings = _settings(tmp_path)
    assert Ledger(settings.data_dir / LEDGER).claim("nummer-0003") is None  # dann Absturz
    client = _client(_app(settings, TestModel(call_tools=[], custom_output_text="Antwort")))

    reply = _say(client, "nummer-0003")
    assert "nicht zu Ende" in reply and "Antwort" not in reply
    assert _chat_rows(settings) == 0


def test_unwritable_store_refuses_numbered_requests(tmp_path: Path) -> None:
    """Ohne Merken gäbe es keinen Doppelschutz: dann lieber nicht ausführen."""
    settings = _settings(tmp_path)
    (settings.data_dir / LEDGER).mkdir(parents=True)
    client = _client(_app(settings, TestModel(call_tools=[])))

    body = {"message": "Hallo", "request_id": "nummer-0004"}
    assert client.post("/v1/chat", json=body).status_code == 503
    assert (
        client.post("/v1/ask", json={"text": "Hallo", "request_id": "n-000005"}).status_code == 503
    )
    assert _chat_rows(settings) == 0


@pytest.mark.parametrize("bad", ["kurz", "mit leerzeichen 123", "x" * 65])
def test_number_has_a_fixed_form(tmp_path: Path, bad: str) -> None:
    client = _client(_app(_settings(tmp_path), TestModel(call_tools=[])))
    response = client.post("/v1/chat", json={"message": "Hallo", "request_id": bad})
    assert response.status_code == 422
