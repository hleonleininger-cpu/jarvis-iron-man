"""PC aufwecken (ADR-003, Nachtrag): nur durch die Klatsch-Geste, nur die eingetragene Adresse,
nur ins Heimnetz, mit Mindestabstand, abbrechbar. Alle Adressen hier sind erfunden."""

import asyncio
import socket
from typing import Any

import pytest

from jarvis_core.config.settings import VoiceConfig
from jarvis_voice import wecken
from jarvis_voice.clap import ClapDetector
from jarvis_voice.protocols import State
from tests.test_klatschstart import CLAPS
from tests.test_voice_session import QUIET, SPEECH, FakeStt, Rig, Speaker

pytestmark = pytest.mark.anyio

MAC = "02-00-5E-10-00-01"
ROUTER = "02:00:5e:0:0:fe"
HOME = ("192.0.2.1", {"192.0.2.1": "02:00:5e:00:00:fe"})
AWAY = ("192.0.2.1", {"192.0.2.1": "02:00:5e:00:00:aa"})
NONE: tuple[None, dict[str, str]] = (None, {})
UP = {"ok": True, "hud": "gestartet"}
DOWN = {"ok": False, "grund": "unreachable"}


def test_magic_packet_goes_only_to_the_local_broadcast() -> None:
    sent: list[tuple[bytes, Any]] = []
    options: list[tuple[int, int, int]] = []

    class Socket:
        def __init__(self, *args: Any) -> None:
            assert args == (socket.AF_INET, socket.SOCK_DGRAM)

        def __enter__(self) -> "Socket":
            return self

        def __exit__(self, *_: object) -> None: ...

        def setsockopt(self, *args: int) -> None:
            options.append(args)  # pyright: ignore[reportArgumentType]

        def sendto(self, data: bytes, address: Any) -> None:
            sent.append((data, address))

    address = bytes.fromhex("02005e100001")
    wecken.send_magic_packet(address, Socket)  # pyright: ignore[reportArgumentType]
    assert sent == [(b"\xff" * 6 + address * 16, ("255.255.255.255", 9))]
    assert options == [(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)]


@pytest.mark.parametrize("text", ["", "02:00:5e", "zz:00:5e:10:00:01", "ff:ff:ff:ff:ff:ff"])
def test_bad_addresses_are_refused(text: str) -> None:
    assert wecken.parse_mac(text) is None


class World:
    def __init__(self, *answers: dict[str, Any], network: Any = HOME, mac: str = MAC) -> None:
        self.answers = list(answers)
        self.asked = 0
        self.sent: list[bytes] = []
        self.noted = 0
        self.now = 1000.0
        self.pc = wecken.PcOpener(
            mac,
            ROUTER,
            ask=self.ask,
            send=self.sent.append,
            network=lambda: network,
            note=self.note,
            clock=lambda: self.now,
            sleep=self.sleep,
        )

    def ask(self) -> dict[str, Any]:
        self.asked += 1
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def note(self) -> None:
        self.noted += 1

    async def sleep(self, seconds: float) -> None:
        self.now += seconds
        await asyncio.sleep(0)

    async def run(self) -> None:
        await self.pc.start()


async def test_an_answering_pc_is_opened_and_not_woken() -> None:
    world = World(UP)
    await world.run()
    assert world.asked == 1 and world.sent == []


@pytest.mark.parametrize("grund", ["forbidden", "timeout", "not_configured", "not_connected"])
async def test_only_a_silent_pc_is_woken(grund: str) -> None:
    world = World({"ok": False, "grund": grund})
    await world.run()
    assert world.asked == 1 and world.sent == []


async def test_wakes_and_opens_once_the_pc_answers() -> None:
    world = World(DOWN, DOWN, DOWN, UP)
    await world.run()
    assert len(world.sent) == 1 and world.noted == 1 and world.asked == 4


async def test_gives_up_after_three_minutes() -> None:
    world = World(DOWN)
    await world.run()
    assert 1 < world.asked < 60 and world.now - 1000.0 <= 190


async def test_minimum_gap_between_two_signals() -> None:
    world = World(DOWN)
    await world.run()
    await world.run()  # gut drei Minuten später: noch zu früh
    assert len(world.sent) == 1
    world.now += wecken.GAP_SECONDS
    await world.run()
    assert len(world.sent) == 2


@pytest.mark.parametrize(
    ("network", "mac"), [(AWAY, MAC), (NONE, MAC), (HOME, ""), (HOME, "kaputt")]
)
async def test_nothing_is_sent_away_from_home_or_without_an_address(network: Any, mac: str) -> None:
    world = World(DOWN, network=network, mac=mac)
    await world.run()
    assert world.sent == [] and world.asked == 1


async def test_stop_ends_the_waiting() -> None:
    world = World(DOWN)
    task = world.pc.start()
    assert world.pc.start() is task  # ein zweites Mal wartet nicht doppelt
    for _ in range(1000):
        if world.sent:
            break
        await asyncio.sleep(0.001)
    assert world.sent
    world.pc.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    asked = world.asked
    await asyncio.sleep(0.01)
    assert world.asked == asked


def test_off_by_default_and_addresses_stay_out_of_reprs() -> None:
    config = VoiceConfig(pc_wecken_mac=MAC, pc_wecken_router=ROUTER)
    assert VoiceConfig().pc_wecken_mac == "" and VoiceConfig().pc_wecken_router == ""
    assert MAC not in repr(config) and ROUTER not in repr(config)


async def test_the_stop_event_of_the_core_reaches_the_client() -> None:
    import httpx2

    from jarvis_voice.core_client import HttpCoreClient

    stream = 'event: stop\ndata: {"count": 1}\n\nevent: reminder\ndata: {"text": "Tee"}\n\n'
    client = HttpCoreClient(
        "http://127.0.0.1:8765",
        transport=httpx2.MockTransport(lambda _: httpx2.Response(200, text=stream)),
    )
    stops: list[int] = []
    client.on_stop = lambda: stops.append(1)
    async for text in client.reminders():
        assert text == "Tee"
        break
    assert stops == [1]
    await client.aclose()


# ---------------------------------------------------------------- Sprache
def _rig(heard: str, speaker: Speaker | None = None) -> tuple[Rig, list[int], list[int]]:
    rig = Rig(speaker=speaker, name_stt=FakeStt((heard, "de")))
    opened: list[int] = []
    cancelled: list[int] = []

    async def open_all() -> None:
        opened.append(1)

    rig.session.parts.clap = ClapDetector(0.3)
    rig.session.parts.clap_start = open_all
    rig.session.parts.clap_cancel = lambda: cancelled.append(1)
    return rig, opened, cancelled


@pytest.mark.parametrize(
    ("claps", "accept", "opens"), [(True, True, True), (False, True, False), (True, False, False)]
)
async def test_hey_ultron_after_the_claps_counts(claps: bool, accept: bool, opens: bool) -> None:
    rig, opened, _ = _rig("Hey Ultron", Speaker(accept))
    if claps:
        await rig.frames(*CLAPS)
    await rig.frames(*[SPEECH] * 12, *[QUIET] * 30)
    await rig.session.wait_idle()
    assert bool(opened) is opens
    if opens:
        assert rig.session.state is State.WAITING


async def test_stop_and_sleep_end_the_waiting() -> None:
    rig, _, cancelled = _rig("")
    rig.session.request_interrupt()
    await rig.session.wait_idle()
    assert cancelled == [1]
    rig.session.sleep()
    assert cancelled == [1, 1]
