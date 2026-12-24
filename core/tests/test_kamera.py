"""M17.10: Ein Foto nur auf Ansage, nach einem Ja, nie aus der Ferne, Bild und Antwort bleiben lokal."""

import sqlite3
from pathlib import Path

import pytest
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, TextDelta, befehle, build_service
from jarvis_core.agent.cloud import stays_local
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.mcp_hub import hub
from jarvis_core.policy import RiskClass
from jarvis_core.status import SNAPSHOT_KINDS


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
    frei: bool = False,
    local: bool = True,
    call_tools: list[str] | None = None,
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
        im_gespraech_frei=["look_at_camera"] if frei else [],
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"camera": camera})
    service = build_service(
        settings, AuditLog(settings.audit_db_path),
        TestModel(custom_output_text="MODELL", call_tools=call_tools or []), "t",
    )  # fmt: skip
    text, asked = "", list[str]()
    async for event in service.stream(said, channel=channel, session_id="s", local=local):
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


# ADR-041: im Gespräch nach "Hey Jarvis" ein Foto ohne Rückfrage, nur mit Masters Schalter.
def _decisions(tmp_path: Path) -> list[str]:
    with sqlite3.connect(Settings(data_dir=tmp_path / "data").audit_db_path) as conn:
        rows = conn.execute("SELECT decision FROM audit WHERE tool = 'look_at_camera' ORDER BY id")
        return [row[0] for row in rows]


@pytest.mark.anyio
async def test_in_a_conversation_the_picture_needs_no_yes(tmp_path: Path) -> None:
    text, asked, history = await _say(tmp_path, approve=False, channel="voice", frei=True)
    assert asked == [] and text == "Du hältst einen Stift."
    assert "Stift" not in history
    assert _decisions(tmp_path) == ["ALLOW_CONVERSATION"]  # im Audit steht, warum


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("channel", "local", "frei"),
    [
        ("voice", True, False),  # Vorgabe: der Schalter ist aus
        ("cli", True, True),  # getippt, kein Gespräch
        ("api", True, True),  # HUD
        ("voice", False, True),  # Sprachclient auf einem anderen Gerät
    ],
)
async def test_everything_else_still_asks(
    tmp_path: Path, channel: str, local: bool, frei: bool
) -> None:
    text, asked, _ = await _say(tmp_path, False, channel, frei=frei, local=local)
    assert len(asked) == 1 and "kein Foto" in text


@pytest.mark.anyio
@pytest.mark.parametrize("channel", ["telegram", "discord"])
async def test_the_switch_never_opens_the_camera_to_the_outside(
    tmp_path: Path, channel: str
) -> None:
    text, asked, _ = await _say(tmp_path, True, channel, frei=True, local=False)
    assert asked == [] and "Stift" not in text


@pytest.mark.anyio
async def test_the_model_never_takes_a_picture_on_its_own(tmp_path: Path) -> None:
    """Ohne Rückfrage nur auf Masters eigenen Satz: eine Webseite könnte das Modell dazu bringen."""
    said = "Benutze bitte look_at_camera für meine Kamera"
    _, asked, _ = await _say(
        tmp_path, False, "voice", said=said, frei=True, call_tools=["look_at_camera"]
    )
    assert len(asked) == 1


@pytest.mark.anyio
async def test_scanning_writes_a_file_and_still_asks(tmp_path: Path) -> None:
    _, asked, _ = await _say(tmp_path, False, "voice", said="Scann das Blatt", frei=True)
    assert len(asked) == 1


def test_only_the_picture_can_be_switched_free() -> None:
    tools = {"scan_document": RiskClass.WRITE_REVERSIBLE}
    with pytest.raises(ValidationError):
        McpServerConfig(command="python", tools=tools, im_gespraech_frei=["scan_document"])  # pyright: ignore[reportArgumentType]
    with pytest.raises(ValidationError, match="im_gespraech_frei"):
        McpServerConfig(command="python", tools=tools, im_gespraech_frei=["look_at_camera"])


@pytest.mark.parametrize("said", ["Mach ein Foto", "Hey Jarvis, mach mal bitte ein Foto von mir!"])
def test_a_plain_photo_order_is_the_camera_command(said: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is not None and request.befehl is befehle.Befehl.CAMERA
    assert request.text == ""  # dann fragt der Server selbst, was zu sehen ist
    assert stays_local(said)


@pytest.mark.parametrize("said", ["Mach ein Foto vom Bildschirm", "Wie mache ich ein gutes Foto?"])
def test_other_photos_are_not_the_camera(said: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is None or request.befehl is not befehle.Befehl.CAMERA


@pytest.mark.anyio
async def test_the_hud_shows_when_the_camera_is_used(tmp_path: Path) -> None:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    camera = McpServerConfig(
        command="python",
        args=[fake, str(tmp_path / "x.txt")],
        tools={"look_at_camera": RiskClass.WRITE_REVERSIBLE},
        im_gespraech_frei=["look_at_camera"],
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"camera": camera})
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(call_tools=[]), "t"
    )
    with service.status.listen() as queue:
        async for _ in service.stream("Mach ein Foto", channel="voice"):
            pass
        events = [queue.get_nowait() for _ in range(queue.qsize())]
    assert [e.data for e in events if e.kind == "camera"] == [{"on": True}, {"on": False}]
    assert "camera" in SNAPSHOT_KINDS  # auch ein HUD, das erst jetzt dazukommt, zeigt es
