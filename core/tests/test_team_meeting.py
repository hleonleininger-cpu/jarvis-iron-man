"""M14.4: Morgenmeeting ohne Modell, je Agent eine Zeile in eigener Tonlage."""

from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic import ValidationError

from jarvis_core.agent import befehle
from jarvis_core.api.app import VoiceEvent
from jarvis_core.config.settings import RoleConfig, RoutineConfig, Settings
from jarvis_voice.protocols import CoreDelta, CoreDone
from tests.test_team_rollen import SEEN, say, team_service
from tests.test_voice_session import FakeCore, Rig

NOW = datetime(2026, 12, 24, 7, 15, tzinfo=ZoneInfo("Europe/Berlin"))


def _tasks(*entries: tuple[str, str]) -> dict[str, Any]:
    return {"ok": True, "eintraege": [{"id": 1, "text": t, "kategorie": k} for k, t in entries]}


def test_everyone_reports_only_real_data() -> None:
    data = befehle.Data(now=NOW, home=None, mode="normal")
    data.events = [
        {"titel": "Zahnarzt", "start": "2026-12-24T09:30:00+01:00", "ganztaegig": False},
        {"titel": "Schach", "start": "2026-12-26T09:30:00+01:00", "ganztaegig": False},
    ]
    data.tasks = _tasks(("Astra", "Clip schneiden"), ("", "WLAN-Passwort"))
    school = {"ok": True, "hausaufgaben": [{"id": "1", "subject": "Mathe", "title": "S. 12"}]}
    lines = befehle.meeting_text(data, school, "Master").splitlines()
    assert lines == [
        "Jarvis: Guten Morgen, Master. Heute steht an: 09:30 Zahnarzt.",
        "Astra: Hier ist Astra. Offen habe ich: Clip schneiden.",
        "Neon: Hier ist Neon. Bei den Kunden liegt nichts an.",
        "Qwen: Hier ist Qwen. Hausaufgaben: Mathe S. 12.",
        "Athena: Hier ist Athena. Bei Planung und Zielen liegt nichts an.",
    ]


def test_missing_sources_are_said_and_not_invented() -> None:
    data = befehle.Data(now=NOW.replace(hour=15), home=None, mode="normal")
    lines = befehle.meeting_text(data, None, "Master").splitlines()
    assert lines[0] == "Jarvis: Hallo, Master. Den Kalender konnte ich nicht lesen."
    assert lines[3] == "Qwen: Hier ist Qwen. Für die Schule liegt nichts an."


@pytest.mark.parametrize(
    "said", ["Teammeeting", "Starte das Morgenmeeting", "Mach ein Team-Meeting"]
)
def test_the_meeting_is_a_fixed_command(said: str) -> None:
    found = befehle.parse_befehl(said)
    assert found is not None and found.befehl is befehle.Befehl.MEETING


@pytest.mark.anyio
async def test_the_meeting_runs_without_a_model_and_opens_its_view(tmp_path: Any) -> None:
    service = team_service(tmp_path)
    await say(service, "Aufgabe für Neon: Laden anrufen")
    with service.status.listen() as events:
        text = await say(service, "Teammeeting")
        kinds = [events.get_nowait() for _ in range(events.qsize())]
    assert "Neon: Hier ist Neon. Offen habe ich: Laden anrufen." in text.splitlines()
    assert any(e.kind == "view" and e.data["name"] == "meeting" for e in kinds)
    assert SEEN == []


@pytest.mark.anyio
async def test_the_routine_speaks_the_meeting(tmp_path: Any) -> None:
    text = await team_service(tmp_path).routine_text("meeting")
    assert text is not None and text.startswith("Jarvis: ") and "\nAstra: " in text
    assert RoutineConfig(name="Meeting", art="meeting", zeit="07:15").zeit == "07:15"


@pytest.mark.anyio
async def test_each_agent_has_its_own_pitch_in_an_answer() -> None:
    rig = Rig()
    rig.session.parts.core = FakeCore(
        [CoreDelta("Jarvis: Guten Morgen, Master.\nAstra: Hier ist Astra. Der Clip ist fertig.\n"),
         CoreDelta("Neon: Bei den Kunden ist nichts."), CoreDone("s")]
    )  # fmt: skip
    await rig.session._answer_with_core("Teammeeting")  # pyright: ignore[reportPrivateUsage]
    said = [text for text, _, _ in rig.tts.said]
    assert said == [
        "Guten Morgen, Master.", "Hier ist Astra. Der Clip ist fertig.",
        "Bei den Kunden ist nichts.",
    ] or said == [
        "Guten Morgen, Master.", "Hier ist Astra.", "Der Clip ist fertig.",
        "Bei den Kunden ist nichts.",
    ]  # fmt: skip
    assert rig.tts.pitches[0] == 1.0 and rig.tts.pitches[-1] == 0.9
    assert set(rig.tts.pitches[1:-1]) == {1.14}


@pytest.mark.anyio
async def test_the_announced_meeting_changes_the_voice_too() -> None:
    rig = Rig()
    await rig.session.announce("Jarvis: Guten Morgen, Master.\nQwen: Hier ist Qwen.")
    assert [text for text, _, _ in rig.tts.said] == ["Guten Morgen, Master.", "Hier ist Qwen."]
    assert rig.tts.pitches == [1.0, 1.24]
    await rig.session.announce("Timer (5 Min.)")
    assert rig.tts.pitches[-1] == 1.0


def test_only_team_names_reach_the_hud() -> None:
    assert VoiceEvent(event="agent", name="Astra").name == "Astra"
    assert VoiceEvent(event="agent", name="").name == ""
    with pytest.raises(ValidationError):
        VoiceEvent.model_validate({"event": "agent", "name": "Passwort 123"})
    with pytest.raises(ValidationError):
        VoiceEvent(event="agent")


def test_pitches_can_be_set_and_stay_in_range() -> None:
    settings = Settings(team={"astra": RoleConfig(tonhoehe=1.05)})
    assert settings.team_pitches() == {
        "Jarvis": 1.0,
        "Astra": 1.05,
        "Neon": 0.9,
        "Qwen": 1.24,
        "Athena": 1.07,
    }
    with pytest.raises(ValidationError):
        RoleConfig(tonhoehe=3.0)
