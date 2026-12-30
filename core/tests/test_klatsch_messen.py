"""Messwerte des Klatsch-Erkenners (`[voice] klatsch_messen`, ADR-026): nur Zahlen und Gründe."""

import re

import pytest

from jarvis_core.config.settings import VoiceConfig
from jarvis_voice.audio import tone
from jarvis_voice.clap import MAX_NOTES, ClapDetector, ClapNotes
from jarvis_voice.protocols import FRAME_SECONDS, State
from tests.test_voice_block_c import BANG, QUIET, feed
from tests.test_voice_session import WAKE, Rig

pytestmark = pytest.mark.anyio

SOFT = tone(1000, FRAME_SECONDS, level=0.25)  # RMS etwa 0,18: hörbar, aber unter der Schwelle


def _measured(frames: list[bytes]) -> tuple[list[str], list[bool]]:
    lines: list[str] = []
    detector = ClapDetector(0.3, ClapNotes(lines.append, clock=lambda: "14:46:25.123"))
    return lines, feed(detector, frames)


def test_a_hit_names_time_peak_length_and_gap() -> None:
    lines, hits = _measured([BANG, *[QUIET] * 5, BANG, QUIET, QUIET])
    assert hits.count(True) == 1
    assert len(lines) == 2
    assert "erstes Klatschen" in lines[0]
    assert lines[1] == "Klatschen 14:46:25.123: Pegel 0.64, Dauer 32 ms, Abstand 192 ms: Treffer"


@pytest.mark.parametrize(
    ("frames", "reason"),
    [
        ([BANG, QUIET, BANG, QUIET, QUIET], "zu schnell"),
        ([BANG, *[QUIET] * 30, BANG, QUIET], "zu langsam"),
        ([BANG] * 20 + [QUIET], "zu lang"),
        ([SOFT, QUIET, QUIET], "zu leise"),
        ([BANG, *[QUIET] * 5, BANG, *[QUIET] * 6, BANG, QUIET], "Ruhezeit"),
    ],
)
def test_half_hits_name_the_reason(frames: list[bytes], reason: str) -> None:
    lines, _hits = _measured(frames)
    assert reason in lines[-1]


def test_measuring_never_changes_what_counts() -> None:
    frames = [BANG, *[QUIET] * 5, BANG, *[SOFT] * 3, QUIET, BANG, QUIET, SOFT, *[QUIET] * 40] * 3
    assert _measured(frames)[1] == feed(ClapDetector(0.3), frames)


def test_longer_quiet_speech_is_not_noted() -> None:
    assert _measured([SOFT] * 30 + [QUIET] * 3)[0] == []


def test_the_log_cannot_grow_without_end() -> None:
    lines, _hits = _measured([SOFT, QUIET, QUIET] * (MAX_NOTES + 50))
    assert len(lines) == MAX_NOTES + 1 and "Ende" in lines[-1]


def _rig() -> tuple[Rig, list[str]]:
    rig = Rig()
    lines: list[str] = []

    async def open_all() -> None: ...

    rig.session.parts.clap = ClapDetector(0.3, ClapNotes(lines.append))
    rig.session.parts.clap_start = open_all
    return rig, lines


async def test_hey_jarvis_too_late_is_noted() -> None:
    rig, lines = _rig()
    await rig.frames(BANG, *[QUIET] * 6, BANG, QUIET, QUIET)
    rig.clock.now += 6.0
    await rig.frames(WAKE)
    assert rig.session.state is State.LISTENING
    assert re.search(
        r'"Hey Jarvis" kam zu spät: 6\.\d s nach dem Klatschen \(höchstens 5\)', lines[-1]
    )


async def test_hey_jarvis_in_time_or_without_claps_is_noted() -> None:
    rig, lines = _rig()
    await rig.frames(BANG, *[QUIET] * 6, BANG, QUIET, QUIET, WAKE)
    await rig.session.wait_idle()
    assert "Geste erkannt" in lines[-1]
    await rig.frames(WAKE)
    assert "ohne erkanntes Klatschen davor" in lines[-1]


def test_off_by_default() -> None:
    assert VoiceConfig().klatsch_messen is False
    assert ClapDetector(0.3).notes is None
