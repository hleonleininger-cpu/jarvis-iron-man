"""J-019: Wecker und Timer auseinanderhalten, Aufgaben abhaken, Kalenderwoche, ohne Modell."""

from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from jarvis_core.agent.befehle import Befehl, parse_befehl, quick_answer
from tests.test_befehl_tagesablauf import _say, _service  # pyright: ignore[reportPrivateUsage]

ALARM = {"id": 1, "text": "Wecker 07:00", "restzeit": "6 Std."}
EGG = {"id": 2, "text": "Timer (10 Min.)", "restzeit": "4 Min."}
OVER = {"id": 3, "text": "Timer (5 Min.)", "restzeit": "0 Sek."}


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("said", "timers", "answer", "cancelled"),
    [("Timer aus", [ALARM, EGG], "Timer gestoppt.", [2]),
     ("Timer aus", [ALARM], "Es läuft kein Timer, nur: Wecker 07:00, noch 6 Std.", []),
     ("Timer aus", [EGG, OVER], "Timer gestoppt.", [2]),
     ("Timer aus", [OVER], "Es läuft kein Timer.", []),
     ("Lösch den Wecker", [ALARM, EGG], "Wecker gelöscht.", [1]),
     ("Lösch den Wecker", [EGG], "Es ist kein Wecker gestellt, nur: Timer (10 Min.), noch 4 Min.",
      []),
     ("Wecker aus", [], "Es ist kein Wecker gestellt.", []),
     ("Wecker aus", [ALARM, ALARM | {"id": 4}], "Es sind 2 Wecker gestellt.", [])],
)  # fmt: skip
async def test_a_timer_command_never_deletes_the_alarm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
    said: str, timers: list[dict[str, Any]], answer: str, cancelled: list[int],
) -> None:  # fmt: skip
    service = _service(tmp_path)
    done: list[int] = []

    async def read(_tool: str, _args: dict[str, Any], *_rest: object) -> Any:
        return {"ok": True, "timer": timers}

    async def write(tool: str, args: dict[str, Any]) -> Any:
        assert tool == "cancel_timer"
        done.append(args["id"])
        return {"ok": True}

    monkeypatch.setattr(service.hub, "read_tool", read)
    monkeypatch.setattr(service.hub, "call_internal_args", write)
    assert await _say(service, said) == answer
    assert done == cancelled


@pytest.mark.parametrize(
    "said",
    ["Wann klingelt mein Wecker?", "Welche Wecker sind gestellt?", "Ist ein Wecker gestellt"],
)
def test_asking_for_the_alarm_lists_the_timers(said: str) -> None:
    request = parse_befehl(said)
    assert request is not None and request.befehl is Befehl.TIMER_LIST


def test_calendar_week() -> None:
    new_year = datetime(2027, 1, 1, 9, 0, tzinfo=ZoneInfo("Europe/Berlin"))
    said = quick_answer("Welche Kalenderwoche haben wir?", new_year)
    assert said is not None and said.text == "Wir haben Kalenderwoche 53."


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("said", "answer", "done"),
    [("Hak Reifen wechseln ab", "Abgehakt: Reifen wechseln.", [1]),
     ("Hake bitte die Aufgabe Reifen ab.", "Abgehakt: Reifen wechseln.", [1]),
     ("Reifen wechseln ist erledigt", "Abgehakt: Reifen wechseln.", [1]),
     ("Markier Reifen wechseln als erledigt", "Abgehakt: Reifen wechseln.", [1]),
     ("Hak Mathe ab", "Dazu sind mehrere Aufgaben offen. Sag es genauer.", [])],
)  # fmt: skip
async def test_ticking_a_task(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, said: str, answer: str, done: list[int]
) -> None:
    ticked, reply = await _tick(tmp_path, monkeypatch, said)
    assert (ticked, reply) == (done, answer)


@pytest.mark.anyio
@pytest.mark.parametrize(
    "said", ["Das ist erledigt", "Hak Lesen ab", "Hak das ab", "Reifen ist erledigt", "Hak ma ab"]
)
async def test_unclear_ticks_go_to_the_model(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, said: str
) -> None:
    ticked, reply = await _tick(tmp_path, monkeypatch, said)
    assert ticked == []
    assert "Abgehakt" not in reply and "mehrere Aufgaben" not in reply


async def _tick(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, said: str
) -> tuple[list[int], str]:
    service = _service(tmp_path)
    ticked: list[int] = []
    entries = [
        {"id": 1, "text": "Reifen wechseln"}, {"id": 2, "text": "Mathe Seite 4"},
        {"id": 3, "text": "Mathe Seite 5"}, {"id": 4, "text": "das Auto waschen"},
    ]  # fmt: skip

    async def read(tool: str, _args: dict[str, Any], *_rest: object) -> Any:
        return {"ok": True, "eintraege": entries} if tool == "list_notes" else None

    async def write(tool: str, args: dict[str, Any]) -> Any:
        assert tool == "complete_note"
        ticked.append(args["id"])
        return {"ok": True}

    monkeypatch.setattr(service.hub, "read_tool", read)
    monkeypatch.setattr(service.hub, "call_internal_args", write)
    return ticked, await _say(service, said)
