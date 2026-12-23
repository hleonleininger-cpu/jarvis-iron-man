"""Fester Wetterbefehl ohne Modell: Erkennung und Text."""

from typing import Any

import pytest

from jarvis_core.agent import befehle

WEATHER: dict[str, Any] = {
    "ok": True,
    "ort": "Berlin",
    "temperatur_c": 4.5,
    "gefuehlt_c": 1.0,
    "zustand": "bedeckt",
    "wind_kmh": 12.0,
    "vorhersage": [
        {
            "datum": "2026-12-15",
            "min_c": 1.0,
            "max_c": 5.0,
            "zustand": "bedeckt",
            "regen_prozent": 20,
        },
        {
            "datum": "2026-12-16",
            "min_c": 0.0,
            "max_c": 3.0,
            "zustand": "Schnee",
            "regen_prozent": 70,
        },
        {
            "datum": "2026-12-17",
            "min_c": 2.0,
            "max_c": 7.0,
            "zustand": "Regen",
            "regen_prozent": 90,
        },
    ],
}


@pytest.mark.parametrize(
    ("message", "place", "day"),
    [
        ("Wie ist das Wetter in Berlin?", "berlin", 0),
        ("Wetter Berlin", "berlin", 0),
        ("wie ist das wetter", "", 0),
        ("Wie ist das Wetter gerade?", "", 0),
        ("Jarvis, wie wird das Wetter morgen in Köln?", "köln", 1),
        ("Wetter morgen", "", 1),
        ("Wie wird das Wetter übermorgen in Dortmund?", "dortmund", 2),
    ],
)
def test_weather_phrases(message: str, place: str, day: int) -> None:
    found = befehle.parse_befehl(message)
    assert found is not None
    assert found.befehl is befehle.Befehl.WEATHER
    assert (found.text, found.day) == (place, day)


@pytest.mark.parametrize(
    "message",
    [
        "Wie ist das Wetter in Frankfurt am Main",  # drei Wörter: Sache des Modells
        "Wie ist das Wetter in Berlin und in Paris?",
        "Wetter in Berlin oder Hamburg, was ist besser",
        "Soll ich bei dem Wetter einen Schirm mitnehmen?",
        "Wetterbericht für das Wochenende in der Eifel bitte ausführlich",
    ],
)
def test_weather_questions_go_to_the_model(message: str) -> None:
    found = befehle.parse_befehl(message)
    assert found is None or found.befehl is not befehle.Befehl.WEATHER


def test_weather_text_today_and_tomorrow() -> None:
    today = befehle.weather_text(WEATHER, day=0)
    assert today is not None
    assert "Berlin" in today and "4.5 Grad" in today and "Regen 20 %" in today
    tomorrow = befehle.weather_text(WEATHER, day=1)
    assert tomorrow is not None
    assert "morgen" in tomorrow and "Schnee" in tomorrow and "0.0 bis 3.0" in tomorrow


def test_weather_text_day_after_tomorrow() -> None:
    text = befehle.weather_text(WEATHER, day=2)
    assert text == "Wetter übermorgen in Berlin: Regen, 2.0 bis 7.0 Grad, Regen 90 %."


def test_weather_text_is_none_without_data() -> None:
    assert befehle.weather_text({"ok": False, "fehler": "nicht gefunden"}, False) is None
    assert befehle.weather_text(None, False) is None
    assert befehle.weather_text({"ok": True, "ort": "X"}, True) is None  # keine Vorhersage


@pytest.mark.parametrize(
    ("message", "seconds"),
    [
        ("Timer 5 Minuten", 300),
        ("Stell einen Timer auf 10 Minuten", 600),
        ("Stelle mir einen Timer für 90 Sekunden", 90),
        ("Jarvis, Timer auf 1 Stunde", 3600),
        ("stell nen timer auf eine minute", 60),
    ],
)
def test_timer_phrases(message: str, seconds: int) -> None:
    found = befehle.parse_befehl(message)
    assert found is not None and found.befehl is befehle.Befehl.TIMER
    assert found.seconds == seconds


@pytest.mark.parametrize(
    "message",
    [
        "Timer für die Nudeln",
        "Stell einen Timer auf 5 Minuten und spiel Musik",
        "Wie lange läuft der Timer?",
    ],
)
def test_other_timer_sentences_go_to_the_model(message: str) -> None:
    found = befehle.parse_befehl(message)
    assert found is None or found.befehl is not befehle.Befehl.TIMER


def test_timer_started_text_reports_the_tool_result() -> None:
    assert befehle.timer_started_text(330, {"ok": True}) == "Timer gestellt: 5 Min 30 Sek."
    assert befehle.timer_started_text(60, {"ok": False, "fehler": "zu kurz"}) == "zu kurz"
    assert "nicht gestellt" in befehle.timer_started_text(60, {})
