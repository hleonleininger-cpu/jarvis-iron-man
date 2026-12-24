"""M17.17: "Bring dir bei ..." startet nach Rückfrage einen Bau-Auftrag am eigenen Code."""

from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, TextDelta, befehle, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.policy import RiskClass


@pytest.mark.parametrize(
    ("said", "wish"),
    [
        ("Bring dir bei, Witze zu erzählen", "Witze zu erzählen"),
        ("Jarvis, erweitere dich um eine Einkaufsliste.", "eine Einkaufsliste"),
        ("Programmier dir selbst eine Stoppuhr ein", "eine Stoppuhr"),
        ("Bau dir einen Würfel ein!", "einen Würfel"),
    ],
)
def test_extending_itself_is_a_fixed_command(said: str, wish: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is not None and request.befehl is befehle.Befehl.SELF_EXTEND
    assert request.text == wish


@pytest.mark.parametrize(
    "said",
    ["Bring mir bei, wie man kocht", "Bau mir eine Webseite über Pizza", "Wie baue ich das ein?"],
)
def test_other_sentences_start_nothing(said: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is None or request.befehl is not befehle.Befehl.SELF_EXTEND


def test_the_task_names_the_wish_and_the_limits() -> None:
    task = befehle.self_extend_task("eine Stoppuhr")
    assert "eine Stoppuhr" in task and "CLAUDE.md" in task
    for word in ("Tests", "Rückfragen", "Berechtigungen", "Abhängigkeiten", "veröffentlichen"):
        assert word in task


async def _say(tmp_path: Path, approve: bool, channel: str = "cli") -> tuple[str, list[str]]:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    forge = McpServerConfig(
        command="python",
        args=[fake, str(tmp_path / "x.txt")],
        tools={"claude_task": RiskClass.EXTERNAL_COMMUNICATION},
        previews={"claude_task": "preview_claude_task"},
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"forge": forge})
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(custom_output_text="MODELL", call_tools=[]), "t"
    )  # fmt: skip
    text, asked = "", list[str]()
    async for event in service.stream("Bring dir bei, zu würfeln", channel=channel, session_id="s"):
        if isinstance(event, TextDelta):
            text += event.text
        if isinstance(event, ConfirmRequested):
            asked.append(event.preview)
            assert service.broker.resolve(event.id, approve)
    return text, asked


@pytest.mark.anyio
async def test_the_task_starts_only_after_a_yes(tmp_path: Path) -> None:
    text, asked = await _say(tmp_path, approve=True)
    assert len(asked) == 1 and "jarvis: " in asked[0] and "zu würfeln" in asked[0]
    assert "läuft im Hintergrund" in text and "jarvis/" in text
    text, asked = await _say(tmp_path, approve=False)
    assert asked and "nichts gestartet" in text


@pytest.mark.anyio
@pytest.mark.parametrize("channel", ["telegram", "discord"])
async def test_a_messenger_cannot_change_the_code(tmp_path: Path, channel: str) -> None:
    text, asked = await _say(tmp_path, approve=True, channel=channel)
    assert asked == [] and text == "Das geht nur am Rechner."
