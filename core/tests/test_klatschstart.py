"""Doppelklatschen und dann "Hey Jarvis" öffnet alles (`[voice] klatsch_start`, ADR-026)."""

import asyncio
import threading
from typing import Any

import pytest

from jarvis_core.config.settings import VoiceConfig
from jarvis_voice import klatschstart
from jarvis_voice.audio import tone
from jarvis_voice.clap import ClapDetector
from jarvis_voice.protocols import FRAME_SECONDS, State
from tests.test_voice_session import QUIET, SPEECH, WAKE, Rig, Speaker

pytestmark = pytest.mark.anyio

BANG = tone(1000, FRAME_SECONDS, level=0.9)
CLAPS = [BANG, *[QUIET] * 6, BANG, QUIET, QUIET]


def _rig(speaker: Speaker | None = None) -> tuple[Rig, list[int]]:
    rig = Rig(speaker=speaker)
    opened: list[int] = []

    async def open_all() -> None:
        opened.append(1)

    rig.session.parts.clap = ClapDetector(0.3)
    rig.session.parts.clap_start = open_all
    return rig, opened


async def test_claps_then_hey_jarvis_opens_everything_once() -> None:
    rig, opened = _rig()
    await rig.frames(*CLAPS)
    assert rig.session.state is State.WAITING and opened == []  # Klatschen allein: nichts
    await rig.frames(*[QUIET] * 10, WAKE)
    await rig.session.wait_idle()
    assert opened == [1] and rig.session.state is State.WAITING
    await rig.frames(WAKE)  # das Klatschen ist verbraucht
    assert opened == [1] and rig.session.state is State.LISTENING


async def test_hey_jarvis_alone_only_listens() -> None:
    rig, opened = _rig()
    await rig.frames(WAKE)
    assert rig.session.state is State.LISTENING and opened == []


async def test_after_a_few_seconds_the_claps_are_forgotten() -> None:
    rig, opened = _rig()
    await rig.frames(*CLAPS)
    rig.clock.now += 6.0
    await rig.frames(WAKE)
    assert rig.session.state is State.LISTENING and opened == []


async def test_a_strange_voice_opens_nothing() -> None:
    rig, opened = _rig(Speaker(accept=False))
    await rig.frames(*CLAPS, SPEECH, WAKE)
    await rig.session.wait_idle()
    assert opened == [] and rig.session.state is State.LISTENING  # wie "Hey Jarvis" bisher


async def test_nothing_in_sleep_and_sleep_forgets_the_claps() -> None:
    rig, opened = _rig()
    await rig.frames(*CLAPS)
    rig.session.sleep()
    await rig.frames(*CLAPS, WAKE)
    assert opened == [] and rig.session.state is State.SLEEP
    rig.session.wake()
    await rig.frames(WAKE)
    assert opened == []


def test_off_by_default() -> None:
    assert VoiceConfig().klatsch_start is False


class Core:
    def __init__(self, status: str = "spielt") -> None:
        self.asked, self.status_value = 0, status

    async def start_song(self) -> dict[str, str]:
        self.asked += 1
        return {"status": self.status_value}


async def test_opens_mac_hud_song_and_pc(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> None:
    ran: list[list[str]] = []
    pc: list[int] = []
    monkeypatch.setattr(klatschstart, "APP", tmp_path)
    monkeypatch.setattr(klatschstart, "_run", ran.append)
    monkeypatch.setattr(klatschstart, "_open_on_pc", lambda: pc.append(1))
    core = Core()
    await klatschstart.open_all(core)
    assert ran == [["/usr/bin/open", str(tmp_path)]] and core.asked == 1 and pc == [1]


async def test_a_missing_pc_or_hud_never_fails_or_holds_up_the_song(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Any
) -> None:
    release = threading.Event()

    def slow_and_broken() -> None:
        release.wait(5)
        raise OSError("PC aus")

    monkeypatch.setattr(klatschstart, "APP", tmp_path / "fehlt")
    ran: list[list[str]] = []
    monkeypatch.setattr(klatschstart, "_run", ran.append)
    monkeypatch.setattr(klatschstart, "_open_on_pc", slow_and_broken)
    core = Core()
    running = asyncio.create_task(klatschstart.open_all(core))
    await asyncio.sleep(0.05)
    assert core.asked == 1 and not running.done()  # das Lied wartet nicht auf den PC
    release.set()
    await running  # ohne Ausnahme
    assert ran == []  # keine App, kein Start


async def test_the_voice_client_asks_the_fixed_route() -> None:
    import httpx2

    from jarvis_voice.core_client import HttpCoreClient

    seen: list[tuple[str, str, bytes]] = []

    def handle(request: httpx2.Request) -> httpx2.Response:
        seen.append((request.method, request.url.path, request.content))
        return httpx2.Response(200, json={"status": "spielt"})

    client = HttpCoreClient("http://127.0.0.1:8765", transport=httpx2.MockTransport(handle))
    assert await client.start_song() == {"status": "spielt"}
    assert seen == [("POST", "/v1/startmusik", b"")]
    await client.aclose()


@pytest.mark.parametrize(
    ("system", "on", "wired"),
    [("darwin", True, True), ("linux", True, False), ("darwin", False, False)],
)
def test_only_on_a_mac_and_only_when_switched_on(system: str, on: bool, wired: bool) -> None:
    assert klatschstart.enabled(VoiceConfig(klatsch_start=on), system) is wired
