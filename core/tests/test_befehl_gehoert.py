"""So schreibt Whisper gesprochene Sätze wirklich auf (Sprachtest 23.12.2026)."""

import pytest

from jarvis_core.agent import befehle
from jarvis_voice.commands import Command, parse_command


def known(message: str) -> tuple[str, str, int, int] | None:
    request = befehle.parse_befehl(message)
    if request is None:
        return None
    return request.befehl.value, request.text, request.seconds, request.day


@pytest.mark.parametrize(
    ("heard", "meant"),
    [
        ("Stell einen Timer auf fünf Minuten.", "Stell einen Timer auf 5 Minuten"),
        ("Stell einen Timer auf eine Minute", "Stell einen Timer auf 1 Minute"),
        ("Stell einen Timer auf fünfundvierzig Sekunden", "Stell einen Timer auf 45 Sekunden"),
        ("Stopp den Time.", "Stopp den Timer"),
        ("Macht das Audi rot.", "Mach das HUD rot"),
        ("Macht das Hau d. Rot.", "Mach das HUD rot"),
        ("Macht den Editor auf.", "Mach den Editor auf"),
        ("Zeigt mir meine Termine.", "Zeig mir meine Termine"),
        ("Mach leise.", "Mach leiser"),
        ("Mach Luise.", "Mach leiser"),
        ("Wie ist das weiter morgen?", "Wie ist das Wetter morgen"),
        ("Such mit 3 Fahrräder raus bis 300 Euro.", "Such mir 3 Fahrräder raus bis 300 Euro"),
        ("Rechen 144 geteilt durch 12.", "Rechne 144 geteilt durch 12"),
        ("Löschet den Termin, zahnarzt von morgen.", "Lösche den Termin zahnarzt von morgen"),
        ("Fokus 5 und 20 Minuten.", "Fokus 25 Minuten"),
        ("Spiel der von das Radio.", "Spiel davon das Radio"),
        ("Öffnest Spotify.", "Öffne Spotify"),
        ("Suche auf YouTube noch Schach.", "Suche auf YouTube nach Schach"),
        ("Videopause.", "Video Pause"),
        ("Macht das Audio rot.", "Mach das HUD rot"),
    ],
)
def test_heard_sentence_means_the_same(heard: str, meant: str) -> None:
    assert known(meant) is not None
    assert known(heard) == known(meant)


def test_reminder_with_a_number_word() -> None:
    request = befehle.parse_befehl("Erinnere mich in fünf Minuten an Tee")
    assert request is not None and request.befehl is befehle.Befehl.REMIND


@pytest.mark.parametrize(
    "said", ["Macht das Sinn?", "Stellt das ein Problem dar?", "Spielt der BVB heute?"]
)
def test_questions_are_not_turned_into_orders(said: str) -> None:
    assert befehle.parse_befehl(said) is None


def test_good_night_as_whisper_writes_it() -> None:
    assert parse_command("Guten Nacht!") is Command.SLEEP
