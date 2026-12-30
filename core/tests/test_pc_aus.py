"""PC aus: das Startlied der Klatsch-Geste kommt vom Core auf diesem Mac, ohne neue Rechte."""

import asyncio
from typing import Any

import httpx2
import pytest

from jarvis_core.config import Settings
from jarvis_voice import cli_parts
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.reise import TravelCoreClient

PC = "http://100.64.0.1:8765"
HERE = "http://127.0.0.1:8765"


class Net:
    def __init__(self, pc: bool, song: dict[str, str] | None = None) -> None:
        self.pc = pc
        self.song = song or {"status": "spielt"}
        self.calls: list[tuple[str, str, str]] = []  # Rechner, Pfad, Token
        self.transport = httpx2.MockTransport(self.answer)

    def answer(self, request: httpx2.Request) -> httpx2.Response:
        host = "pc" if request.url.host == "100.64.0.1" else "mac"
        if host == "pc" and not self.pc:
            raise httpx2.ConnectTimeout("aus", request=request)
        token = request.headers.get("Authorization", "")
        self.calls.append((host, request.url.path, token))
        return httpx2.Response(200, json=self.song)

    def did(self, path: str) -> list[tuple[str, str]]:
        return [(host, token) for host, p, token in self.calls if p == path]


def client(net: Net) -> HttpCoreClient:
    core = HttpCoreClient(PC, "geraet", transport=net.transport)
    core.here = HttpCoreClient(HERE, "lokal", transport=net.transport)
    return core


@pytest.mark.parametrize(
    ("pc", "who"), [(True, ("pc", "Bearer geraet")), (False, ("mac", "Bearer lokal"))]
)
def test_the_song_comes_from_the_mac_only_without_the_pc(pc: bool, who: tuple[str, str]) -> None:
    net = Net(pc)
    assert asyncio.run(client(net).start_song()) == {"status": "spielt"}
    assert net.did("/v1/startmusik") == [who]


def test_a_refusing_pc_is_not_bypassed() -> None:
    net = Net(True, {"status": "aus"})
    assert asyncio.run(client(net).start_song()) == {"status": "aus"}
    assert [host for host, _ in net.did("/v1/startmusik")] == ["pc"]


def test_stop_and_hide_also_reach_the_mac() -> None:
    net = Net(True)
    core = client(net)

    async def both() -> None:
        await core.stop()
        await core.hide_hud()

    asyncio.run(both())
    for path in ("/v1/stop", "/v1/hud/close"):
        assert sorted(host for host, _ in net.did(path)) == ["mac", "pc"]


@pytest.mark.parametrize(
    ("url", "klatsch", "here"),
    [
        (PC, True, True),
        (PC, False, False),
        (HERE, True, False),
        ("http://localhost:8765", True, False),
    ],
)
def test_only_a_clap_mac_with_a_remote_core_keeps_one_here(
    monkeypatch: pytest.MonkeyPatch, url: str, klatsch: bool, here: bool
) -> None:
    def secret(entry: str, field: str) -> str:
        return {"api_token": "lokal", "geraet_token": "geraet"}[entry]

    monkeypatch.setattr(cli_parts, "read_secret_field", secret)
    voice: dict[str, Any] = {"core_url": url, "klatsch_start": klatsch, "geraet_token": True}
    core = cli_parts.core_client(Settings.model_validate({"voice": voice}))
    assert (core.here is not None) is here


def test_the_travel_client_already_has_the_mac() -> None:
    net = Net(False)
    core = TravelCoreClient(
        PC, "geraet", HERE, "lokal", transport=net.transport, route=lambda _: True
    )
    asyncio.run(core.start_song())
    assert net.did("/v1/startmusik") == [("mac", "Bearer lokal")]
