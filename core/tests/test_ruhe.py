""" "Gute Nacht" mit `klatsch_start` (ADR-023, Ergänzung): Ruhe, in der nur das Doppelklatschen
zählt. Ohne den Schalter und bei der Stummtaste bleibt das Mikrofon zu."""

import asyncio
import itertools
from typing import Any

import pytest

from jarvis_voice import klatschstart
from jarvis_voice.clap import ClapDetector
from jarvis_voice.protocols import FRAME_SECONDS, State
from tests.test_klatschstart import CLAPS
from tests.test_voice_session import QUIET, SPEECH, WAKE, FakeSource, FakeStt, Rig, Speaker

pytestmark = pytest.mark.anyio

CHATTER = [*[SPEECH] * 12, *[QUIET] * 30]


class Night:
    def __init__(
        self, *, klatsch: bool = True, speaker: Speaker | None = None, heard: str = "Hey Ultron",
        source: FakeSource | None = None,
    ) -> None:  # fmt: skip
        self.name_stt = FakeStt((heard, "de"))
        self.stt = FakeStt(("Gute Nacht", "de"))
        self.rig = Rig(stt=self.stt, speaker=speaker, name_stt=self.name_stt, source=source)
        self.session = self.rig.session
        self.opened: list[int] = []
        self.hidden: list[int] = []
        self.session.parts.clap = ClapDetector(0.3)
        if klatsch:

            async def open_all() -> None:
                self.opened.append(1)

            async def hide_all() -> None:
                self.hidden.append(1)

            self.session.parts.clap_start = open_all
            self.session.parts.clap_rest = hide_all

    async def good_night(self) -> None:
        await self.rig.say_something()
        assert self.session.state is State.SLEEP

    async def hear(self, *frames: bytes) -> None:
        await self.rig.frames(*frames)
        await self.session.wait_idle()


async def test_good_night_hides_and_nothing_but_the_claps_is_heard() -> None:
    night = Night()
    await night.good_night()
    assert night.session.resting and night.hidden == [1]
    before = (night.stt.calls, len(night.rig.core.asked), len(night.rig.tts.said))
    await night.hear(WAKE, *CHATTER, WAKE)
    await night.session.announce("Tee ist fertig")
    assert night.session.state is State.SLEEP and night.opened == []
    assert night.name_stt.calls == 0
    assert (night.stt.calls, len(night.rig.core.asked), len(night.rig.tts.said)) == before


@pytest.mark.parametrize("call", [[WAKE], CHATTER])
async def test_claps_then_the_name_bring_him_back(call: list[bytes]) -> None:
    night = Night(speaker=Speaker())
    night.session.sleep(rest=True)
    await night.hear(*CLAPS, *call)
    assert night.opened == [1] and night.session.state is State.WAITING
    assert not night.session.resting


async def test_too_late_or_a_strange_voice_changes_nothing() -> None:
    night = Night()
    night.session.sleep(rest=True)
    await night.hear(*CLAPS)
    night.rig.clock.now += 6.0
    await night.hear(WAKE, *CHATTER)
    assert night.session.resting and night.opened == [] and night.name_stt.calls == 0
    for call in ([WAKE], CHATTER):
        night = Night(speaker=Speaker(accept=False))
        night.session.sleep(rest=True)
        await night.hear(*CLAPS, *call)
        assert night.session.state is State.SLEEP and night.session.resting and night.opened == []


async def test_the_mute_key_still_closes_the_microphone() -> None:
    night = Night()
    night.session.sleep(rest=True)
    night.session.toggle_mute()
    assert night.session.state is State.SLEEP and not night.session.resting
    await night.hear(*CLAPS, WAKE)
    assert night.opened == []
    night.session.sleep()  # die harte Stummschaltung ruht nie
    assert not night.session.resting


async def test_the_listen_key_still_wakes() -> None:
    night = Night()
    night.session.sleep(rest=True)
    night.session.trigger_listen()
    assert night.session.state is State.LISTENING and not night.session.resting


async def test_without_the_switch_good_night_is_unchanged() -> None:
    night = Night(klatsch=False)
    await night.good_night()
    assert not night.session.resting and night.hidden == []
    await night.hear(*CLAPS, WAKE)
    assert night.session.state is State.SLEEP


async def test_the_microphone_stays_open_only_while_resting() -> None:
    night = Night(source=FakeSource([*CLAPS, WAKE, *[QUIET] * 5]))
    night.session.sleep(rest=True)
    ticks = itertools.count(1)  # jeder Blick auf die Uhr: ein Frame später
    night.session.clock = lambda: next(ticks) * FRAME_SECONDS
    await asyncio.wait_for(night.session.run(), 5)
    assert night.opened == [1] and night.rig.source.opened == 1

    hard = Night(source=FakeSource([*CLAPS, WAKE]))
    hard.session.sleep()
    running = asyncio.create_task(hard.session.run())
    await asyncio.sleep(0.05)
    assert hard.rig.source.closed >= 1 and hard.rig.source.script  # nichts gelesen
    running.cancel()


class Core:
    def __init__(self) -> None:
        self.hidden = 0

    async def hide_hud(self) -> None:
        self.hidden += 1


async def test_hides_here_and_on_the_pc_without_waking_it(monkeypatch: pytest.MonkeyPatch) -> None:
    pc: list[int] = []

    def broken() -> None:
        pc.append(1)
        raise OSError("PC aus")

    monkeypatch.setattr(klatschstart, "_hide_on_pc", broken)
    core = Core()
    await klatschstart.hide_all(core)
    assert core.hidden == 1 and pc == [1]


def test_the_pc_node_uses_the_new_route() -> None:
    from mcp_servers.pcnode import server

    seen: list[str] = []

    def send(method: str, url: str, token: str, body: Any, timeout: float) -> bytes:
        seen.append(f"{method} {url.rsplit('.net', 1)[1]}")
        return b'{"status": "ok"}'

    original = server.load_access
    server.load_access = lambda: ("http://pc.beispiel.ts.net", "geheim")
    try:
        assert server.hud_close_data(send) == {"ok": True}
    finally:
        server.load_access = original
    assert seen == ["POST /v1/hud/close"]
