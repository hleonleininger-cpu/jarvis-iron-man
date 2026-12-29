"""Startet der Core vor Tailscale, kommt der Zugang von außen nach, ohne Neustart."""

import asyncio
import socket
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2
import pytest
import uvicorn

from jarvis_core.api import create_app
from jarvis_core.cli import main as cli_main
from jarvis_core.cli import zugang
from jarvis_core.config import Settings

PHONE_HOST = "100.101.102.103"
pytestmark = pytest.mark.anyio


def _listen() -> socket.socket:
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    return sock


def _url(sock: socket.socket) -> str:
    return f"http://127.0.0.1:{sock.getsockname()[1]}/health"


async def _status(url: str) -> int:
    async with httpx2.AsyncClient(trust_env=False, timeout=5) as client:
        return (await client.get(url)).status_code


class _Tailnet:
    """Die Adresse gibt es erst, wenn `up` gesetzt ist."""

    def __init__(self) -> None:
        self.up = False
        self.tries = 0
        self.sock: socket.socket | None = None

    def open(self) -> socket.socket:
        self.tries += 1
        if not self.up:
            raise OSError("Adresse nicht vorhanden")
        self.sock = _listen()
        return self.sock


async def _wait(done: Callable[[], bool]) -> None:
    async with asyncio.timeout(20):
        while not done():  # noqa: ASYNC110
            await asyncio.sleep(0.01)


@asynccontextmanager
async def _running(
    tmp_path: Path, tailnet: _Tailnet, said: list[str]
) -> AsyncGenerator[tuple[zugang.LateAccessServer, str]]:
    app = create_app(Settings(data_dir=tmp_path / "data", model="x"))
    config = uvicorn.Config(app, log_config=None, timeout_graceful_shutdown=1)
    local = _listen()
    server = zugang.LateAccessServer(
        config, tailnet.open, lambda ok: said.append("offen" if ok else "wartet"), every=0.02
    )
    url = _url(local)
    task = asyncio.create_task(server.serve(sockets=[local]))
    try:
        await _wait(lambda: server.started)
        yield server, url
    finally:
        server.should_exit = True
        await asyncio.wait_for(task, 20)


async def test_access_opens_as_soon_as_the_address_exists(tmp_path: Path) -> None:
    tailnet, said = _Tailnet(), list[str]()
    async with _running(tmp_path, tailnet, said) as (_, local):
        await _wait(lambda: tailnet.tries >= 3)
        assert await _status(local) == 200  # lokal geht sofort
        assert said == ["wartet"]  # eine Meldung, nicht eine je Versuch
        tailnet.up = True
        await _wait(lambda: "offen" in said)
        assert tailnet.sock is not None
        assert await _status(_url(tailnet.sock)) == 200
        tries = tailnet.tries
        await asyncio.sleep(0.1)
        assert tailnet.tries == tries  # danach wird nicht weiter probiert
    assert said == ["wartet", "offen"]
    assert tailnet.sock.fileno() == -1  # beim Ende mit geschlossen


async def test_with_the_address_present_nothing_is_reported_as_waiting(tmp_path: Path) -> None:
    tailnet, said = _Tailnet(), list[str]()
    tailnet.up = True
    async with _running(tmp_path, tailnet, said):
        await _wait(lambda: bool(said))
    assert said == ["offen"]


async def test_the_server_ends_while_still_waiting(tmp_path: Path) -> None:
    tailnet, said = _Tailnet(), list[str]()
    async with _running(tmp_path, tailnet, said):
        await _wait(lambda: tailnet.tries >= 2)
    tries = tailnet.tries
    await asyncio.sleep(0.1)
    assert tailnet.tries == tries


def test_the_rules_for_outside_hold_before_the_address_exists(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Der Core wird gleich mit Token und Adresse gebaut: der spätere Zugang ist nie offener."""

    def token(*_args: object) -> str:
        return "geheim"

    monkeypatch.setattr(cli_main, "read_secret_field", token)
    settings = Settings(data_dir=tmp_path, phone_host=PHONE_HOST)
    found, api_token = cli_main._phone_access(settings)  # pyright: ignore[reportPrivateUsage]
    assert (found.phone_host, api_token) == (PHONE_HOST, "geheim")


@pytest.mark.parametrize("phone_token", [True, False])
def test_without_a_token_only_the_deliberately_open_access_stays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phone_token: bool
) -> None:
    def missing(*_args: object) -> None:
        return None

    monkeypatch.setattr(cli_main, "read_secret_field", missing)
    settings = Settings(data_dir=tmp_path, phone_host=PHONE_HOST, phone_token=phone_token)
    found, api_token = cli_main._phone_access(settings)  # pyright: ignore[reportPrivateUsage]
    assert api_token is None
    assert found.phone_host == (None if phone_token else PHONE_HOST)
