"""Reisemodus (ADR-046 S6, ADR-057): lokales Modell am Mac, wenn der PC fehlt, nie ein
Cloud-Modell. Standardmäßig aus."""

import json
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx2
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from jarvis_core.agent.cloud import OFF_MESSAGE
from jarvis_core.api import create_app
from jarvis_core.config import Settings
from jarvis_core.config.settings import (
    CloudConfig,
    McpServerConfig,
    TravelConfig,
    VoiceConfig,
)
from jarvis_core.policy import RiskClass
from jarvis_voice.cli_parts import core_client
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.protocols import CoreConfirm, CoreDelta, CoreError, CoreEvent
from jarvis_voice.reise import AWAY, BACK, TravelCoreClient

pytestmark = pytest.mark.anyio

PC = "http://100.64.0.1:8765"
LOCAL = "http://127.0.0.1:8765"
CLOUD = CloudConfig(
    enabled=True,
    provider="Anbieter",
    model="gross",
    base_url="https://example.invalid/v1",
    main=True,
)


def server(name: str) -> McpServerConfig:
    return McpServerConfig(command="python", args=["-m", f"mcp_servers.{name}"], tools={})


# ---------------------------------------------------------------- Core
def test_off_by_default() -> None:
    assert TravelConfig().aktiv is False and VoiceConfig().reisemodus is False
    settings = Settings(cloud=CLOUD, mcp_servers={"forge": server("forge")})
    assert settings.cloud.enabled and "forge" in settings.mcp_servers


def test_a_travel_core_has_no_cloud_and_only_the_listed_servers(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=tmp_path / "data",
        reise=TravelConfig(aktiv=True),
        cloud=CLOUD,
        mcp_servers={
            "notes": server("notes"),
            "forge": server("forge"),
            "pcnode": server("pcnode"),
            # auch unter anderem Namen: forge startet Claude Code
            "memory": server("forge"),
        },
    )
    assert not settings.cloud.enabled and not settings.cloud.main
    assert list(settings.mcp_servers) == ["notes"]


@pytest.mark.parametrize(
    "wrong",
    [
        {"ollama_base_url": "http://100.64.0.1:11434/v1"},
        {
            "ollama_fallback_url": "http://192.168.1.9:11434/v1",
            "model_fallback": "qwen3.5:4b",
        },
        {"reise": {"aktiv": True, "server": ["notes", "forge"]}},
    ],
)
def test_a_travel_core_needs_a_model_on_this_computer(wrong: dict[str, Any]) -> None:
    values: dict[str, Any] = {"reise": TravelConfig(aktiv=True), **wrong}
    with pytest.raises(ValidationError):
        Settings(**values)


def test_cloud_is_refused_and_health_says_travel(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data", reise=TravelConfig(aktiv=True), cloud=CLOUD)
    client = TestClient(
        create_app(settings, TestModel(custom_output_text="lokal"), "test"),
        base_url="http://127.0.0.1",
    )
    assert client.get("/health").json()["reise"] == "1"
    refused = client.post("/v1/chat", json={"message": "/cloud Wie spät ist es?"}).text
    assert OFF_MESSAGE[:30] in refused
    plain = client.post("/v1/chat", json={"message": "Hallo"}).text
    assert '"model": "test"' in plain and "Anbieter" not in plain

    normal = TestClient(
        create_app(Settings(data_dir=tmp_path / "d2"), TestModel(), "test"),
        base_url="http://127.0.0.1",
    )
    assert "reise" not in normal.get("/health").json()


# ---------------------------------------------------------------- Sprachclient
class Net:
    """PC und eigener Core als Attrappen; merkt sich jede Anfrage samt Token."""

    def __init__(self) -> None:
        self.pc_up = True
        self.travel = True
        self.route = True
        self.seen: list[tuple[str, str, str]] = []  # (Rechner, Pfad, Authorization)

    def handler(self, request: httpx2.Request) -> httpx2.Response:
        where = "pc" if request.url.host == "100.64.0.1" else "hier"
        if where == "pc" and not self.pc_up:
            raise httpx2.ConnectError("weg", request=request)
        path = request.url.path
        self.seen.append((where, path, request.headers.get("authorization", "")))
        if path == "/health":
            body = {"status": "ok"}
            if where == "hier" and self.travel:
                body["reise"] = "1"
            return httpx2.Response(200, json=body)
        if path == "/v1/chat":
            events = [
                ("confirm", {"id": f"{where}-frage", "tool": "t"}),
                ("delta", {"text": where}),
                ("done", {"session_id": "s"}),
            ]
            text = "".join(f"event: {n}\ndata: {json.dumps(d)}\n\n" for n, d in events)
            return httpx2.Response(200, text=text)
        return httpx2.Response(200, json={})

    def client(self) -> TravelCoreClient:
        return TravelCoreClient(
            PC,
            "geraet.token",
            LOCAL,
            "eigenes-api-token",
            transport=httpx2.MockTransport(self.handler),
            route=lambda _url: self.route,
        )

    def chats(self) -> list[str]:
        return [where for where, path, _ in self.seen if path == "/v1/chat"]


async def collect(stream: AsyncIterator[CoreEvent]) -> list[CoreEvent]:
    return [event async for event in stream]


def said(events: list[CoreEvent]) -> str:
    return "".join(e.text for e in events if isinstance(e, CoreDelta))


async def test_away_it_asks_here_says_so_once_and_returns() -> None:
    net = Net()
    client = net.client()
    assert said(await collect(client.ask("eins", None))) == "pc"
    net.pc_up = False
    assert said(await collect(client.ask("zwei", None))) == AWAY + "hier"
    assert said(await collect(client.ask("drei", None))) == "hier"
    net.pc_up = True
    assert said(await collect(client.ask("vier", None))) == BACK + "pc"
    assert net.chats() == ["pc", "hier", "hier", "pc"]
    assert "Reisemodus" in AWAY and "Getrennt" in AWAY


async def test_each_core_sees_only_its_own_token() -> None:
    net = Net()
    client = net.client()
    await collect(client.ask("eins", None))
    net.pc_up = False
    await collect(client.ask("zwei", None))
    for where, _, authorization in net.seen:
        own = "geraet.token" if where == "pc" else "eigenes-api-token"
        assert authorization in ("", f"Bearer {own}"), (where, authorization)


async def test_never_to_a_local_core_that_is_not_a_travel_core() -> None:
    net = Net()
    net.pc_up, net.travel = False, False
    events = await collect(net.client().ask("eins", None))
    assert [type(e) for e in events] == [CoreError]
    assert net.chats() == []


async def test_without_tailscale_nothing_goes_to_the_pc() -> None:
    net = Net()
    net.route = False
    client = net.client()
    assert said(await collect(client.ask("eins", None))) == AWAY + "hier"
    await client.stop()
    await client.confirm("unbekannt", True, by_voice=False)
    assert [where for where, _, _ in net.seen if where == "pc"] == []


async def test_answers_go_to_the_core_that_asked_and_stop_goes_to_both() -> None:
    net = Net()
    client = net.client()
    net.pc_up = False
    events = await collect(client.ask("eins", None))
    asked = next(e for e in events if isinstance(e, CoreConfirm))
    net.pc_up = True
    await client.confirm(asked.id, True, by_voice=False)
    assert ("hier", "/v1/confirm/hier-frage") in [(w, p) for w, p, _ in net.seen]
    net.seen.clear()
    await client.stop()
    assert sorted(w for w, p, _ in net.seen if p == "/v1/stop") == ["hier", "pc"]


def test_the_voice_client_uses_it_only_when_switched_on(tmp_path: Path) -> None:
    with pytest.raises(ValidationError, match="geraet_token"):
        VoiceConfig(core_url=PC, reisemodus=True)
    off = Settings(data_dir=tmp_path, voice=VoiceConfig(core_url=PC, geraet_token=True))
    assert type(core_client(off)) is HttpCoreClient
    on = Settings(
        data_dir=tmp_path,
        voice=VoiceConfig(core_url=PC, geraet_token=True, reisemodus=True),
    )
    assert isinstance(core_client(on), TravelCoreClient)


@pytest.mark.parametrize(
    "args",
    [
        ["--ollama-url", "http://192.168.178.20:11434/v1"],
        ["--ollama-url=http://pc:11434/v1"],
        ["--ollama-u", "http://100.64.0.1:11434/v1"],  # argparse nimmt Abkürzungen an
    ],
)
def test_a_travel_core_sends_no_memory_to_another_computer(args: list[str]) -> None:
    """Unterwegs gehört dieselbe Heimnetz-Adresse einem fremden Rechner."""
    memory = McpServerConfig(command="python", args=["-m", "mcp_servers.memory", *args], tools={})
    with pytest.raises(ValidationError, match="Reisemodus"):
        Settings(reise=TravelConfig(aktiv=True), mcp_servers={"memory": memory})
    assert Settings(mcp_servers={"memory": memory}).mcp_servers  # ohne Reisemodus wie bisher


def test_a_travel_core_may_use_ollama_on_this_computer() -> None:
    memory = McpServerConfig(
        command="python",
        args=["-m", "mcp_servers.memory", "--ollama-url", "http://127.0.0.1:11434/v1"],
        tools={},
    )
    assert Settings(reise=TravelConfig(aktiv=True), mcp_servers={"memory": memory}).mcp_servers


@pytest.mark.parametrize(
    "found",
    [
        McpServerConfig(command="python", args=["-mmcp_servers.forge"], tools={}),
        McpServerConfig(command="bau", tools={"claude_task": RiskClass.IRREVERSIBLE}),
    ],
)
def test_forge_is_recognised_under_any_name(found: McpServerConfig) -> None:
    settings = Settings(reise=TravelConfig(aktiv=True), mcp_servers={"system": found})
    assert settings.mcp_servers == {}
