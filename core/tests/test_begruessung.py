"""Begrüßung nach der Klatsch-Geste (ADR-062): Lied anhalten, feste Frage, Antwort hören, fester
Satz, Disziplin-App am PC. Ohne Modell, die Antwort bleibt auf diesem Rechner, Vorgabe aus."""

import asyncio
import functools
from collections.abc import Callable
from pathlib import Path
from typing import Any, cast

import httpx2
import pytest

from jarvis_core.config import Settings
from jarvis_core.config.settings import HeartbeatConfig, VoiceConfig
from jarvis_voice import begruessung
from jarvis_voice.clap import ClapDetector
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.protocols import State
from tests.test_klatschstart import CLAPS
from tests.test_voice_session import QUIET, SPEECH, WAKE, FakeStt, Rig, Speaker

pytestmark = pytest.mark.anyio

QUESTION = "Hey Chef, haben Sie gut geschlafen?"
CLOSING = (
    "Chef, lassen Sie uns erst in der Disziplin-App die Sachen eintragen, dann können wir loslegen."
)


PLANNED_SECONDS = begruessung.ANIMATION_SECONDS


def test_the_song_plays_as_long_as_the_animation() -> None:
    assert PLANNED_SECONDS == 10.0


@pytest.fixture(autouse=True)
def at_once(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(begruessung, "ANIMATION_SECONDS", 0.0)


class Steps:
    def __init__(self, problem: str = "") -> None:
        self.done: list[str] = []
        self.problem = problem

    async def pause(self) -> None:
        self.done.append("pause")

    async def open_app(self) -> str:
        self.done.append("app")
        return self.problem


def _rig(
    *answers: str, speaker: Speaker | None = None, problem: str = "", greet: bool = True
) -> tuple[Rig, Steps]:
    rig = Rig(stt=FakeStt(*[(a, "de") for a in answers]), speaker=speaker)
    steps = Steps(problem)

    async def open_all() -> None:
        steps.done.append("geste")

    rig.session.parts.clap = ClapDetector(0.3)
    rig.session.parts.clap_start = open_all
    if greet:
        rig.session.parts.greeting = begruessung.Greeting("Chef", steps.pause, steps.open_app)
    return rig, steps


def _said(rig: Rig) -> list[str]:
    return [text for text, _, _ in rig.tts.said]


async def _until(condition: Callable[[], object]) -> None:
    for _ in range(200):
        if condition():
            return
        await asyncio.sleep(0.005)
    raise AssertionError("nicht eingetreten")


async def _clap(rig: Rig) -> None:
    await rig.frames(*CLAPS, *[QUIET] * 4, WAKE)


async def _asked(rig: Rig) -> None:
    await _clap(rig)
    await _until(lambda: rig.session.state is State.LISTENING)


async def _speak(rig: Rig) -> None:
    await rig.frames(*[SPEECH] * 5, *[QUIET] * 8)


async def _answer(rig: Rig) -> None:
    await _speak(rig)
    await rig.session.wait_idle()


async def test_pause_question_answer_sentence_app() -> None:
    rig, steps = _rig("Ja, habe ich. Lass uns loslegen.")
    await _asked(rig)
    assert steps.done == ["geste", "pause"] and _said(rig) == [QUESTION]
    await _answer(rig)
    assert _said(rig) == [QUESTION, CLOSING]
    assert steps.done == ["geste", "pause", "app"] and rig.session.state is State.WAITING
    assert rig.core.asked == [] and rig.core.events == []  # kein Modell, nichts zum Core


@pytest.mark.parametrize("answer", ["Nein.", "Nicht so gut.", "Ich habe schlecht geschlafen."])
async def test_a_bad_night_gets_a_kind_word_then_the_same_sentence(answer: str) -> None:
    rig, steps = _rig(answer)
    await _asked(rig)
    await _answer(rig)
    assert _said(rig)[1] == f"{begruessung.SORRY} {CLOSING}" and steps.done[-1] == "app"


@pytest.mark.parametrize("answer", ["Ja!", "Nicht schlecht.", "Sehr gut, danke."])
def test_a_good_night_is_not_taken_for_a_bad_one(answer: str) -> None:
    assert not begruessung.slept_badly(answer)


async def test_silence_ends_quietly() -> None:
    rig, steps = _rig()
    await _asked(rig)
    rig.clock.now += begruessung.ANSWER_SECONDS + 1
    await rig.frames(QUIET)
    await rig.session.wait_idle()
    assert _said(rig) == [QUESTION] and steps.done == ["geste", "pause"]
    assert rig.session.state is State.WAITING


async def test_noise_without_words_waits_until_the_deadline() -> None:
    rig, steps = _rig("", "Ja.")
    await _asked(rig)
    await _speak(rig)
    await _until(lambda: rig.stt.calls == 1 and rig.session.state is State.LISTENING)
    assert steps.done == ["geste", "pause"]
    await _answer(rig)
    assert steps.done[-1] == "app"


async def test_a_strange_voice_cannot_answer() -> None:
    rig, steps = _rig("Ja.")
    await _asked(rig)
    rig.session.parts.speaker = Speaker(accept=False)
    await _speak(rig)
    await _until(lambda: rig.stt.calls == 1 and rig.session.state is State.LISTENING)
    rig.clock.now += begruessung.ANSWER_SECONDS + 1
    await rig.frames(QUIET)
    await rig.session.wait_idle()
    assert _said(rig) == [QUESTION] and "app" not in steps.done


async def test_a_strange_voice_gets_no_greeting_at_all() -> None:
    rig, steps = _rig(speaker=Speaker(accept=False))
    await _clap(rig)
    await rig.session.wait_idle()
    assert steps.done == [] and _said(rig) == []


@pytest.mark.parametrize(("word", "stops"), [("Stopp", 0), ("Not-Aus", 1)])
async def test_stop_and_emergency_stop_as_answer_end_it(word: str, stops: int) -> None:
    rig, steps = _rig(word)
    await _asked(rig)
    await _answer(rig)
    assert _said(rig) == [QUESTION] and "app" not in steps.done
    assert rig.core.stops == stops and rig.session.state is State.WAITING


async def test_good_night_as_answer_goes_to_rest() -> None:
    rig, steps = _rig("Gute Nacht")
    await _asked(rig)
    await _answer(rig)
    assert rig.session.state is State.SLEEP and "app" not in steps.done


@pytest.mark.parametrize("how", ["interrupt", "sleep", "abort"])
async def test_abort_during_the_wait_means_no_pause_and_no_question(
    monkeypatch: pytest.MonkeyPatch, how: str
) -> None:
    monkeypatch.setattr(begruessung, "ANIMATION_SECONDS", 0.05)
    rig, steps = _rig()
    await _clap(rig)
    await _until(lambda: "geste" in steps.done)
    if how == "interrupt":  # Kürzel oder "Hey Jarvis, stopp"
        await rig.session.interrupt()
    elif how == "sleep":
        rig.session.sleep()
    else:  # Not-Aus am Core
        rig.session.abort_greeting()
    await asyncio.sleep(0.1)
    await rig.session.wait_idle()
    assert steps.done == ["geste"] and _said(rig) == []


@pytest.mark.parametrize("how", ["interrupt", "abort"])
async def test_abort_while_listening_ends_it(how: str) -> None:
    rig, steps = _rig("Ja.")
    await _asked(rig)
    if how == "interrupt":
        await rig.session.interrupt()
    else:
        rig.session.abort_greeting()
    await rig.session.wait_idle()
    assert rig.session.state is State.WAITING and "app" not in steps.done
    assert _said(rig) == [QUESTION]


@pytest.mark.parametrize("how", ["interrupt", "sleep", "abort"])
async def test_abort_while_the_song_fades_means_no_question(how: str) -> None:
    rig, steps = _rig()
    fading = asyncio.Event()

    async def slow_pause() -> None:
        fading.set()
        await asyncio.sleep(0.05)

    rig.session.parts.greeting = begruessung.Greeting("Chef", slow_pause, steps.open_app)
    await _clap(rig)
    await asyncio.wait_for(fading.wait(), 1)
    if how == "interrupt":
        await rig.session.interrupt()
    elif how == "sleep":
        rig.session.sleep()
    else:
        rig.session.abort_greeting()
    await asyncio.sleep(0.1)
    await rig.session.wait_idle()
    assert _said(rig) == []


async def test_an_emergency_stop_while_recognising_never_sends_the_answer_on() -> None:
    rig, steps = _rig("Ja.")
    await _asked(rig)
    heard, release = asyncio.Event(), asyncio.Event()
    transcribe = rig.stt.transcribe

    async def slow(pcm: bytes) -> Any:
        heard.set()
        await release.wait()
        return await transcribe(pcm)

    rig.session.parts.stt.transcribe = slow  # type: ignore[method-assign]
    await _speak(rig)
    await asyncio.wait_for(heard.wait(), 1)
    rig.session.abort_greeting()
    release.set()
    await rig.session.wait_idle()
    assert rig.core.asked == [] and "app" not in steps.done
    assert rig.session.state is State.WAITING


async def test_a_running_conversation_is_not_interrupted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(begruessung, "ANIMATION_SECONDS", 0.05)
    rig, steps = _rig()
    await _clap(rig)
    await _until(lambda: "geste" in steps.done)
    await rig.frames(WAKE)  # Master fragt inzwischen etwas anderes
    await asyncio.sleep(0.1)
    assert steps.done == ["geste"] and _said(rig) == []
    assert rig.session.state is State.LISTENING


async def test_the_honest_sentence_when_the_app_did_not_open() -> None:
    rig, _ = _rig("Ja.", problem=begruessung.PC_OFF)
    await _asked(rig)
    await _answer(rig)
    assert _said(rig)[-1] == begruessung.PC_OFF and rig.session.state is State.WAITING


async def test_switched_off_the_gesture_stays_as_it_was() -> None:
    rig, steps = _rig(greet=False)
    await _clap(rig)
    await rig.session.wait_idle()
    assert steps.done == ["geste"] and _said(rig) == [] and rig.session.state is State.WAITING


async def test_hey_jarvis_alone_greets_nobody() -> None:
    rig, steps = _rig()
    await rig.frames(WAKE)
    await asyncio.sleep(0.02)
    assert steps.done == [] and _said(rig) == []


def test_off_by_default() -> None:
    assert VoiceConfig().klatsch_begruessung is False
    assert begruessung.build(Settings(), HttpCoreClient("http://127.0.0.1:1", None)) is None
    on = Settings(anrede="Chef", voice=VoiceConfig(klatsch_begruessung=True))
    built = begruessung.build(on, HttpCoreClient("http://127.0.0.1:1", None))
    assert built is not None and built.address == "Chef"


# ------------------------------------------------------------------ Disziplin-App am PC
def _order(result: dict[str, Any], seen: list[str]) -> Callable[[str], dict[str, Any]]:
    def order(text: str) -> dict[str, Any]:
        seen.append(text)
        return result

    return order


@pytest.mark.parametrize(
    ("result", "said"),
    [
        ({"ok": True, "antwort": "Disziplin wird geöffnet."}, ""),
        ({"ok": False, "grund": "unreachable"}, begruessung.PC_OFF),
        ({"ok": False, "grund": "forbidden"}, begruessung.NOT_OPENED),
        ({"ok": True, "antwort": "Das kenne ich nicht."}, begruessung.NOT_OPENED),
    ],
)
async def test_the_app_opens_with_the_existing_order_to_the_pc(
    result: dict[str, Any], said: str
) -> None:
    seen: list[str] = []
    assert await begruessung.open_discipline("Disziplin", _order(result, seen)) == said
    assert seen == ["Öffne Disziplin"]


async def test_without_a_page_name_nothing_is_sent() -> None:
    seen: list[str] = []
    assert await begruessung.open_discipline("", _order({}, seen)) == begruessung.NO_PAGE
    assert seen == []


async def test_a_slow_pc_never_hangs(monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    monkeypatch.setattr(begruessung, "OPEN_SECONDS", 0.02)

    def order(text: str) -> dict[str, Any]:
        time.sleep(0.2)
        return {}

    assert await begruessung.open_discipline("Disziplin", order) == begruessung.PC_OFF


def test_the_page_name_comes_from_the_existing_setting() -> None:
    settings = Settings(
        heartbeat=HeartbeatConfig(disziplin_seite="Disziplin"),
        voice=VoiceConfig(klatsch_begruessung=True),
    )
    built = begruessung.build(settings, HttpCoreClient("http://127.0.0.1:1", None))
    assert built is not None
    opener = cast("functools.partial[Any]", built.open_app)
    assert opener.args == ("Disziplin",)


# ------------------------------------------------------------------ Pause: derselbe Core
@pytest.mark.parametrize("pc", [True, False])
def test_the_pause_goes_to_the_core_that_played(pc: bool) -> None:
    calls: list[tuple[str, str]] = []
    awake = [pc]

    def answer(request: httpx2.Request) -> httpx2.Response:
        host = "pc" if request.url.host == "100.64.0.1" else "mac"
        if host == "pc" and not awake[0]:
            raise httpx2.ConnectTimeout("aus", request=request)
        calls.append((host, request.url.path))
        return httpx2.Response(200, json={"status": "spielt"})

    transport = httpx2.MockTransport(answer)
    core = HttpCoreClient("http://100.64.0.1:8765", "g", transport=transport)
    core.here = HttpCoreClient("http://127.0.0.1:8765", "l", transport=transport)

    async def run() -> None:
        await core.start_song()
        awake[0] = True  # der PC ist inzwischen aufgewacht
        await core.pause_song()

    asyncio.run(run())
    assert calls[-1] == ("pc" if pc else "mac", "/v1/startmusik/pause")


def test_no_pause_without_a_start_song_before() -> None:
    calls: list[str] = []

    def answer(request: httpx2.Request) -> httpx2.Response:
        calls.append(request.url.path)
        return httpx2.Response(200, json={})

    core = HttpCoreClient("http://127.0.0.1:1", None, transport=httpx2.MockTransport(answer))
    asyncio.run(core.pause_song())
    assert calls == []


def test_the_example_config_names_the_switches() -> None:
    text = (Path(__file__).parents[1] / "jarvis.example.toml").read_text(encoding="utf-8")
    assert "klatsch_begruessung" in text and "pause_zur_begruessung" in text
