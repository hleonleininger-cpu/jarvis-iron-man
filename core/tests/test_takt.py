"""Ein Takt für Lied, Bild und Begrüßung (ADR-026, Nachtrag "Takt"): vorbereitet beim Klatschen,
Nullpunkt ist der Tonbeginn, alles mit simulierten Verzögerungen von Spotify, HUD und Netz."""

# pyright: reportPrivateUsage=false

import asyncio
import threading
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx2
import pytest

from jarvis_core.agent.geraete import DeviceRegistry
from jarvis_core.agent.service import ChatService
from jarvis_core.mcp_hub.hub import McpHub
from jarvis_core.policy.engine import START_SONG_ARGS
from jarvis_core.status import StatusBus
from jarvis_voice import begruessung, klatschstart
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.protocols import State
from mcp_servers.spotify import server
from mcp_servers.spotify.client import Hit, KeptConnections, NowPlaying, PlayerState, SpotifyError
from tests.test_begruessung import (
    QUESTION,
    _clap,
    _rig,
    _said,
    _until,
)
from tests.test_startmusik import (
    MAC,
    _client,
    _service,
)

pytestmark = pytest.mark.anyio
ARGS: dict[str, Any] = dict(START_SONG_ARGS)
SONG = PlayerState("Back In Black", "AC/DC", True, "mac-id", "MacBook", 60, True, 400)


# ---------------------------------------------------------------- Spotify-Server
class Web:
    """Spotify-Attrappe; jeder Aufruf kostet `slow` Sekunden."""

    def __init__(self, slow: float = 0.0, *states: PlayerState | None) -> None:
        self.slow = slow
        self.did: list[str] = []
        self.states = list(states or (SONG,))
        self.refuse: list[SpotifyError] = []

    def _step(self, name: str) -> None:
        self.did.append(name)
        time.sleep(self.slow)

    def connect(self) -> None:
        self._step("token")

    def device_named(self, name: str) -> str:
        self._step("geraet")
        return "mac-id"

    def now_playing(self) -> NowPlaying | None:
        self._step("laeuft")
        return None

    def search(self, term: str, kind: str) -> list[Hit]:
        self._step("suche")
        return [Hit("track", "Back In Black", "AC/DC", "spotify:track:1")]

    def play(self, hit: Hit, device: str = "") -> None:
        assert (hit.uri, device) == ("spotify:track:1", "mac-id")
        self._step("play")
        if self.refuse:
            raise self.refuse.pop(0)

    def player(self) -> PlayerState | None:
        self._step("player")
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]


@pytest.fixture
def web(monkeypatch: pytest.MonkeyPatch) -> Callable[..., Web]:
    monkeypatch.setenv("SPOTIFY_MAC_DEVICE", "MacBook")
    server.forget_ready()

    def use(slow: float = 0.0, *states: PlayerState | None) -> Web:
        made = Web(slow, *states)
        monkeypatch.setattr(server, "make_client", lambda: made)
        return made

    return use


def test_prepared_only_reads_then_the_song_is_the_very_next_call(web: Any) -> None:
    spotify = web()
    assert server.preview_play_data(**ARGS)["ok"] is True
    assert "play" not in spotify.did and set(spotify.did) == {"token", "geraet", "laeuft", "suche"}
    spotify.did.clear()
    assert server.play_data(**ARGS)["ok"] is True
    assert spotify.did[0] == "play" and spotify.did.count("play") == 1
    assert not {"suche", "geraet", "token"} & set(spotify.did)


def test_the_readings_run_at_the_same_time(web: Any) -> None:
    web(0.2)
    began = time.monotonic()
    server.preview_play_data(**ARGS)
    assert time.monotonic() - began < 0.55  # Anmeldung, dann drei zugleich; nacheinander 0,8 s


def test_an_unclear_answer_never_starts_the_song_twice(web: Any) -> None:
    spotify = web()
    server.preview_play_data(**ARGS)
    spotify.refuse = [SpotifyError("unavailable")]
    assert server.play_data(**ARGS)["ok"] is False
    assert spotify.did.count("play") == 1


def test_a_vanished_device_is_looked_up_once_more(web: Any) -> None:
    spotify = web()
    server.preview_play_data(**ARGS)
    spotify.refuse = [SpotifyError("no_device")]  # Spotify hat sicher nichts gestartet
    assert server.play_data(**ARGS)["ok"] is True
    assert spotify.did.count("play") == 2


def test_old_preparations_do_not_count(web: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    spotify = web()
    server.preview_play_data(**ARGS)
    monkeypatch.setattr(server, "READY_SECONDS", -1.0)
    spotify.did.clear()
    server.play_data(**ARGS)
    assert "suche" in spotify.did


def test_the_beat_counts_from_the_sound_not_from_the_answer(web: Any) -> None:
    silent = replace(SONG, progress_ms=0)
    spotify = web(0.0, silent, replace(SONG, playing=False), replace(SONG, progress_ms=900))
    result = server.play_data(**ARGS, sleep=lambda _: None)
    assert result["ton"] is True and 900 <= result["vor_ms"] < 1000
    assert spotify.did.count("player") == 3


def test_without_a_sound_report_the_answer_still_comes(
    web: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server, "SOUND_SECONDS", 0.05)
    web(0.0, None)
    result = server.play_data(**ARGS)
    assert result["ok"] is True and result["ton"] is False and result["vor_ms"] >= 0


class Line:
    """Eine offene Verbindung; `broken`: der Server hat sie inzwischen geschlossen."""

    will_close, status = False, 200

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.broken = False

    def request(self, method: str, target: str, body: Any, headers: Any) -> None:
        self.asked.append(f"{method} {target}")

    def getresponse(self) -> "Line":
        if self.broken:
            raise ConnectionResetError
        return self

    def read(self) -> bytes:
        return b"{}"

    def close(self) -> None:
        pass


def test_connections_stay_open_but_a_start_is_never_sent_twice() -> None:
    lines: list[Line] = []

    def make(_host: str) -> Any:
        lines.append(Line())
        return lines[-1]

    send = KeptConnections(make, lambda: False)
    url = "https://api.spotify.com/v1/me/player"
    send("GET", url, {}, None)
    send("GET", f"{url}/devices", {}, None)
    assert len(lines) == 1 and lines[0].asked == ["GET /v1/me/player", "GET /v1/me/player/devices"]
    lines[0].broken = True
    assert send("GET", url, {}, None).status == 200 and len(lines) == 2  # Lesen: neu verbunden
    lines[1].broken = True
    with pytest.raises(ConnectionResetError):  # Start: vielleicht schon angekommen
        send("PUT", f"{url}/play", {}, b"{}")
    assert len(lines) == 2
    with pytest.raises(SpotifyError):
        send("GET", "https://boese.example/v1/me/player", {}, None)


class Slow:
    """Uhr, die nur durch Aufrufe und Warten läuft, und ein Mac mit langsamem Netz."""

    def __init__(self, cost: float) -> None:
        self.now, self.cost = 0.0, cost
        self.did: list[tuple[float, str, int]] = []
        self.paused_at = 0.0

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def _call(self, name: str, value: int = 0) -> None:
        self.did.append((self.now, name, value))
        self.now += self.cost

    def player(self) -> PlayerState:
        self._call("player")
        return SONG

    def volume(self, percent: int, device: str = "") -> None:
        self._call("laut", percent)

    def pause(self, device: str = "") -> None:
        self._call("pause")
        self.paused_at = self.now


@pytest.mark.parametrize(("cost", "steps"), [(0.05, 4), (0.35, 4), (0.7, 2), (1.5, 0), (2.1, 0)])
def test_the_fade_keeps_its_time_on_a_slow_network(
    monkeypatch: pytest.MonkeyPatch, cost: float, steps: int
) -> None:
    monkeypatch.setenv("SPOTIFY_MAC_DEVICE", "MacBook")
    server.forget_ready()
    mac = Slow(cost)
    monkeypatch.setattr(server, "make_client", lambda: mac)
    assert server.fade_data(mac.sleep, mac.clock) == {"ok": True, "pausiert": True}
    assert mac.paused_at <= 4.5
    levels = [value for _, name, value in mac.did if name == "laut"]
    assert len(levels[:-1]) >= steps
    if levels:  # wer leiser gemacht hat, stellt zurück, und zwar zuletzt
        assert levels[-1] == 60 and mac.did[-1][1] == "laut"


# ---------------------------------------------------------------- Dienst
def _fast_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, prepare: float = 0.0
) -> tuple[Any, list[str]]:
    service, calls = _service(tmp_path, True, monkeypatch)
    service.hub.start_song_pause = True
    did: list[str] = []

    async def enter(self: McpHub) -> McpHub:
        did.append("auf:" + ",".join(self.server_names))
        return self

    async def leave(self: McpHub, *_: object) -> None:
        did.append("zu")

    async def internal(self: McpHub, server_: str, tool: str, risk: Any, **more: Any) -> Any:
        assert more["args"] == ARGS
        await asyncio.sleep(prepare)
        did.append(tool)
        return {"ok": True, "vorschau": "x"}

    async def confirmed(self: McpHub, tool: str, args: dict[str, Any]) -> Any:
        did.append(tool)
        return {"ok": True, "vor_ms": 400, "ton": True}

    async def fade(self: McpHub, tool: str, args: dict[str, Any]) -> Any:
        did.append(tool)
        return {"ok": True, "pausiert": True}

    for name, fake in (
        ("__aenter__", enter),
        ("__aexit__", leave),
        ("call_internal", internal),
        ("call_confirmed", confirmed),
        ("call_internal_args", fade),
    ):
        monkeypatch.setattr(McpHub, name, fake)
    del calls
    return service, did


async def test_one_server_from_the_clap_to_the_fade(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, did = _fast_service(tmp_path, monkeypatch)
    assert await service.prepare_start_song() == {"status": "bereit"}
    assert await service.start_song() == {"status": "spielt", "vor_ms": "400"}
    assert await service.pause_start_song() == {"status": "pausiert"}
    assert did == [
        "auf:spotify",
        "preview_spotify_play",
        "spotify_play",
        "spotify_startlied_ausblenden",
        "zu",
    ]


async def test_the_song_waits_for_a_running_preparation_and_for_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, did = _fast_service(tmp_path, monkeypatch, prepare=0.1)
    await service._run_lock.acquire()  # ein langes Gespräch läuft
    preparing = asyncio.create_task(service.prepare_start_song())
    await asyncio.sleep(0.02)
    began = time.monotonic()
    assert (await service.start_song())["status"] == "spielt"
    assert time.monotonic() - began < 0.5
    await preparing
    assert did[:3] == ["auf:spotify", "preview_spotify_play", "spotify_play"]
    service._run_lock.release()
    await service.close_song()
    assert did[-1] == "zu"


async def test_unused_preparations_close_by_themselves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jarvis_core.agent import service as module

    monkeypatch.setattr(module, "START_SONG_READY_SECONDS", 0.05)
    service, did = _fast_service(tmp_path, monkeypatch)
    await service.prepare_start_song()
    assert "zu" not in did
    await asyncio.sleep(0.15)
    assert did[-1] == "zu"


async def test_preparing_is_off_with_the_song_and_during_its_pause(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, did = _fast_service(tmp_path, monkeypatch)
    service.hub.start_song_free = False
    assert await service.prepare_start_song() == {"status": "aus"}
    service.hub.start_song_free = True
    await service.start_song()
    did.clear()
    assert await service.prepare_start_song() == {"status": "zu_oft"}
    assert did == []
    await service.close_song()


async def test_the_emergency_stop_closes_the_waiting_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, did = _fast_service(tmp_path, monkeypatch)
    await service.prepare_start_song()
    service.emergency_stop("api")
    await asyncio.sleep(0.02)
    assert did[-1] == "zu"


async def test_every_screen_hears_the_beat_also_one_that_connects_late(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service, _ = _fast_service(tmp_path, monkeypatch)
    with service.status.listen() as queue:
        await service.start_song()
        kinds = [queue.get_nowait() for _ in range(queue.qsize())]
    beat = next(event for event in kinds if event.kind == "takt")
    assert beat.data == {"vor_ms": 400}
    await asyncio.sleep(0.05)
    assert 440 <= service.status.snapshot()["takt"]["vor_ms"] < 1000
    await service.close_song()


def test_an_old_beat_is_no_longer_told(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [100.0]
    bus = StatusBus(clock=lambda: now[0])
    bus.publish("takt", vor_ms=100)
    now[0] += 9.0
    assert bus.snapshot()["takt"] == {"vor_ms": 9100}
    now[0] += 2.0
    assert "takt" not in bus.snapshot()


def test_the_preparing_route_has_the_same_guard_as_the_song(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def fake(self: ChatService) -> dict[str, str]:
        return {"status": "bereit"}

    monkeypatch.setattr(ChatService, "prepare_start_song", fake)
    registry = DeviceRegistry(tmp_path / "data")
    token = registry.create("iphone")
    client = _client(tmp_path, MAC)
    headers = {"Authorization": f"Bearer {token}"}
    path = "/v1/startmusik/vorbereiten"
    assert client.post(path, headers=headers).status_code == 403
    assert client.post(path).status_code == 401
    registry.set_right("iphone", "startmusik", True)
    assert client.post(path, headers=headers).json() == {"status": "bereit"}


# ---------------------------------------------------------------- Sprachclient: Weg zum Core
def _cores(awake: list[bool], log: list[tuple[str, str]]) -> HttpCoreClient:
    async def answer(request: httpx2.Request) -> httpx2.Response:
        host = "pc" if request.url.host == "100.64.0.1" else "mac"
        if host == "pc" and not awake[0]:
            await asyncio.sleep(0.2)  # Frist läuft ab
            raise httpx2.ConnectTimeout("aus", request=request)
        log.append((host, request.url.path))
        return httpx2.Response(200, json={"status": "spielt", "vor_ms": "0"})

    transport = httpx2.MockTransport(answer)
    core = HttpCoreClient("http://100.64.0.1:8765", "g", transport=transport)
    core.here = HttpCoreClient("http://127.0.0.1:8765", "l", transport=transport)
    return core


@pytest.mark.parametrize("pc", [True, False])
async def test_where_it_plays_is_settled_at_the_clap(pc: bool) -> None:
    log: list[tuple[str, str]] = []
    awake = [pc]
    core = _cores(awake, log)
    await core.prepare_song()
    awake[0] = True  # wacht der PC jetzt auf, spielt trotzdem nur einer
    log.clear()
    began = time.monotonic()
    await core.start_song()
    assert time.monotonic() - began < 0.1
    assert log == [("pc" if pc else "mac", "/v1/startmusik")]
    await core.aclose()


# ---------------------------------------------------------------- Geste: Reihenfolge
class SlowCore:
    def __init__(self, delay: float, status: str = "spielt", before: float = 0.0) -> None:
        self.delay, self.status_value, self.before = delay, status, before
        self.asked_at = 0.0

    async def start_song(self) -> dict[str, str]:
        self.asked_at = time.monotonic()
        await asyncio.sleep(self.delay)
        return {"status": self.status_value, "vor_ms": str(round(self.before * 1000))}


class Pc:
    def start(self) -> None:
        pass


async def test_a_slow_hud_start_holds_up_neither_song_nor_beat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    opened: list[float] = []
    done = threading.Event()

    def cold(_: list[str]) -> None:
        opened.append(time.monotonic())
        done.wait(1.0)  # der Kaltstart des HUD dauert

    monkeypatch.setattr(klatschstart, "APP", tmp_path)
    monkeypatch.setattr(klatschstart, "_run", cold)
    monkeypatch.setattr(klatschstart.geste, "MARKER", tmp_path / "geste")
    core = SlowCore(0.1, before=0.04)
    began = time.monotonic()
    zero = await klatschstart.open_all(core, Pc())
    assert time.monotonic() - began < 0.5  # wartet nicht auf das HUD
    assert core.asked_at - began < 0.05 and opened[0] - began < 0.1  # beides sofort
    assert zero is not None and zero == pytest.approx(began + 0.06, abs=0.05)
    done.set()
    await klatschstart.settle()


@pytest.mark.parametrize("status", ["aus", "zu_oft", "fehler"])
async def test_without_a_song_there_is_no_zero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, status: str
) -> None:
    monkeypatch.setattr(klatschstart, "APP", tmp_path / "fehlt")
    assert await klatschstart.open_all(SlowCore(0.0, status), Pc()) is None
    await klatschstart.settle()


# ---------------------------------------------------------------- Sitzung: ein Takt
@pytest.mark.parametrize("delay", [0.0, 0.05, 0.15])
async def test_the_fade_starts_the_full_time_after_the_sound(
    monkeypatch: pytest.MonkeyPatch, delay: float
) -> None:
    monkeypatch.setattr(begruessung, "ANIMATION_SECONDS", 0.3)
    rig, steps = _rig()
    times: dict[str, float] = {}

    async def open_all() -> float:
        await asyncio.sleep(delay)
        times["ton"] = asyncio.get_running_loop().time()
        await asyncio.sleep(0.05)  # die Meldung kommt später als der Ton
        return times["ton"]

    async def pause() -> None:
        times["pause"] = asyncio.get_running_loop().time()

    rig.session.parts.clap_start = open_all
    rig.session.parts.greeting = begruessung.Greeting("Chef", pause, steps.open_app)
    await _clap(rig)
    await _until(lambda: "pause" in times)
    assert times["pause"] - times["ton"] == pytest.approx(0.3, abs=0.04)
    await _until(lambda: _said(rig) == [QUESTION])


async def test_without_a_song_the_greeting_follows_the_animation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(begruessung, "ANIMATION_SECONDS", 0.1)
    rig, _ = _rig()

    async def hangs() -> float | None:
        await asyncio.sleep(30)
        return None

    rig.session.parts.clap_start = hangs
    began = time.monotonic()
    await _clap(rig)
    await _until(lambda: _said(rig) == [QUESTION])
    assert time.monotonic() - began < 0.6


async def test_the_claps_already_prepare_the_song() -> None:
    rig, steps = _rig()

    async def prepare() -> None:
        steps.done.append("vorbereitet")

    rig.session.parts.clap_prepare = prepare
    await _clap(rig)
    await _until(lambda: "geste" in steps.done)
    assert steps.done[:2] == ["vorbereitet", "geste"]


async def test_a_second_gesture_during_the_opening_starts_nothing_anew() -> None:
    """Belegt am Mac: 10 s nach der Geste lag eine zweite Marke da."""
    rig, steps = _rig(greet=False)
    await _clap(rig)
    await rig.session.wait_idle()
    rig.clock.now += 10.0
    await _clap(rig)
    await rig.session.wait_idle()
    assert steps.done == ["geste"] and rig.session.state is State.WAITING
    rig.clock.now += 60.0
    await _clap(rig)
    await rig.session.wait_idle()
    assert steps.done == ["geste", "geste"]


async def test_after_a_stop_the_gesture_counts_again_at_once() -> None:
    rig, steps = _rig(greet=False)
    await _clap(rig)
    await rig.session.wait_idle()
    rig.session.abort_greeting()  # Not-Aus am Core
    rig.clock.now += 3.0
    await _clap(rig)
    await rig.session.wait_idle()
    assert steps.done == ["geste", "geste"]
