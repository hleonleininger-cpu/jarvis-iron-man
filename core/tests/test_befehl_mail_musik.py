"""Feste Befehle für Mail und Musik (ohne Modell)."""

import pytest

from jarvis_core.agent import befehle
from jarvis_core.agent.befehle import Befehl


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Welche ungelesenen Mails habe ich?", Befehl.MAILS),
        ("Jarvis, was läuft gerade?", Befehl.NOW_PLAYING),
        ("Pause", Befehl.PAUSE),
        ("Nächstes Lied", Befehl.NEXT),
        ("Voriges Lied", Befehl.PREVIOUS),
    ],
)
def test_phrases(message: str, expected: Befehl) -> None:
    request = befehle.parse_befehl(message)
    assert request is not None and request.befehl is expected


@pytest.mark.parametrize(
    "message", ["Lies die Mail von Lena", "Weiter", "Mach eine Pause von 5 Minuten"]
)
def test_other_sentences_go_to_the_model(message: str) -> None:
    assert befehle.parse_befehl(message) is None


def test_mails_text() -> None:
    result = {"ok": True, "mails": [{"von": "Lena", "betreff": "Hallo"}, {"von": "x"}]}
    assert befehle.mails_text(result) == (
        "Ungelesene Mails (2):\n- Lena: Hallo\n- x: (ohne Betreff)"
    )
    assert befehle.mails_text({"ok": True, "mails": []}) == "Keine ungelesenen Mails."
    assert befehle.mails_text({"ok": False}) is None
    assert befehle.mails_text(None) is None


def test_now_playing_text() -> None:
    song = {"ok": True, "spielt": True, "titel": "Lied", "von": "Band"}
    assert befehle.now_playing_text(song) == "Läuft: Lied von Band."
    assert befehle.now_playing_text(song | {"spielt": False}) == "Pausiert: Lied von Band."
    assert befehle.now_playing_text({"ok": True, "spielt": False}) == "Gerade läuft nichts."
    assert befehle.now_playing_text({"ok": False}) is None


def test_failure_text() -> None:
    assert befehle.failure_text({"ok": False, "fehler": "Kein Gerät."}) == "Kein Gerät."
    assert befehle.failure_text(None) is None
    assert befehle.failure_text({"ok": False}) is None
