"""Weitere Alltagssätze ohne Modell: Fenster, Klausuren, Ideen, Wochentag, Zeit bis zu einer
Uhrzeit und Wetter an einem Ort."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from jarvis_core.agent import befehle
from jarvis_core.agent.befehle import Befehl, parse_befehl, quick_answer

BERLIN = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 12, 24, 15, 50, tzinfo=BERLIN)


@pytest.mark.parametrize(
    ("said", "position"),
    [
        ("Mach das Fenster groß", "maximieren"),
        ("Maximiere das Fenster", "maximieren"),
        ("Fenster maximieren", "maximieren"),
        ("Minimier das Fenster bitte", "minimieren"),
        ("Mach das Fenster klein", "minimieren"),
        ("Mach das Fenster nach links", "links"),
        ("Schieb das Fenster nach rechts", "rechts"),
        ("Leg das Fenster auf die linke Seite", "links"),
        ("Fenster rechts", "rechts"),
        ("Stell das Fenster wieder her", "wiederherstellen"),
    ],
)
def test_windows_are_arranged_without_the_model(said: str, position: str) -> None:
    found = parse_befehl(said)
    assert found is not None and (found.befehl, found.text) == (Befehl.WINDOW, position)
    assert befehle.daily_call(found) == ("arrange_window", {"position": position})
    assert befehle.pc_default(said) == said  # am Mac gesagt: gemeint ist der PC


@pytest.mark.parametrize(
    "said", ["Mach das Fenster zu", "Putz das Fenster", "Wie mache ich das Fenster groß?"]
)
def test_other_window_sentences_do_not_arrange(said: str) -> None:
    found = parse_befehl(said)
    assert found is None or found.befehl is not Befehl.WINDOW


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("Welche Klausuren stehen an?", Befehl.EXAMS),
        ("Meine Klausuren", Befehl.EXAMS),
        ("Zeig meine Ideen", Befehl.IDEAS),
        ("Welche Ideen habe ich?", Befehl.IDEAS),
        ("Halt das Video an", Befehl.VIDEO_PAUSE),
        ("Video anhalten", Befehl.VIDEO_PAUSE),
        ("Lied zurück", Befehl.PREVIOUS),
        ("Überspring das", Befehl.NEXT),
        ("Lautlos", Befehl.VOLUME),
        ("Wer bist du?", Befehl.WHO),
    ],
)
def test_short_phrases(said: str, expected: Befehl) -> None:
    found = parse_befehl(said)
    assert found is not None and found.befehl is expected


def test_exams_and_ideas_are_read_out() -> None:
    exams: dict[str, Any] = {
        "ok": True,
        "klausuren": [
            {"fach": "Mathe", "datum": "2027-01-12", "tage_bis": 19, "thema": "Analysis"},
            {"fach": "Bio", "datum": "2026-12-25", "tage_bis": 1},
        ],
    }
    assert befehle.exams_text(exams) == (
        "Klausuren (2):\n- Mathe in 19 Tagen (12.01.), Analysis\n- Bio morgen (25.12.)"
    )
    assert befehle.exams_text({"ok": True, "klausuren": []}) == "Keine Klausur eingetragen."
    assert befehle.exams_text({"ok": False}) is None
    ideas: dict[str, Any] = {
        "ok": True,
        "anzahl": 2,
        "eintraege": [
            {"titel": "Sticker", "status": "neu"},
            {"titel": "App", "status": "verworfen"},
        ],
    }
    assert befehle.ideas_text(ideas) == "Ideen (1):\n- Sticker (neu)"
    assert befehle.ideas_text({"ok": True, "eintraege": []}) == "Keine Ideen notiert."
    assert befehle.ideas_text(None) is None


@pytest.mark.parametrize(
    ("said", "answer"),
    [
        ("Welcher Wochentag ist der 3. März?", "Der 3. März 2027 ist ein Mittwoch."),
        ("Auf welchen Tag fällt der 31. Dezember?", "Der 31. Dezember 2026 ist ein Donnerstag."),
        ("Was für ein Tag ist der 1. Mai 2028?", "Der 1. Mai 2028 ist ein Montag."),
        (
            "Wie lange ist es noch bis 18 Uhr?",
            "Bis 18:00 Uhr sind es noch 2 Stunden und 10 Minuten.",
        ),
        ("Wie viele Minuten noch bis 16 Uhr 30?", "Bis 16:30 Uhr sind es noch 40 Minuten."),
        (
            "Wie lange noch bis 8 Uhr?",
            "Bis morgen 08:00 Uhr sind es noch 16 Stunden und 10 Minuten.",
        ),
        ("Wie lange noch bis 15 Uhr 51?", "Bis 15:51 Uhr ist es noch 1 Minute."),
    ],
)
def test_dates_and_times_are_calculated(said: str, answer: str) -> None:
    found = quick_answer(said, NOW)
    assert found is not None and (found.befehl, found.text) == (Befehl.DIRECT, answer)


@pytest.mark.parametrize(
    "said", ["Welcher Wochentag ist der 31. Februar?", "Wie lange bis 25 Uhr?"]
)
def test_impossible_dates_go_to_the_model(said: str) -> None:
    assert quick_answer(said, NOW) is None


def test_waiting_time_is_right_when_the_clocks_change() -> None:
    evening = datetime(2027, 3, 27, 22, 0, tzinfo=BERLIN)  # in dieser Nacht fehlt eine Stunde
    found = quick_answer("Wie lange noch bis 8 Uhr?", evening)
    assert found is not None and "noch 9 Stunden." in found.text


@pytest.mark.parametrize(
    ("said", "place", "day"),
    [
        ("Wie warm ist es in Dortmund?", "dortmund", 0),
        ("Wie kalt wird es morgen in Bad Honnef?", "bad honnef", 1),
        ("Regnet es in Köln?", "köln", 0),
        ("Wie viel Grad sind es?", "", 0),
        ("Wie viel Grad haben wir draußen?", "", 0),
        ("Schneit es morgen?", "", 1),
    ],
)
def test_weather_questions(said: str, place: str, day: int) -> None:
    found = parse_befehl(said)
    assert found is not None
    assert (found.befehl, found.text, found.day) == (Befehl.WEATHER, place, day)


@pytest.mark.parametrize(
    "said", ["Wie warm ist es in meinem Zimmer?", "Wie kalt ist es in der Truhe"]
)
def test_a_room_is_no_place(said: str) -> None:
    assert parse_befehl(said) is None
