""" "Fahr den PC herunter" und vor allem "Herunterfahren abbrechen" ohne Modell: für das Abbrechen
bleiben nur 60 Sekunden. Die Rückfrage aus der Policy bleibt."""

import sys
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, TextDelta, befehle, build_service
from jarvis_core.agent.befehle import Befehl, parse_befehl
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.policy import RiskClass


@pytest.fixture(autouse=True)
def not_at_the_mac(monkeypatch: pytest.MonkeyPatch) -> None:
    """Am Mac lehnt JARVIS "den PC" schon vorher ab; hier geht es um den Weg am PC."""
    monkeypatch.setattr(sys, "platform", "linux")


@pytest.mark.parametrize(
    ("said", "action", "device"),
    [
        ("Fahr den PC herunter", "herunterfahren", "pc"),
        ("Fahr bitte den Rechner runter.", "herunterfahren", ""),
        ("Mach den PC aus", "herunterfahren", "pc"),
        ("PC herunterfahren", "herunterfahren", "pc"),
        ("Schalte den Mac aus", "herunterfahren", "mac"),
        ("Starte den PC neu", "neustart", "pc"),
        ("PC neu starten", "neustart", "pc"),
        ("Schick den PC schlafen", "ruhezustand", "pc"),
        ("Versetz den Computer in den Energiesparmodus", "ruhezustand", ""),
        ("Herunterfahren abbrechen", "abbrechen", ""),
        ("Brich das Herunterfahren ab!", "abbrechen", ""),
        ("Neustart abbrechen", "abbrechen", ""),
        ("Doch nicht herunterfahren", "abbrechen", ""),
        ("Fahr den PC doch nicht herunter", "abbrechen", "pc"),
        ("Bitte fahr den PC nicht herunter", "abbrechen", "pc"),
        ("Fahr den PC bitte nicht herunter", "abbrechen", "pc"),
        ("Fahr bitte doch nicht herunter", "abbrechen", ""),
        ("Bitte nicht herunterfahren", "abbrechen", ""),
        ("Bitte fahr den PC herunter", "herunterfahren", "pc"),
    ],
)
def test_power_is_a_fixed_command(said: str, action: str, device: str) -> None:
    found = parse_befehl(said)
    assert found is not None
    assert (found.befehl, found.text, found.app) == (Befehl.POWER, action, device)


@pytest.mark.parametrize(
    "said",
    [
        "Mach den Bildschirm aus",
        "Mach die Musik aus",
        "Wie fahre ich den PC herunter?",
        "Fahr den PC um 23 Uhr herunter",
        "Schick mir den PC",
        "Starte neu",
        "Abbrechen",
    ],
)
def test_other_sentences_never_switch_off(said: str) -> None:
    found = parse_befehl(said)
    assert found is None or found.befehl is not Befehl.POWER


def test_at_the_mac_only_the_named_device_is_meant() -> None:
    assert befehle.pc_default("Mach den Mac aus") is None
    assert befehle.pc_default("Herunterfahren abbrechen") == "Herunterfahren abbrechen"
    assert befehle.power_refusal("mac", on_mac=False) and befehle.power_refusal("pc", on_mac=True)
    assert befehle.power_refusal("pc", on_mac=False) is None
    assert befehle.power_refusal("", on_mac=True) is None


async def _say(
    tmp_path: Path, said: str, approve: bool = True, tools: dict[str, RiskClass] | None = None
) -> tuple[str, list[str], list[str]]:
    noted = tmp_path / "getan.txt"
    pc = McpServerConfig(
        command="python",
        args=[str(Path(__file__).parent / "fake_mcp_server.py"), str(noted)],
        tools=tools
        or {"shutdown_pc": RiskClass.IRREVERSIBLE, "cancel_shutdown": RiskClass.WRITE_LOCAL},
        previews={} if tools else {"shutdown_pc": "preview_shutdown_pc"},
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"pc": pc})
    model = TestModel(custom_output_text="MODELL", call_tools=[])
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "t")
    text, asked = "", list[str]()
    async for event in service.stream(said, channel="cli"):
        if isinstance(event, TextDelta):
            text += event.text
        if isinstance(event, ConfirmRequested):
            asked.append(event.preview)
            assert service.broker.resolve(event.id, approve)
    return text, asked, noted.read_text(encoding="utf-8").split() if noted.exists() else []


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("said", "preview", "done"),
    [
        ("Fahr den PC herunter", "PC herunterfahren", "herunterfahren"),
        ("Starte den PC neu", "PC neu starten", "neustart"),
    ],
)
async def test_nothing_goes_off_without_a_yes(
    tmp_path: Path, said: str, preview: str, done: str
) -> None:
    text, asked, happened = await _say(tmp_path, said, approve=False)
    assert asked == [preview] and happened == [] and "läuft weiter" in text
    text, asked, happened = await _say(tmp_path, said)
    assert asked == [preview] and happened == [done]
    assert "60 Sekunden" in text and "abbrechen" in text and "Modell" not in text


@pytest.mark.anyio
async def test_cancelling_needs_no_question_and_no_model(tmp_path: Path) -> None:
    text, asked, happened = await _say(tmp_path, "Herunterfahren abbrechen")
    assert (text, asked, happened) == ("Herunterfahren abgebrochen.", [], ["abgebrochen"])


@pytest.mark.anyio
async def test_without_the_tool_nothing_else_is_tried(tmp_path: Path) -> None:
    tools = {"list_apps": RiskClass.READ}
    text, asked, happened = await _say(tmp_path, "Fahr den PC herunter", tools=tools)
    assert "nicht freigeschaltet" in text and (asked, happened) == ([], [])
