"""Fester Wetterbefehl ohne Modell: Erkennung und Text."""

from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import TextDelta, befehle, build_service
from jarvis_core.agent.befehle import Befehl, parse_befehl
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass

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
        ("Brauche ich einen Regenschirm?", "", 0),
        ("Brauche ich in Dortmund einen Regenschirm?", "dortmund", 0),
        ("Brauch ich morgen in Köln eine Jacke?", "köln", 1),
        ("Brauche ich einen Regenschirm in Berlin?", "berlin", 0),
        ("Wie kalt ist es in Köln heute?", "köln", 0),
        ("Regnet es in Bad Homburg morgen?", "bad homburg", 1),
        ("Muss ich in Bad Homburg heute einen Schirm mitnehmen?", "bad homburg", 0),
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
        "Brauche ich in meinem Zimmer eine Jacke?",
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


@pytest.mark.parametrize(
    ("said", "day", "which"),
    [
        ("Wann geht die Sonne unter?", 0, "sonnenuntergang"),
        ("Wann geht heute die Sonne auf", 0, "sonnenaufgang"),
        ("Wann geht die Sonne morgen auf?", 1, "sonnenaufgang"),
        ("Wann ist Sonnenuntergang", 0, "sonnenuntergang"),
        ("Wann wird es dunkel?", 0, "sonnenuntergang"),
        ("Wann wird es morgen hell?", 1, "sonnenaufgang"),
    ],
)
def test_sun_questions_need_no_model(said: str, day: int, which: str) -> None:
    found = parse_befehl(said)
    assert found is not None and found.befehl is Befehl.WEATHER
    assert (found.day, found.answers) == (day, which)


def test_sun_answer_names_the_time_or_leaves_it_to_the_model() -> None:
    from jarvis_core.agent.befehle import sun_text

    data = {
        "ok": True,
        "ort": "Dortmund",
        "vorhersage": [{"sonnenuntergang": "16:25"}, {"sonnenuntergang": None}],
    }
    assert sun_text(data, 0, "sonnenuntergang") == (
        "Die Sonne geht heute in Dortmund um 16:25 Uhr unter."
    )
    assert sun_text(data, 1, "sonnenuntergang") is None
    assert sun_text(data, 0, "sonnenaufgang") is None
    assert sun_text({"ok": False}, 0, "sonnenuntergang") is None


@pytest.mark.parametrize("said", ["Habe ich Post?", "Hab ich neue Post", "Ist Post da?"])
def test_post_means_mails(said: str) -> None:
    found = parse_befehl(said)
    assert found is not None and found.befehl is Befehl.MAILS


def test_finishing_a_task_by_name() -> None:
    found = parse_befehl("Erledige die Aufgabe Reifen wechseln")
    assert found is not None and (found.befehl, found.text) == (Befehl.TICK, "Reifen wechseln")
    # Ohne "Aufgabe" ist es ein Auftrag an JARVIS, kein Abhaken.
    assert parse_befehl("Erledige meine Hausaufgaben") is None


@pytest.mark.anyio
async def test_the_sun_question_is_answered_from_the_weather_server(tmp_path: Path) -> None:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    weather = McpServerConfig(command="python", args=[fake], tools={"get_weather": RiskClass.READ})
    settings = Settings(
        data_dir=tmp_path / "data", mcp_servers={"weather": weather}, home_location="Dortmund"
    )
    model = TestModel(custom_output_text="MODELL", call_tools=[])
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "t")

    async def say(text: str) -> str:
        events = [e async for e in service.stream(text, channel="cli")]
        return "".join(e.text for e in events if isinstance(e, TextDelta))

    assert await say("Wann geht die Sonne unter?") == (
        "Die Sonne geht heute in Dortmund um 16:25 Uhr unter."
    )
    assert (
        await say("Wann geht morgen die Sonne unter?") == "MODELL"
    )  # die Attrappe kennt nur heute
