"""Feste Befehle für Mail und Musik (ohne Modell)."""

import pytest
from pydantic_ai.messages import ModelResponse, ToolCallPart

from jarvis_core.agent import befehle
from jarvis_core.agent.befehle import Befehl
from jarvis_core.agent.service import claims_unbacked_change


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


def test_shopping_note_without_model() -> None:
    request = befehle.parse_befehl("Merk dir: Milch kaufen")
    assert request is not None and request.befehl is Befehl.SHOPPING
    assert request.text == "Milch kaufen"
    assert befehle.parse_befehl("Merk dir: morgen Milch kaufen") is None
    assert befehle.parse_befehl("Merk dir: ich mag Kaffee") is None


def test_click_claim_without_click_tool() -> None:
    assert claims_unbacked_change('Der Link "Learn more" wurde angeklickt.', [])
    assert not claims_unbacked_change("Der Link wurde nicht angeklickt.", [])
    clicked = ModelResponse(parts=[ToolCallPart("browser_click", {})])
    assert not claims_unbacked_change("Der Link wurde angeklickt.", [clicked])
