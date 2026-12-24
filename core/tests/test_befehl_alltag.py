"""M17.3: Alltagssätze, die bisher unnötig beim langsamen Modell landeten."""

from datetime import datetime

import pytest

from jarvis_core.agent.befehle import Befehl, parse_befehl, quick_answer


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


@pytest.mark.parametrize(
    ("said", "kind"),
    [
        ("Hab ich Hausaufgaben?", Befehl.HOMEWORK),
        ("Habe ich noch Hausaufgaben?", Befehl.HOMEWORK),
        ("Wie viele Mails habe ich?", Befehl.MAILS),
        ("Lies mir die Nachrichten vor", Befehl.NEWS),
        ("Was läuft gerade für ein Lied?", Befehl.NOW_PLAYING),
        ("Was ist das für ein Lied?", Befehl.NOW_PLAYING),
        ("Was muss ich noch machen?", Befehl.TASKS_OPEN),
        ("Was habe ich mir notiert?", Befehl.TASKS_OPEN),
        ("Zeig meine Notizen", Befehl.TASKS_OPEN),
        ("Was mache ich am Freitag?", Befehl.CALENDAR_LIST),
    ],
)
def test_everyday_phrasings_need_no_model(said: str, kind: Befehl) -> None:
    request = parse_befehl(said)
    assert request is not None and request.befehl is kind


def test_focus_mode_with_a_length() -> None:
    request = parse_befehl("Starte den Fokusmodus für 40 Minuten")
    assert request is not None and (request.befehl, request.minutes) == (Befehl.FOCUS, 40)


def test_coin_dice_good_night_and_tomorrows_date() -> None:
    def said(text: str) -> str:
        request = quick_answer(text, datetime(2026, 12, 31, 22, 0))
        assert request is not None and request.befehl is Befehl.DIRECT
        return request.text

    assert {said("Wirf eine Münze") for _ in range(60)} == {"Kopf.", "Zahl."}
    assert {said("Würfel mal") for _ in range(200)} == {f"Eine {n}." for n in range(1, 7)}
    assert said("Gute Nacht") == "Gute Nacht."
    assert said("Welcher Tag ist morgen?") == "Morgen ist Freitag, der 01.01.2027."


def test_similar_sentences_still_go_to_the_model() -> None:
    for text in ("Was muss ich noch machen, bevor ich fliege?", "Wie viele Mails sind normal?",
                 "Was mache ich am Freitag mit Paul?", "Lies mir die Nachrichten von Mama vor"):  # fmt: skip
        assert parse_befehl(text) is None, text
