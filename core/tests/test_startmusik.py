"""Startlied ohne Rückfrage (ADR-026, Nachtrag): genau dieser Titel, nur am Mac, nur über die
eigene Route, aus, solange Master es nicht einschaltet. Alles andere fragt wie bisher."""

import sqlite3
from pathlib import Path
from typing import Any

import keyring
import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.agent.geraete import DeviceRegistry
from jarvis_core.agent.service import ChatService
from jarvis_core.api import app as api_app
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import DevicesConfig, McpServerConfig, StartSongConfig
from jarvis_core.mcp_hub.hub import McpHub, current_start_song
from jarvis_core.policy.engine import START_SONG_ARGS, RiskClass, start_song_exempt
from mcp_servers.spotify import server
from mcp_servers.spotify.client import Hit, NowPlaying
from tests.test_calendar_server import MemoryKeyring

pytestmark = pytest.mark.anyio
ARGS = dict(START_SONG_ARGS)
ORIGINAL = Hit("track", "Back In Black", "AC/DC", "spotify:track:1")


# ---------------------------------------------------------------- Policy
def test_only_the_exact_call_is_exempt() -> None:
    assert start_song_exempt("spotify_play", RiskClass.WRITE_REVERSIBLE, ARGS)
    for tool, risk, args in (
        ("spotify_add_to_playlist", RiskClass.WRITE_REVERSIBLE, ARGS),
        ("spotify_play", RiskClass.IRREVERSIBLE, ARGS),
        ("spotify_play", RiskClass.EXTERNAL_COMMUNICATION, ARGS),
        ("spotify_play", RiskClass.WRITE_REVERSIBLE, {**ARGS, "suchbegriff": "Thunderstruck"}),
        ("spotify_play", RiskClass.WRITE_REVERSIBLE, {**ARGS, "von": "Irgendwer"}),
        ("spotify_play", RiskClass.WRITE_REVERSIBLE, {**ARGS, "geraet": ""}),
        ("spotify_play", RiskClass.WRITE_REVERSIBLE, {**ARGS, "art": "playlist"}),
        ("spotify_play", RiskClass.WRITE_REVERSIBLE, {**ARGS, "mehr": "x"}),
        ("spotify_play", RiskClass.WRITE_REVERSIBLE, {"suchbegriff": "Back in Black"}),
    ):
        assert not start_song_exempt(tool, risk, args), (tool, risk, args)


# ---------------------------------------------------------------- Hub
def _hub(tmp_path: Path, free: bool) -> tuple[McpHub, list[dict[str, Any]]]:
    cfg = McpServerConfig(command="python", tools={"spotify_play": RiskClass.WRITE_REVERSIBLE})
    hub = McpHub({"spotify": cfg}, AuditLog(tmp_path / "audit.sqlite3"), "-")
    hub.start_song_free = free
    return hub, []


async def _gate(hub: McpHub, calls: list[dict[str, Any]], args: dict[str, Any]) -> Any:
    async def call(name: str, arguments: dict[str, Any]) -> Any:
        calls.append(arguments)
        return {"ok": True}

    return await hub.gated_call("spotify", call, "spotify_play", args)


def _audit(path: Path) -> list[tuple[str, str, str]]:
    with sqlite3.connect(path) as db:
        return db.execute("SELECT tool, decision, status FROM audit").fetchall()


@pytest.mark.parametrize(
    ("free", "marked", "args", "plays"),
    [
        (True, True, ARGS, True),
        (False, True, ARGS, False),  # nicht eingeschaltet
        (True, False, ARGS, False),  # Chat, Modell, Sprache, Aufgabe: ohne Markierung
        (True, True, {**ARGS, "suchbegriff": "Thunderstruck"}, False),
    ],
)
async def test_the_hub_skips_the_question_only_for_the_marked_exact_call(
    tmp_path: Path, free: bool, marked: bool, args: dict[str, Any], plays: bool
) -> None:
    hub, calls = _hub(tmp_path, free)
    token = current_start_song.set(marked)
    try:
        await _gate(hub, calls, args)  # ohne Rückfrage-Kanal: fragen heißt nicht ausführen
    finally:
        current_start_song.reset(token)
    assert bool(calls) is plays
    rows = _audit(tmp_path / "audit.sqlite3")
    assert ("ALLOW_STARTSONG" in [d for _, d, _ in rows]) is plays
    assert "Back in Black" not in str(rows) and "AC/DC" not in str(rows)


# ---------------------------------------------------------------- Route
MAC = "100.64.0.7"


@pytest.fixture(autouse=True)
def backend() -> None:
    keyring.set_keyring(MemoryKeyring())


@pytest.fixture
def played(monkeypatch: pytest.MonkeyPatch) -> list[bool]:
    calls: list[bool] = []

    async def fake(self: ChatService) -> dict[str, str]:
        calls.append(True)
        return {"status": "spielt"}

    monkeypatch.setattr(ChatService, "start_song", fake)
    return calls


def _client(tmp_path: Path, address: str) -> TestClient:
    config = Settings(
        data_dir=tmp_path / "data", phone_host="100.64.0.1", geraete=DevicesConfig(aktiv=True)
    )
    app = create_app(config, TestModel(call_tools=[]), "test", api_token="haupt")
    return TestClient(app, base_url="http://127.0.0.1", client=(address, 5000))


def test_another_device_needs_its_own_right(tmp_path: Path, played: list[bool]) -> None:
    registry = DeviceRegistry(tmp_path / "data")
    token = registry.create("iphone")
    for right in ("aktionen", "kamerabild", "ton", "pc_anzeige", "abgleich"):
        registry.set_right("iphone", right, True)
    client = _client(tmp_path, MAC)
    headers = {"Authorization": f"Bearer {token}"}
    assert client.post("/v1/startmusik", headers=headers).status_code == 403
    assert (
        client.post("/v1/startmusik", headers={"Authorization": "Bearer haupt"}).status_code == 401
    )
    assert client.post("/v1/startmusik").status_code == 401
    assert played == []
    registry.set_right("iphone", "startmusik", True)
    assert client.post("/v1/startmusik", headers=headers).json() == {"status": "spielt"}


@pytest.mark.parametrize(("system", "status"), [("darwin", 200), ("win32", 403)])
def test_at_the_machine_itself_only_a_mac_counts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, played: list[bool], system: str, status: int
) -> None:
    client = _client(tmp_path, "127.0.0.1")
    monkeypatch.setattr(api_app.sys, "platform", system)
    assert client.post("/v1/startmusik").status_code == status
    foreign = client.post("/v1/startmusik", headers={"Origin": "http://boese.example"})
    assert foreign.status_code == 403


# ---------------------------------------------------------------- Dienst
def _service(tmp_path: Path, free: bool, monkeypatch: pytest.MonkeyPatch) -> tuple[Any, list[Any]]:
    from jarvis_core.agent.service import build_service

    cfg = McpServerConfig(command="python", tools={"spotify_play": RiskClass.WRITE_REVERSIBLE})
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"spotify": cfg},
        startmusik=StartSongConfig(ohne_rueckfrage=free),
    )
    service = build_service(
        settings, AuditLog(tmp_path / "audit.sqlite3"), model=TestModel(), model_name="test"
    )
    calls: list[Any] = []

    async def confirmed(tool: str, args: dict[str, Any]) -> Any:
        calls.append((tool, args, current_start_song.get()))
        return {"ok": True}

    class Nothing:
        async def __aenter__(self) -> None: ...
        async def __aexit__(self, *_: object) -> None: ...

    monkeypatch.setattr(service.hub, "call_confirmed", confirmed)
    monkeypatch.setattr(McpHub, "__aenter__", Nothing.__aenter__)
    monkeypatch.setattr(McpHub, "__aexit__", Nothing.__aexit__)
    return service, calls


async def test_off_by_default_nothing_plays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert Settings().startmusik.ohne_rueckfrage is False
    service, calls = _service(tmp_path, False, monkeypatch)
    assert await service.start_song() == {"status": "aus"}
    assert calls == []


async def test_plays_the_fixed_song_and_not_again_for_minutes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, calls = _service(tmp_path, True, monkeypatch)
    assert await service.start_song() == {"status": "spielt"}
    assert await service.start_song() == {"status": "zu_oft"}
    assert calls == [("spotify_play", ARGS, True)]
    assert current_start_song.get() is False  # die Markierung bleibt in diesem einen Aufruf


async def test_emergency_stop_ends_a_waiting_start_song(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import asyncio

    service, calls = _service(tmp_path, True, monkeypatch)
    await service._run_lock.acquire()  # eine andere Anfrage läuft
    waiting = asyncio.create_task(service.start_song())
    await asyncio.sleep(0.05)
    service.emergency_stop("api")
    service._run_lock.release()
    assert await waiting == {"status": "abgebrochen"}
    assert calls == []


# ---------------------------------------------------------------- Spotify-Server
class Player:
    def __init__(self, hits: list[Hit], now: NowPlaying | None = None) -> None:
        self.hits, self.now = hits, now
        self.played: list[tuple[str, str]] = []

    def search(self, term: str, kind: str) -> list[Hit]:
        return self.hits

    def device_named(self, name: str) -> str:
        return "mac-id"

    def now_playing(self) -> NowPlaying | None:
        return self.now

    def play(self, hit: Hit, device: str = "") -> None:
        self.played.append((hit.uri, device))


def _play(monkeypatch: pytest.MonkeyPatch, player: Player) -> dict[str, Any]:
    monkeypatch.setattr(server, "make_client", lambda: player)
    monkeypatch.setenv("SPOTIFY_MAC_DEVICE", "MacBook")
    server._previewed.clear()  # pyright: ignore[reportPrivateUsage]
    return server.play_data(**ARGS)


def test_a_cover_is_never_played(monkeypatch: pytest.MonkeyPatch) -> None:
    cover = Hit("track", "Back In Black", "Coverband", "spotify:track:9")
    other = Hit("track", "Back In Blackness", "AC/DC", "spotify:track:8")
    player = Player([cover, other])
    assert _play(monkeypatch, player)["ok"] is False
    assert player.played == []
    player = Player([cover, ORIGINAL])
    assert _play(monkeypatch, player)["ok"] is True
    assert player.played == [("spotify:track:1", "mac-id")]


def test_not_restarted_while_it_is_playing(monkeypatch: pytest.MonkeyPatch) -> None:
    player = Player([ORIGINAL], NowPlaying("Back In Black", "AC/DC", True, "spotify:track:1"))
    result = _play(monkeypatch, player)
    assert result["ok"] is True and result["schon"] is True
    assert player.played == []
