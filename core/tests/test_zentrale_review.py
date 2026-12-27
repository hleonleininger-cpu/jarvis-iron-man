"""Sicherheitsreview zu ADR-047: Widerruf bei offenen Anfragen, Zeitgrenze ohne Zuhörer und
verspätete Aktionen nach dem Ruhezustand des Geräts."""

import asyncio
import time
from collections.abc import AsyncGenerator, AsyncIterator
from pathlib import Path

import httpx2
import keyring
import pytest
from fastapi.testclient import TestClient
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from jarvis_core.agent.geraete import DeviceRegistry
from jarvis_core.api import create_app, laeufe
from jarvis_core.config import Settings
from jarvis_core.config.settings import DevicesConfig
from jarvis_voice import core_client
from jarvis_voice.core_client import HttpCoreClient
from tests.test_calendar_server import MemoryKeyring

pytestmark = pytest.mark.anyio

MAC = "100.64.0.7"


@pytest.fixture(autouse=True)
def backend() -> MemoryKeyring:
    backend = MemoryKeyring()
    keyring.set_keyring(backend)
    return backend


@pytest.mark.parametrize(("change", "status"), [("widerruf", 401), ("recht", 403)])
def test_revoked_while_the_recording_is_on_its_way(
    tmp_path: Path, change: str, status: int
) -> None:
    registry = DeviceRegistry(tmp_path / "data")
    token = registry.create("mac")
    registry.set_right("mac", "ton", True)

    async def transcribe(pcm: bytes) -> tuple[str, str | None]:
        if change == "widerruf":
            registry.revoke("mac")
        else:
            registry.set_right("mac", "ton", False)
        return "geheimer Satz", "de"

    config = Settings(data_dir=tmp_path / "data", geraete=DevicesConfig(aktiv=True))
    app = create_app(config, FunctionModel(stream_function=_hello), "test", transcribe=transcribe)
    client = TestClient(app, base_url="http://127.0.0.1", client=(MAC, 5000))
    headers = {"authorization": f"Bearer {token}"}
    response = client.post("/v1/erkennen", content=b"\0\0" * 100, headers=headers)
    assert response.status_code == status and "geheim" not in response.text


async def _hello(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
    yield "hallo"


def test_revoked_while_a_question_runs_gets_no_answer(tmp_path: Path) -> None:
    registry = DeviceRegistry(tmp_path / "data")
    token = registry.create("iphone")

    async def model(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
        registry.revoke("iphone")
        yield "GEHEIM"

    config = Settings(data_dir=tmp_path / "data", geraete=DevicesConfig(aktiv=True))
    app = create_app(config, FunctionModel(stream_function=model), "test")
    client = TestClient(app, base_url="http://127.0.0.1", client=(MAC, 5000))
    headers = {"authorization": f"Bearer {token}"}
    response = client.post("/v1/ask", json={"text": "Erzähl mir etwas"}, headers=headers)
    assert response.status_code == 401 and "GEHEIM" not in response.text


async def test_the_time_limit_holds_without_any_listener(monkeypatch: pytest.MonkeyPatch) -> None:
    """Trennt der Client, bevor die Antwort beginnt, meldet sich nie ein Zuhörer an."""
    monkeypatch.setattr(laeufe, "ORPHAN_SECONDS", 0.1)
    runs = laeufe.Runs("ende", ": ping")
    release = asyncio.Event()

    async def source() -> AsyncGenerator[str]:
        yield "eins"
        await release.wait()

    never = runs.start(("geraet", "nie-gehoert"), source())
    heard = runs.start(("geraet", "gehoert"), source())
    follower = runs.follow(heard, 5.0, lambda _: True)
    assert await anext(follower) == "eins"  # mit Zuhörer gilt die Grenze nicht
    await asyncio.sleep(0.5)
    assert never.done and never.chunks[-1] == "ende"
    assert not heard.done
    release.set()
    assert [chunk async for chunk in follower] == []
    await runs.close()


async def test_an_action_that_waited_while_the_mac_slept_is_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """ADR-047: verfällt nach 30 s, nichts wird später ausgeführt. Schläft der Mac, liegt die
    Aktion im Netzpuffer und käme erst beim Aufwachen an."""
    now = [1000.0]
    monkeypatch.setattr(time, "time", lambda: now[0])
    monkeypatch.setattr(core_client, "RECONNECT_SECONDS", 0.01)
    connections: list[int] = []

    async def stream(number: int) -> AsyncIterator[bytes]:
        yield b"event: ready\ndata: {}\n\n"
        if number == 1:
            now[0] += 600.0  # Ruhezustand
        yield f'event: aktion\ndata: {{"id": "{number}"}}\n\n'.encode()

    def handler(request: httpx2.Request) -> httpx2.Response:
        connections.append(1)
        return httpx2.Response(200, content=stream(len(connections)))

    client = HttpCoreClient("http://127.0.0.1:8765", "kenn.geheim")
    client._http = httpx2.AsyncClient(  # pyright: ignore[reportPrivateUsage]
        base_url="http://127.0.0.1:8765", transport=httpx2.MockTransport(handler)
    )
    received = client.actions()
    async with asyncio.timeout(10):
        assert await anext(received) == ("aktion", {"id": "2"})
    await client.aclose()
