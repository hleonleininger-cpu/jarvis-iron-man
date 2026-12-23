"""M17.3: "Schließ Spotify" ohne Modell. Die Rückfrage aus der Policy bleibt."""

from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, TextDelta, build_service
from jarvis_core.agent.befehle import Befehl, parse_befehl
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.policy import RiskClass


@pytest.mark.parametrize(
    ("said", "app"),
    [
        ("Schließ Spotify", "Spotify"),
        ("Schließe bitte die Disziplin-App.", "Disziplin-App"),
        ("Hey Ultron, schliess Discord", "Discord"),
        ("Mach Spotify zu", "Spotify"),
        ("Beende den Editor bitte", "Editor"),
    ],
)
def test_closing_an_app_is_a_fixed_command(said: str, app: str) -> None:
    request = parse_befehl(said)
    assert request is not None and request.befehl is Befehl.CLOSE_APP
    assert request.text == app


@pytest.mark.parametrize(
    "said",
    [
        "Schließ die Ansicht",
        "Schließ das Fenster",
        "Schließ alle Tabs",
        "Beende den Fokus",
        "Beende das Diktat",
        "Schließ Spotify und Discord",
        "Mach die Augen auf und das Buch zu",
    ],
)
def test_other_things_are_not_mistaken_for_an_app(said: str) -> None:
    request = parse_befehl(said)
    assert request is None or request.befehl is not Befehl.CLOSE_APP


async def _say(tmp_path: Path, said: str, approve: bool) -> tuple[str, list[str], list[str]]:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    closed = tmp_path / "closed.txt"
    pc = McpServerConfig(
        command="python",
        args=[fake, str(closed)],
        tools={"close_app": RiskClass.WRITE_REVERSIBLE},
        previews={"close_app": "preview_close_app"},
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"pc": pc})
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(custom_output_text="MODELL", call_tools=[]), "t"
    )  # fmt: skip
    text, asked = "", list[str]()
    async for event in service.stream(said, channel="cli"):
        if isinstance(event, TextDelta):
            text += event.text
        if isinstance(event, ConfirmRequested):
            asked.append(event.preview)
            assert service.broker.resolve(event.id, approve)
    done = closed.read_text(encoding="utf-8").split() if closed.exists() else []
    return text, asked, done


@pytest.mark.anyio
async def test_the_app_is_closed_after_a_yes(tmp_path: Path) -> None:
    text, asked, done = await _say(tmp_path, "Schließ Spotify", approve=True)
    assert asked == ["Spotify schließen"] and done == ["Spotify"]
    assert text == "Spotify wird geschlossen."


@pytest.mark.anyio
async def test_a_no_leaves_the_app_open(tmp_path: Path) -> None:
    text, asked, done = await _say(tmp_path, "Schließ Spotify", approve=False)
    assert asked and done == []
    assert "nichts geschlossen" in text and "MODELL" not in text


@pytest.mark.anyio
async def test_an_unknown_app_goes_to_the_model_without_a_question(tmp_path: Path) -> None:
    text, asked, done = await _say(tmp_path, "Schließ Unbekannt", approve=True)
    assert (text, asked, done) == ("MODELL", [], [])


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("said", "expected"),
    [("Schließ Spotify", "nicht freigeschaltet"), ("Schließ den Browser", "MODELL")],
)
async def test_without_the_close_tool_nothing_else_is_closed(
    tmp_path: Path, said: str, expected: str
) -> None:
    """Am PC echt passiert: das Modell schloss stattdessen den Browser und meldete Erfolg."""
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    pc = McpServerConfig(command="python", args=[fake], tools={"list_apps": RiskClass.READ})
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"pc": pc})
    model = TestModel(custom_output_text="MODELL", call_tools=[])
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "t")
    events = [e async for e in service.stream(said, channel="cli")]
    assert expected in "".join(e.text for e in events if isinstance(e, TextDelta))


@pytest.mark.anyio
async def test_a_store_app_without_a_program_name_is_explained(tmp_path: Path) -> None:
    text, asked, done = await _say(tmp_path, "Schließ Laden", approve=True)
    assert "selbst schließen" in text and asked == [] and done == []
