"""M17.10: eine offene Hand vor der Kamera stoppt nur die Sprachausgabe. Ohne echte Kamera."""

import asyncio
import math
import sys
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from pathlib import Path

import pytest

from jarvis_core.config.settings import Settings, VoiceConfig
from jarvis_voice import run as voice_run
from jarvis_voice.hand import CameraHands, Hand, HandStop, is_open_hand, parse_hands
from jarvis_voice.protocols import CoreConfirm, CoreDelta, CoreEvent, State
from mcp_servers.camera import mac
from tests.test_voice_session import FakeCore, FakeSink, FakeStt, Rig, answer

pytestmark = pytest.mark.anyio

needs_sh = pytest.mark.skipif(sys.platform == "win32", reason="braucht /bin/sh")


def hand(
    *,
    x: float = 0.8,
    y: float = 0.3,
    palm: float = 0.2,
    spread: float = 24.0,
    curled: int = 0,
    tilt: float = 0.0,
    sure: float = 0.9,
) -> Hand:
    """Eine Hand aus 14 Punkten; `curled` Finger sind eingerollt, `tilt` dreht sie (Grad)."""

    def turn(dx: float, dy: float) -> tuple[float, float, float]:
        a = math.radians(tilt)
        return (
            x + dx * math.cos(a) - dy * math.sin(a),
            y + dx * math.sin(a) + dy * math.cos(a),
            sure,
        )

    points = [turn(0, 0), turn(-0.7 * palm, 0.7 * palm)]
    for index in range(4):
        base = ((index - 1) * 0.28 * palm, palm)
        angle = math.radians((index - 1.5) / 3 * spread)
        reach = (0.45, 0.1) if index < curled else (0.45, 0.9)
        points.append(turn(*base))
        points += [
            turn(base[0] + part * palm * math.sin(angle), base[1] + part * palm * math.cos(angle))
            for part in reach
        ]
    return tuple(points)


def line(*hands: Hand) -> str:
    return "|".join(" ".join(f"{x:.4f},{y:.4f},{c:.2f}" for x, y, c in h) for h in hands)


# ------------------------------------------------------------------------- Was zählt als Hand
def test_only_a_raised_spread_hand_near_the_camera_is_open() -> None:
    assert is_open_hand(hand())
    assert is_open_hand(hand(tilt=20))
    assert not is_open_hand(hand(curled=4))  # Faust
    assert not is_open_hand(hand(curled=1))  # ein Finger eingerollt
    assert not is_open_hand(hand(spread=0))  # flach an Wange oder Kinn
    assert not is_open_hand(hand(tilt=80))  # liegt quer, stützt den Kopf
    assert not is_open_hand(hand(tilt=180))  # hängt nach unten
    assert not is_open_hand(hand(palm=0.05))  # jemand weit hinten im Raum
    assert not is_open_hand(hand(sure=0.1))  # Vision ist sich nicht sicher


def test_lines_from_the_helper_are_read_and_broken_ones_ignored() -> None:
    assert parse_hands("") == []
    assert [is_open_hand(h) for h in parse_hands(line(hand(), hand(curled=4)))] == [True, False]
    assert parse_hands("1,2") == []
    assert parse_hands("a,b,c " * 14) == []


def looks(judge: HandStop, *frames: list[Hand], start: float = 0.0, step: float = 0.125) -> bool:
    return any([judge.feed(hands, start + i * step) for i, hands in enumerate(frames)])


def test_a_hand_must_be_held_still_for_a_moment() -> None:
    assert looks(HandStop(), [], *[[hand()]] * 7)
    assert not looks(HandStop(), [], *[[hand()]] * 3, [])  # nur kurz im Bild


def test_waving_does_not_stop() -> None:
    waving = [[hand(x=0.8 + 0.15 * math.sin(i * 1.2))] for i in range(40)]
    assert not looks(HandStop(), [], *waving)


def test_a_hand_that_was_there_from_the_start_does_not_count_until_it_is_raised_again() -> None:
    judge = HandStop()
    assert not looks(judge, *[[hand()]] * 20)
    assert looks(judge, [], *[[hand()]] * 7, start=5.0)


def test_the_raised_hand_counts_even_with_another_hand_at_the_chin() -> None:
    chin = hand(x=0.4, spread=0)
    assert looks(HandStop(), [chin], *[[chin, hand()]] * 7)


# --------------------------------------------------------------------------- In der Sitzung
class FakeHands:
    def __init__(self) -> None:
        self.on = False
        self.starts = 0
        self.raise_hand: Callable[[], None] = lambda: None

    def start(self, on_stop: Callable[[], None]) -> None:
        self.on = True
        self.starts += 1
        self.raise_hand = on_stop

    def stop(self) -> None:
        self.on = False


class SlowSink(FakeSink):
    """Spielt, bis `stop` kommt oder der Test weiterschaltet."""

    def __init__(self) -> None:
        super().__init__()
        self.playing = asyncio.Event()
        self.release = asyncio.Event()

    async def play(self, pcm: bytes, sample_rate: int) -> None:
        await super().play(pcm, sample_rate)
        self.playing.set()
        await self.release.wait()

    def stop(self) -> None:
        super().stop()
        self.release.set()


def rig_with_hands(
    core: FakeCore | None = None, slow: bool = True
) -> tuple[Rig, FakeHands, SlowSink]:
    rig = Rig(stt=FakeStt(("Erzähl mir etwas", "de")), core=core)
    hands, sink = FakeHands(), SlowSink()
    rig.session.parts.hand = hands
    if slow:
        rig.session.parts.sink = sink
    return rig, hands, sink


async def start_speaking(rig: Rig, sink: SlowSink) -> asyncio.Task[None]:
    task = asyncio.create_task(rig.say_something())
    await asyncio.wait_for(sink.playing.wait(), 5)
    return task


async def test_a_hand_silences_the_answer_and_nothing_else() -> None:
    core = FakeCore(answer("Erster Satz kommt hier. ", "Zweiter Satz kommt hier."))
    rig, hands, sink = rig_with_hands(core)
    task = await start_speaking(rig, sink)
    assert hands.on

    hands.raise_hand()
    await asyncio.wait_for(task, 5)

    assert len(sink.played) == 1 and sink.stops >= 1
    assert rig.session.state is State.WAITING and not hands.on
    assert core.stops == 0 and core.confirmed == [] and len(core.asked) == 1  # kein Not-Aus


async def test_the_camera_is_only_on_while_he_speaks() -> None:
    rig, hands, sink = rig_with_hands(FakeCore(answer("Das ist die Antwort.")))
    await rig.frames()
    assert hands.starts == 0
    task = await start_speaking(rig, sink)
    assert hands.on
    sink.release.set()
    await asyncio.wait_for(task, 5)
    assert rig.session.state is State.LISTENING and not hands.on  # Folgefrage: Kamera ist aus


async def test_a_reminder_never_opens_the_camera() -> None:
    """Die Kamera geht erst nach "Hey Jarvis" an (ADR-041), nicht, wenn er von sich aus spricht."""
    rig, hands, _ = rig_with_hands(FakeCore(answer("Das ist die Antwort.")), slow=False)
    await rig.session.announce("Zahnarzt um drei")
    assert rig.sink.played and hands.starts == 0
    await rig.say_something()
    assert hands.starts == 1  # im Gespräch wie bisher


async def test_the_hud_hears_when_the_hand_camera_runs() -> None:
    rig, _, _ = rig_with_hands(FakeCore(answer("Das ist die Antwort.")), slow=False)
    seen: list[dict[str, object]] = []
    report = rig.session._report  # pyright: ignore[reportPrivateUsage]

    def spy(event: str, **fields: str | bool | int) -> None:
        if event == "camera":
            seen.append(dict(fields))
        report(event, **fields)

    rig.session._report = spy  # pyright: ignore[reportPrivateUsage]
    await rig.say_something()
    rig.session._close_hand()  # pyright: ignore[reportPrivateUsage]
    assert seen == [{"on": True}, {"on": False}]


async def test_a_late_hand_after_speaking_does_nothing() -> None:
    rig, hands, _ = rig_with_hands(FakeCore(answer("Das ist die Antwort.")), slow=False)
    await rig.say_something()
    stops = rig.sink.stops
    hands.raise_hand()
    await rig.session.wait_idle()
    assert rig.session.state is State.LISTENING and rig.sink.stops == stops


async def test_a_hand_during_a_question_never_confirms() -> None:
    ask = CoreConfirm("r1", "send_mail", "Mail an Max.", "Senden?", "IRREVERSIBLE", False)
    core = FakeCore([ask, CoreDelta("Fertig ist das jetzt.")])
    rig, hands, sink = rig_with_hands(core)
    task = await start_speaking(rig, sink)
    hands.raise_hand()
    await asyncio.wait_for(task, 5)
    assert core.confirmed == [] and core.stops == 0


async def test_the_camera_goes_off_while_a_question_waits_on_the_screen(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Danach bleibt der Zustand SPRICHT, obwohl niemand spricht: die Kamera richtet sich nach
    dem Ton, nicht nach der Anzeige."""
    monkeypatch.setattr("jarvis_voice.session.HAND_LINGER_SECONDS", 0.01)
    waiting = asyncio.Event()

    class Open(FakeCore):
        async def ask(self, text: str, session_id: str | None) -> AsyncGenerator[CoreEvent]:
            yield CoreConfirm("r1", "send_mail", "Mail an Max.", "Senden?", "IRREVERSIBLE", False)
            await waiting.wait()

    rig, hands, _ = rig_with_hands(Open(), slow=False)
    task = asyncio.create_task(rig.say_something())
    for _ in range(100):
        await asyncio.sleep(0.01)
        if hands.starts and not hands.on:
            break
    assert rig.session.state is State.SPEAKING and not hands.on
    waiting.set()
    await asyncio.wait_for(task, 5)


async def test_no_camera_in_sleep_mode() -> None:
    rig, hands, _ = rig_with_hands(slow=False)
    rig.session.sleep()
    await rig.session.announce("Wecker")
    assert rig.sink.played and hands.starts == 0


async def test_shutdown_turns_the_camera_off() -> None:
    rig, hands, sink = rig_with_hands(FakeCore(answer("Das ist die Antwort.")))
    task = await start_speaking(rig, sink)
    await rig.session.shutdown()
    assert not hands.on
    task.cancel()


async def test_a_broken_camera_never_breaks_the_answer() -> None:
    class Broken(FakeHands):
        def start(self, on_stop: Callable[[], None]) -> None:
            raise OSError

    rig, _, _ = rig_with_hands(FakeCore(answer("Das ist die Antwort.")), slow=False)
    rig.session.parts.hand = Broken()
    await rig.say_something()
    assert len(rig.sink.played) == 1


async def test_interrupting_an_announcement_also_drops_its_remaining_sentences() -> None:
    rig, _, sink = rig_with_hands()

    class ManySentences:
        metallic = False

        async def synthesize(
            self, text: str, language: str, whisper: bool, pitch: float = 1.0
        ) -> AsyncIterator[tuple[bytes, int]]:
            for _ in range(3):
                yield b"\0\0" * 1600, 16_000

    rig.session.parts.tts = ManySentences()
    task = asyncio.create_task(rig.session.announce("Guten Morgen"))
    await asyncio.wait_for(sink.playing.wait(), 5)
    rig.session.request_interrupt()
    await asyncio.wait_for(task, 5)
    await rig.session.wait_idle()
    assert len(sink.played) == 1 and rig.session.state is State.WAITING


# ------------------------------------------------------------------------- Das Hilfsprogramm
def script(tmp_path: Path, body: str) -> Path:
    program = tmp_path / "hand"
    program.write_text(f"#!/bin/sh\n{body}\n", encoding="utf-8")
    program.chmod(0o755)
    return program


async def until(done: Callable[[], bool]) -> bool:
    for _ in range(300):
        if done():
            return True
        await asyncio.sleep(0.01)
    return False


@needs_sh
async def test_the_helper_reports_a_held_hand_once_and_is_ended(tmp_path: Path) -> None:
    frames = "\n".join(["echo", *[f"echo '{line(hand())}'; sleep 0.05"] * 40, "sleep 30"])
    hands = CameraHands(script(tmp_path, frames), hold_seconds=0.2)
    seen: list[int] = []
    hands.start(lambda: seen.append(1))
    assert await until(lambda: bool(seen))
    process = hands.process
    assert process is not None
    hands.stop()
    assert await until(lambda: process.poll() is not None)  # beendet: das grüne Licht ist aus
    assert seen == [1]


@needs_sh
async def test_stopping_right_after_starting_leaves_no_process(tmp_path: Path) -> None:
    marker = tmp_path / "lief-weiter"
    hands = CameraHands(script(tmp_path, f"sleep 0.4; touch '{marker}'"))
    for _ in range(5):
        hands.start(lambda: None)
        hands.stop()
    await asyncio.sleep(0.7)
    assert not marker.exists()


@needs_sh
async def test_without_permission_it_tells_once_and_stays_off(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    hands = CameraHands(script(tmp_path, "exit 3"))
    hands.start(lambda: None)
    assert await until(lambda: hands.failed)
    hands.stop()
    hands.start(lambda: None)
    assert hands.process is None
    assert capsys.readouterr().err.count("Kamera") == 1


@needs_sh
async def test_after_the_time_limit_it_works_again_next_time(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = tmp_path / "starts"
    hands = CameraHands(script(tmp_path, f"echo x >> '{runs}'; exit 4"))
    for count in (1, 2):
        hands.start(lambda: None)
        assert await until(lambda: runs.exists() and runs.read_text().count("x") == count)  # noqa: B023
        assert await until(lambda: hands.process is None)
    assert not hands.failed
    assert capsys.readouterr().err == ""


# ---------------------------------------------------------------------------- Einschalten
def test_it_is_off_by_default_and_then_builds_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*_: object) -> Path:
        raise AssertionError("ohne Schalter kein Kameraprogramm")

    monkeypatch.setattr(mac, "helper_program", never)
    assert VoiceConfig().hand_stop is False
    assert voice_run.build_hands(Settings().voice) is None


def test_switched_on_it_uses_the_own_helper_only_on_a_mac(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    built: list[tuple[object, ...]] = []

    def helper(*args: object) -> Path:
        built.append(args)
        return tmp_path / "hand"

    monkeypatch.setattr(mac, "helper_program", helper)
    config = VoiceConfig(hand_stop=True)
    monkeypatch.setattr(sys, "platform", "win32")
    assert voice_run.build_hands(config) is None and built == []
    monkeypatch.setattr(sys, "platform", "darwin")
    assert isinstance(voice_run.build_hands(config), CameraHands)
    assert built == [(mac.HAND_SOURCE, "hand")] and mac.HAND_SOURCE.is_file()

    def broken(*_: object) -> Path:
        raise mac.CameraError("nicht übersetzt")

    monkeypatch.setattr(mac, "helper_program", broken)
    assert voice_run.build_hands(config) is None  # JARVIS spricht trotzdem
    assert "Handstopp" in capsys.readouterr().err


def test_the_helper_neither_stores_nor_sends_pictures() -> None:
    source = mac.HAND_SOURCE.read_text(encoding="utf-8")
    for word in ("write(to", "FileManager", "URLSession", "jpeg", "PhotoOutput", "Network"):
        assert word not in source
    assert "readDataToEndOfFile" in source  # endet mit JARVIS, auch bei einem Absturz
    # und spätestens nach fünf Minuten, auch wenn JARVIS nur hängt
    assert "let longestSeconds = 300.0" in source
    assert "deadline: .now() + longestSeconds) { exit(4) }" in source
