"""Das Geräte-Token geht nur über localhost oder Tailscale hinaus (ADR-047, ADR-057). Ist Tailscale
aus, führt eine Tailnet-Adresse ins fremde Netz: dann darf gar nichts gesendet werden."""

import json
import socket
from pathlib import Path
from typing import Any

import httpx2
import pytest
from typer.testing import CliRunner

from jarvis_core.agent import spiegel
from jarvis_core.cli import selfcare
from jarvis_core.cli.main import app
from jarvis_core.config import Settings
from jarvis_core.config.settings import VoiceConfig
from jarvis_voice import cli_parts
from jarvis_voice.protocols import CoreError
from mcp_servers.pcnode import server as pcnode

pytestmark = pytest.mark.anyio

PC = "http://100.64.0.1:8765"
TAILSCALE, HOTEL = "100.64.0.7", "192.168.1.20"


class Route:
    """Welche eigene Adresse das System für ein Ziel wählt, und was wirklich hinausging."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.sources = [HOTEL]  # nacheinander; die letzte gilt weiter
        self.sent: list[str] = []  # Authorization je Anfrage
        real_connect = socket.socket.connect
        real_name = socket.socket.getsockname

        def connect(sock: socket.socket, address: Any) -> None:
            if sock.type != socket.SOCK_DGRAM:
                real_connect(sock, address)

        def getsockname(sock: socket.socket) -> Any:
            if sock.type != socket.SOCK_DGRAM:
                return real_name(sock)
            return (self.sources.pop(0) if len(self.sources) > 1 else self.sources[0], 50000)

        def answer(request: httpx2.Request) -> httpx2.Response:
            self.sent.append(request.headers.get("authorization", ""))
            empty: dict[str, list[str]] = dict.fromkeys(
                ("notizen.notes", "gedaechtnis.memories", "projekte.items"), []
            )
            return httpx2.Response(200, json=empty)

        async def answer_async(_: object, request: httpx2.Request) -> httpx2.Response:
            return answer(request)

        monkeypatch.setattr(socket.socket, "connect", connect)
        monkeypatch.setattr(socket.socket, "getsockname", getsockname)
        monkeypatch.setattr(httpx2.AsyncHTTPTransport, "handle_async_request", answer_async)

        def answer_sync(_: object, request: httpx2.Request) -> httpx2.Response:
            return answer(request)

        monkeypatch.setattr(httpx2.HTTPTransport, "handle_request", answer_sync)


def device_token(entry: str, field: str) -> str:
    return "abc.geheim"


@pytest.fixture
def route(monkeypatch: pytest.MonkeyPatch) -> Route:
    return Route(monkeypatch)


def voice_client(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, device: bool) -> Any:
    monkeypatch.setattr(cli_parts, "read_secret_field", device_token)
    voice = VoiceConfig(core_url=PC, geraet_token=device)
    return cli_parts.core_client(Settings(data_dir=tmp_path, voice=voice))


async def use_everything(client: Any) -> None:
    events = [event async for event in client.ask("Hallo", None)]
    assert all(isinstance(event, CoreError) for event in events)
    await client.stop()
    await client.confirm("x", True, by_voice=False)
    await client.status("mic", on=True)
    await client.voice_event("quote_end")
    await client.recognize(b"\0\0")
    await client.action_result("1", "ok")
    await client.send_photo("1", b"jpg")
    await client.photo_refused("1")
    await client.aclose()


async def test_the_voice_client_sends_nothing_without_tailscale(
    route: Route, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    await use_everything(voice_client(monkeypatch, tmp_path, device=True))
    assert route.sent == []


async def test_the_voice_client_sends_over_tailscale(
    route: Route, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    route.sources = [TAILSCALE]
    client = voice_client(monkeypatch, tmp_path, device=True)
    await client.stop()
    await client.aclose()
    assert route.sent == ["Bearer abc.geheim"]


async def test_without_a_device_token_nothing_changes(
    route: Route, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    client = voice_client(monkeypatch, tmp_path, device=False)
    await client.stop()
    await client.aclose()
    assert route.sent == ["Bearer abc.geheim"]


def test_the_sync_checks_the_route_before_every_request(
    route: Route, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "benutzer")
    monkeypatch.setattr(selfcare, "read_secret_field", device_token)
    config = tmp_path / "jarvis.toml"
    config.write_text(
        f'data_dir = "{(tmp_path / "daten").as_posix()}"\n'
        f'[voice]\ncore_url = "{PC}"\ngeraet_token = true\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("JARVIS_CONFIG", str(config))
    route.sources = [TAILSCALE, TAILSCALE, HOTEL]  # Vorprüfung, erste Anfrage, dann aus

    result = CliRunner().invoke(app, ["abgleich", "--ausfuehren"])

    assert result.exit_code == 1, result.output
    assert route.sent == ["Bearer abc.geheim"]


@pytest.mark.parametrize(
    ("token", "source", "goes"),
    [("abc.geheim", HOTEL, False), ("abc.geheim", TAILSCALE, True), ("apitoken", HOTEL, True)],
)
def test_the_pc_node_sends_a_device_token_only_over_tailscale(
    route: Route, monkeypatch: pytest.MonkeyPatch, token: str, source: str, goes: bool
) -> None:
    route.sources = [source]
    monkeypatch.setattr(pcnode, "load_access", lambda: (PC, token))
    sent: list[str] = []

    def send(method: str, url: str, used: str, body: object, timeout: float) -> bytes:
        sent.append(used)
        return json.dumps({"antwort": "ok"}).encode()

    result = pcnode.order_data("Hallo", send)

    assert result["ok"] is goes and sent == ([token] if goes else [])


@pytest.mark.parametrize(("source", "goes"), [(HOTEL, False), (TAILSCALE, True)])
async def test_the_mirror_sends_a_device_token_only_over_tailscale(
    route: Route, source: str, goes: bool
) -> None:
    route.sources = [source]
    try:
        async for _ in spiegel.http_lines(PC, "abc.geheim"):
            pass
    except ConnectionError:
        assert not goes
    assert route.sent == (["Bearer abc.geheim"] if goes else [])
