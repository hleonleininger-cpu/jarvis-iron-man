"""Feste Befehle zum Nachschlagen: Timer, Hausaufgaben, Wasser (ohne Modell)."""

import pytest

from jarvis_core.agent import befehle
from jarvis_core.agent.befehle import Befehl


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Welche Timer laufen?", Befehl.TIMER_LIST),
        ("Wie lange läuft der Timer noch?", Befehl.TIMER_LIST),
        ("Jarvis, welche Hausaufgaben habe ich?", Befehl.HOMEWORK),
        ("Hausaufgaben", Befehl.HOMEWORK),
        ("Wie viel Wasser habe ich heute getrunken?", Befehl.WATER),
        ("/wasser", Befehl.WATER),
    ],
)
def test_lookup_phrases(message: str, expected: Befehl) -> None:
    request = befehle.parse_befehl(message)
    assert request is not None and request.befehl is expected
    assert expected in befehle.LOOKUPS


@pytest.mark.parametrize(
    "message",
    [
        "Trag 500 ml Wasser für gestern ein",
        "Lösch die Hausaufgaben",
        "Warum läuft der Timer so lange?",
    ],
)
def test_other_sentences_go_to_the_model(message: str) -> None:
    assert befehle.parse_befehl(message) is None


def test_homework_text_reads_v_skips_done_and_deleted_and_sorts_by_due() -> None:
    result = {
        "ok": True,
        "hausaufgaben": [
            {"id": "a", "v": {"subject": "Mathe", "title": "Blatt 3", "due": "2026-12-20"}},
            {"id": "b", "v": {"subject": "Deutsch", "title": "Aufsatz", "due": "2026-12-17"}},
            {"id": "c", "v": {"subject": "Bio", "title": "Test", "done": True}},
            {"id": "d", "v": None},
        ],
    }
    assert befehle.homework_text(result) == (
        "Offene Hausaufgaben (2):\n- Deutsch: Aufsatz (fällig 17.12.)\n"
        "- Mathe: Blatt 3 (fällig 20.12.)"
    )
    assert befehle.homework_text({"ok": True, "hausaufgaben": []}) == "Keine offenen Hausaufgaben."
    assert befehle.homework_text({"ok": False}) is None
    assert befehle.homework_text(None) is None


def test_water_text() -> None:
    base = {"ok": True}
    assert befehle.water_text(base | {"tageslog": {"v": {"water": 2500}}}) == (
        "Heute sind 2500 ml Wasser eingetragen."
    )
    assert befehle.water_text(base | {"tageslog": None}) == "Heute sind 0 ml Wasser eingetragen."
    assert befehle.water_text(base) is None
    assert befehle.water_text(base | {"tageslog": "kaputt"}) is None
    assert befehle.water_text({"ok": False, "tageslog": None}) is None


def test_timers_text() -> None:
    running = {"ok": True, "timer": [{"text": "Nudeln", "restzeit": "3 Min."}]}
    assert befehle.timers_text(running) == "Nudeln: noch 3 Min."
    assert befehle.timers_text({"ok": True, "timer": []}) == "Es läuft kein Timer."
    expired = {"ok": True, "timer": [{"text": "Alt", "restzeit": "0 Sek."}]}
    assert befehle.timers_text(expired) == "Es läuft kein Timer."
    assert befehle.timers_text({"ok": False}) is None
