"""M17.3: Alltagssätze, die bisher unnötig beim langsamen Modell landeten."""

import pytest

from jarvis_core.agent.befehle import Befehl, parse_befehl


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("Wie spät haben wir es?", Befehl.TIME),
        ("Wie viel Uhr haben wir?", Befehl.TIME),
        ("Welches Datum haben wir heute?", Befehl.DATE),
        ("Welcher Wochentag ist heute?", Befehl.DATE),
        ("Was für ein Datum haben wir", Befehl.DATE),
        ("Musik aus", Befehl.PAUSE),
        ("Mach die Musik aus", Befehl.PAUSE),
        ("Stoppe die Musik", Befehl.PAUSE),
        ("Halt die Musik an", Befehl.PAUSE),
        ("Skip", Befehl.NEXT),
        ("Bildschirm sperren", Befehl.LOCK),
        ("PC sperren", Befehl.LOCK),
        ("Was sind meine Termine heute?", Befehl.CALENDAR_LIST),
        ("Starte Spotify", Befehl.OPEN_APP),
        ("Starte Discord bitte", Befehl.OPEN_APP),
    ],
)
def test_everyday_sentences_need_no_model(said: str, expected: Befehl) -> None:
    request = parse_befehl(said)
    assert request is not None and request.befehl is expected


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("Starte den Fokus", Befehl.FOCUS),
        ("Starte Fokus 30", Befehl.FOCUS),
        ("Starte einen Timer auf 5 Minuten", Befehl.TIMER),
    ],
)
def test_start_still_means_focus_and_timer(said: str, expected: Befehl) -> None:
    request = parse_befehl(said)
    assert request is not None and request.befehl is expected


@pytest.mark.parametrize("said", ["Starte den PC neu", "Starte die Aufnahme", "Starte das Diktat"])
def test_other_things_to_start_are_not_apps(said: str) -> None:
    request = parse_befehl(said)
    assert request is None or request.befehl is not Befehl.OPEN_APP


@pytest.mark.parametrize(
    ("said", "app"),
    [("Schließ ChatGPT", "ChatGPT"), ("Schließ Vorschau", "Vorschau"), ("Beende Timery", "Timery")],
)
def test_app_names_that_merely_start_like_other_things(said: str, app: str) -> None:
    """Am Mac gesehen: "chat" ohne Wortgrenze hielt ChatGPT für das Gespräch."""
    request = parse_befehl(said)
    assert request is not None and request.befehl is Befehl.CLOSE_APP and request.text == app


@pytest.mark.parametrize(
    "said", ["Schließ die Vorschau", "Schließ den Chat", "Schließ das Fenster"]
)
def test_views_of_jarvis_are_still_not_apps(said: str) -> None:
    request = parse_befehl(said)
    assert request is None or request.befehl is not Befehl.CLOSE_APP
