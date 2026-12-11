"""M9.3: fester Befehl "Lernstand" ohne Modell."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from jarvis_core.agent import befehle
from jarvis_core.agent.befehle import Befehl, Data, Request

NOW = datetime(2026, 12, 7, 9, 0, tzinfo=ZoneInfo("Europe/Berlin"))


@pytest.mark.parametrize(
    "text", ["Lernstand", "/lernstand", "Jarvis, was muss ich lernen?", "/lernen"]
)
def test_phrases(text: str) -> None:
    assert befehle.parse_befehl(text) == Request(Befehl.LERNSTAND)


@pytest.mark.parametrize("text", ["Wie ist mein Lernstand in Mathe?", "Ich will lernen"])
def test_longer_sentences_are_no_command(text: str) -> None:
    assert befehle.parse_befehl(text) is None


def test_text_with_cards_and_exam() -> None:
    academy: dict[str, Any] = {
        "ok": True,
        "faellig_gesamt": 12,
        "faecher": [{"fach": "Bio", "faellig": 8}, {"fach": "Mathe", "faellig": 4}],
        "naechste_klausur": {"fach": "Mathe", "tage_bis": 9, "datum": "2026-12-16"},
    }
    text = befehle.lernstand_text(Data(now=NOW, academy=academy))
    assert text == (
        "Lernstand: 12 Karteikarten fällig (Bio 8, Mathe 4). Nächste Klausur: Mathe in 9 Tagen (16.12.)."
    )


def test_text_without_cards_or_exam_and_without_server() -> None:
    empty: dict[str, Any] = {"ok": True, "faellig_gesamt": 0, "faecher": []}
    assert "Keine Karteikarten fällig. Keine Klausur eingetragen." in befehle.lernstand_text(
        Data(now=NOW, academy=empty)
    )
    tomorrow = {**empty, "naechste_klausur": {"fach": "Bio", "tage_bis": 1, "datum": "2026-12-08"}}
    assert "Bio morgen (08.12.)" in befehle.lernstand_text(Data(now=NOW, academy=tomorrow))
    assert "keine Daten" in befehle.lernstand_text(Data(now=NOW))


# ------------------------------------------------------------------ Erklärmodus (M9.4)
@pytest.mark.parametrize(
    "text",
    ["Erklärmodus", "Erklaermodus", "Schalte Erklärmodus", "/modus erklaeren", "explain mode"],
)
def test_explain_mode_phrases(text: str) -> None:
    from jarvis_core.agent import modi

    request = modi.parse_mode(
        text.replace("ein", "").strip() if text.startswith("Schalte") else text
    )
    assert request == modi.ModeRequest("erklaeren")


def test_explain_mode_only_changes_the_style() -> None:
    from jarvis_core.agent import modi

    profile = modi.profile("erklaeren", {})
    assert (
        profile.tools is None and profile.erinnerungen == "alle"
    )  # keine Einschränkung, nichts stumm
    assert "eine kurze Verständnisfrage" in profile.antwort and len(profile.antwort) <= 300
    assert modi.announce("erklaeren") == "Erklär-Modus ist aktiv."
    assert modi.parse_mode("Erklärmodus aus") == modi.ModeRequest(modi.NORMAL)
