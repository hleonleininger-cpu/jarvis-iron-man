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


def test_spoken_weather_is_shorter() -> None:
    found = {"ok": True, "ort": "Dortmund", "temperatur_c": 5, "gefuehlt_c": 2, "wind_kmh": 20}
    shown = befehle.weather_text(found, False)
    spoken = befehle.weather_text(found, False, spoken=True)
    assert shown is not None and spoken is not None
    assert "Wind" in shown and "gefühlt" in shown
    assert "Wind" not in spoken and "gefühlt" not in spoken and "5 Grad" in spoken


def test_photo_is_read_without_model() -> None:
    request = befehle.parse_befehl("Lies das Foto Schule/tafel.png")
    assert request is not None and request.befehl is Befehl.PHOTO
    assert request.text == "Schule/tafel.png"
    assert befehle.parse_befehl("Lies das Foto von gestern") is None
    assert "Hallo" in str(befehle.photo_text({"ok": True, "text": "Hallo"}))
    assert befehle.photo_text({"ok": False, "fehler": "Nicht gefunden."}) == "Nicht gefunden."


def test_appointment_is_recognized_so_no_note_is_offered() -> None:
    assert befehle.is_appointment("Trag am Montag 15 Uhr Zahnarzt ein.")
    assert befehle.is_appointment("Jarvis, trage morgen 9:30 Training ein")
    assert not befehle.is_appointment("Trag Milch in die Einkaufsliste ein")
    assert not befehle.is_appointment("Trag die Aufgabe um 15 Uhr ein")
    assert not befehle.is_appointment("Erinnere mich um 18 Uhr an Oma")


def test_shopping_note_allows_please() -> None:
    request = befehle.parse_befehl("Merk dir bitte: Milch kaufen")
    assert request is not None and request.text == "Milch kaufen"


def test_mail_to_self_is_recognized() -> None:
    assert befehle.is_mail_to_self("Schick eine Mail an mich: Test")
    assert befehle.is_mail_to_self("Jarvis, schreib mir eine E-Mail mit dem Einkaufszettel")
    assert not befehle.is_mail_to_self("Schick eine Mail an Lena: Test")
    assert not befehle.is_mail_to_self("Welche Mails habe ich?")


def test_mail_to_self_with_text_runs_without_model() -> None:
    request = befehle.parse_befehl("Schick eine Mail an mich: Einkaufszettel. Milch und Brot")
    assert request is not None and request.befehl is Befehl.MAIL_SELF
    draft = befehle.mail_self_draft(request.text)
    assert draft["an"] == "mich" and draft["betreff"] == "Einkaufszettel"
    assert draft["text"] == "Einkaufszettel. Milch und Brot"
    assert befehle.parse_befehl("Schick eine Mail an Lena: Hallo") is None
    assert befehle.parse_befehl("Schick eine Mail an mich") is None


def test_mail_to_self_reply() -> None:
    declined = "abgelehnt"
    assert "Drafts:7" in befehle.mail_self_reply({"ok": True, "id": "Drafts:7"}, declined)
    assert befehle.mail_self_reply(declined, declined).startswith("Abgebrochen")
    assert befehle.mail_self_reply({"ok": False, "fehler": "Kein Entwurfsordner."}, declined) == (
        "Kein Entwurfsordner."
    )
