"""Aufgabe läuft ohne Client weiter (ADR-047 Abschnitt 5, ADR-051), standardmäßig aus.

Echter Server auf localhost und echter Verbindungsabbruch; nur das Modell ist eine Attrappe."""

import asyncio
import sqlite3
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx2
import pytest
import uvicorn
from fastapi import FastAPI
from pydantic_ai.messages import ModelMessage, ModelRequest, ToolReturnPart
from pydantic_ai.models.function import AgentInfo, DeltaToolCall, FunctionModel

from jarvis_core.agent import ConfirmationBroker
from jarvis_core.api import create_app, laeufe
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.protocols import CoreDelta, CoreDone, CoreError

pytestmark = pytest.mark.anyio

FAKE_SERVER = str(Path(__file__).parent / "fake_mcp_server.py")
NUMBER = "abcdefgh-0001"


class Slow:
    """Modell, das nach dem ersten Wort wartet, bis der Test es weiterlaufen lässt."""

    def __init__(self) -> None:
        self.gate = asyncio.Event()
        self.started = self.completed = self.cancelled = 0

    async def __call__(self, messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        self.started += 1
        try:
            yield "eins "
            await self.gate.wait()
            yield "zwei"
            self.completed += 1
        except asyncio.CancelledError:
            self.cancelled += 1
            raise


def _app(tmp_path: Path, slow: Any, on: bool = True, **settings: Any) -> FastAPI:
    config = Settings(data_dir=tmp_path / "data", aufgabe_ohne_client=on, **settings)
    return create_app(config, FunctionModel(stream_function=slow), "test", keepalive_seconds=0.05)


@asynccontextmanager
async def _serve(app: FastAPI) -> AsyncGenerator[str]:
    server = uvicorn.Server(uvicorn.Config(app, port=0, log_level="critical"))
    task = asyncio.create_task(server.serve())
    try:
        async with asyncio.timeout(30):
            while not server.started:  # noqa: ASYNC110
                await asyncio.sleep(0.01)
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 30)


async def _until(check: Any) -> None:
    async with asyncio.timeout(20):
        while not check():  # noqa: ASYNC110
            await asyncio.sleep(0.02)


async def _start_and_drop(
    http: httpx2.AsyncClient, number: str | None = NUMBER, text: str = "Erzähl mir etwas"
) -> None:
    """Schickt eine Anfrage und trennt nach dem ersten Wort."""
    body = {"message": text} | ({"request_id": number} if number else {})
    async with http.stream("POST", "/v1/chat", json=body) as response:
        async for line in response.aiter_lines():
            if line.startswith("event: delta") or line.startswith("event: confirm"):
                return


async def _again(http: httpx2.AsyncClient, number: str = NUMBER) -> str:
    response = await http.post(
        "/v1/chat", json={"message": "Erzähl mir etwas", "request_id": number}, timeout=20
    )
    return response.text


def test_off_by_default() -> None:
    assert Settings().aufgabe_ohne_client is False


@pytest.mark.parametrize(("on", "number"), [(False, NUMBER), (True, None)])
async def test_off_or_without_number_a_lost_client_still_aborts(
    tmp_path: Path, on: bool, number: str | None
) -> None:
    slow = Slow()
    async with _serve(_app(tmp_path, slow, on)) as url, httpx2.AsyncClient(base_url=url) as http:
        await _start_and_drop(http, number)
        await _until(lambda: slow.cancelled == 1)
        assert slow.completed == 0


async def test_a_lost_client_does_not_end_the_task_and_it_runs_only_once(tmp_path: Path) -> None:
    slow = Slow()
    async with _serve(_app(tmp_path, slow)) as url, httpx2.AsyncClient(base_url=url) as http:
        await _start_and_drop(http)
        await asyncio.sleep(0.3)
        assert slow.cancelled == 0
        attached = asyncio.create_task(_again(http))  # Stand: läuft noch
        await asyncio.sleep(0.2)
        assert not attached.done()
        slow.gate.set()
        for text in (await attached, await _again(http)):  # und das Ergebnis, noch einmal
            assert "eins" in text and "zwei" in text and "event: done" in text
        assert slow.started == slow.completed == 1


async def test_without_a_listener_the_time_is_limited(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert laeufe.ORPHAN_SECONDS == 600 and laeufe.MAX_ORPHANS == 3
    monkeypatch.setattr(laeufe, "ORPHAN_SECONDS", 0.3)
    slow = Slow()
    async with _serve(_app(tmp_path, slow)) as url, httpx2.AsyncClient(base_url=url) as http:
        await _start_and_drop(http)
        await _until(lambda: slow.cancelled == 1)
        assert "Abgebrochen" in await _again(http)
        assert slow.started == 1


async def test_at_most_three_tasks_without_a_listener(tmp_path: Path) -> None:
    slow = Slow()
    app = _app(tmp_path, slow)
    async with _serve(app) as url, httpx2.AsyncClient(base_url=url) as http:
        for number in range(4):  # eine läuft, drei warten: alle ohne Zuhörer
            body = {"message": "Erzähl mir etwas", "request_id": f"nummer-{number:04d}"}
            async with http.stream("POST", "/v1/chat", json=body) as response:
                async for line in response.aiter_lines():
                    if line.startswith("event: "):  # erstes Wort oder "beschäftigt"
                        break
        await _until(lambda: app.state.laeufe.orphans() == 3)
        await asyncio.sleep(0.3)
        assert app.state.laeufe.orphans() == 3
        slow.gate.set()


@pytest.mark.parametrize("path", [f"/v1/chat/{NUMBER}/abbrechen", "/v1/stop"])
async def test_stop_and_emergency_stop_end_a_task_without_listener(
    tmp_path: Path, path: str
) -> None:
    slow = Slow()
    app = _app(tmp_path, slow)
    async with _serve(app) as url, httpx2.AsyncClient(base_url=url) as http:
        await _start_and_drop(http)
        response = await http.post(path)
        assert response.status_code == 200 and response.json()["abgebrochen"]
        await _until(lambda: slow.cancelled == 1)
        slow.gate.set()
        await asyncio.sleep(0.2)
        assert slow.completed == 0 and app.state.laeufe.orphans() == 0


async def test_a_question_without_a_client_is_never_a_yes(tmp_path: Path) -> None:
    async def wants_to_write(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[Any]:
        last = messages[-1]
        if isinstance(last, ModelRequest) and any(
            isinstance(p, ToolReturnPart) for p in last.parts
        ):
            yield "fertig"
            return
        args = '{"title": "Zahnarzt", "start": "2027-01-04T15:00"}'
        yield {0: DeltaToolCall(name="create_event", json_args=args)}

    cfg = McpServerConfig(
        command="python",
        args=[FAKE_SERVER, str(tmp_path / "writes.log")],
        tools={"create_event": RiskClass.WRITE_REVERSIBLE},
        previews={"create_event": "preview_create_event"},
    )
    app = _app(tmp_path, wants_to_write, mcp_servers={"cal": cfg})
    app.state.service.broker = broker = ConfirmationBroker(timeout=1.0)
    async with _serve(app) as url, httpx2.AsyncClient(base_url=url) as http:
        await _start_and_drop(http, text="Trag am Montag 15 Uhr Zahnarzt ein")
        await _until(lambda: app.state.laeufe.orphans() == 0)
        assert not broker.open_requests()
        replay = await _again(http)
        assert "event: confirm\n" not in replay  # eine erledigte Frage wird nicht neu gestellt
    assert not (tmp_path / "writes.log").exists()
    with sqlite3.connect(app.state.settings.audit_db_path) as db:
        rows = db.execute("SELECT decision FROM audit WHERE tool = 'create_event'").fetchall()
    assert rows and all(row[0] != "ALLOW" for row in rows)


# ---------------------------------------------------------------- Client
async def test_the_client_numbers_every_request_and_cancels_only_on_purpose(
    tmp_path: Path,
) -> None:
    slow = Slow()
    app = _app(tmp_path, slow)
    async with _serve(app) as url:
        client = HttpCoreClient(url)
        stream = client.ask("Erzähl mir etwas", None)
        assert isinstance(await anext(stream), CoreDelta)
        await stream.aclose()  # "Stopp"
        await client.aclose()
        await _until(lambda: slow.cancelled == 1)

        client = HttpCoreClient(url)
        first = client.ask("Erzähl mir etwas", None)
        await anext(first)
        second = client.ask("Noch etwas", None)
        slow.gate.set()
        events = [e async for e in second]
        assert any(isinstance(e, CoreDone) for e in events)
        assert not any(isinstance(e, CoreError) for e in events)
        rest = [e async for e in first]
        assert any(isinstance(e, CoreDone) for e in rest)
        await client.aclose()
    assert slow.completed == 2 and slow.cancelled == 1
