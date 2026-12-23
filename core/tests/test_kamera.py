"""M17.10: Ein Foto nur auf Ansage, nach einem Ja, nie aus der Ferne, Bild und Antwort bleiben lokal."""

from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, TextDelta, befehle, build_service
from jarvis_core.agent.cloud import stays_local
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.mcp_hub import hub
from jarvis_core.policy import RiskClass


@pytest.mark.parametrize(
    "said",
    [
        "Schau durch die Kamera",
        "Was halte ich in der Hand?",
        "Schau mal in die Kamera und sag mir was das ist",
    ],
)
def test_looking_through_the_camera_is_a_fixed_command(said: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is not None and request.befehl is befehle.Befehl.CAMERA
    assert request.text == said.strip()
    assert stays_local(said)


@pytest.mark.parametrize("said", ["Wie funktioniert eine Kamera?", "Was habe ich heute?"])
def test_other_questions_take_no_picture(said: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is None or request.befehl is not befehle.Befehl.CAMERA


def test_the_camera_counts_as_private() -> None:
    cfg = McpServerConfig(command="python", tools={"look_at_camera": RiskClass.WRITE_REVERSIBLE})
    assert hub._mail_tool(cfg, "look_at_camera")  # pyright: ignore[reportPrivateUsage]


async def _say(
    tmp_path: Path,
    approve: bool,
    channel: str = "cli",
    said: str = "Was halte ich in der Hand?",
) -> tuple[str, list[str], str]:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    camera = McpServerConfig(
        command="python",
        args=[fake, str(tmp_path / "x.txt")],
        tools={
            "look_at_camera": RiskClass.WRITE_REVERSIBLE,
            "scan_document": RiskClass.WRITE_REVERSIBLE,
        },
        previews={"look_at_camera": "preview_look_at_camera"},
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"camera": camera})
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(custom_output_text="MODELL", call_tools=[]), "t"
    )  # fmt: skip
    text, asked = "", list[str]()
    async for event in service.stream(said, channel=channel, session_id="s"):
        if isinstance(event, TextDelta):
            text += event.text
        if isinstance(event, ConfirmRequested):
            asked.append(event.preview)
            assert service.broker.resolve(event.id, approve)
    return text, asked, str(service.sessions.history("s"))


@pytest.mark.anyio
async def test_the_picture_is_taken_only_after_a_yes(tmp_path: Path) -> None:
    text, asked, history = await _say(tmp_path, approve=True)
    assert asked == ["Ein Foto aufnehmen"] and text == "Du hältst einen Stift."
    assert "Stift" not in history  # was die Kamera sah, gehört nicht ins Gespräch
    text, asked, _ = await _say(tmp_path, approve=False)
    assert asked and "kein Foto" in text


@pytest.mark.anyio
async def test_telegram_never_takes_a_picture(tmp_path: Path) -> None:
    text, asked, _ = await _say(tmp_path, approve=True, channel="telegram")
    assert asked == [] and "Stift" not in text


@pytest.mark.parametrize(
    ("said", "short", "keep"),
    [
        ("Scann das Blatt", False, False),
        ("Hey Jarvis, scan mir mal den Zettel ein und fass ihn zusammen", True, False),
        ("Scanne das Dokument mit Zusammenfassung", True, False),
        ("Scann den Brief als PDF", False, True),
        ("Lies das Arbeitsblatt vor und behalte das Bild", False, True),
    ],
)
def test_scan_sentences(said: str, short: bool, keep: bool) -> None:
    request = befehle.parse_befehl(said)
    assert request is not None and request.befehl is befehle.Befehl.SCAN
    assert befehle.scan_args(request.text) == {"zusammenfassen": short, "bild_behalten": keep}


@pytest.mark.anyio
async def test_a_sheet_is_scanned_after_a_yes_and_never_from_outside(tmp_path: Path) -> None:
    said = "Scann das Blatt und fass es zusammen"
    text, asked, history = await _say(tmp_path, approve=True, said=said)
    assert text == "Gespeichert. kurz=True bild=False Rechnung 84 Euro." and len(asked) == 1
    assert "Rechnung" not in history  # was auf dem Blatt steht, gehört nicht ins Gespräch
    text, _, _ = await _say(tmp_path, approve=False, said=said)
    assert "Gespeichert" not in text
    text, asked, _ = await _say(tmp_path, approve=True, channel="telegram", said=said)
    assert asked == [] and "Rechnung" not in text


def test_the_scanner_counts_as_private() -> None:
    cfg = McpServerConfig(command="python", tools={"scan_document": RiskClass.WRITE_REVERSIBLE})
    assert hub._mail_tool(cfg, "scan_document")  # pyright: ignore[reportPrivateUsage]
