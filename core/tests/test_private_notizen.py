"""M17.14: Apple-Notizen sind privat wie Mail und gehen nie an ein Cloud-Modell."""

import pytest

from jarvis_core.agent.cloud import stays_local
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.mcp_hub import hub
from jarvis_core.policy import RiskClass


@pytest.mark.parametrize("tool", ["search_apple_notes", "read_apple_note"])
def test_apple_note_tools_count_as_private(tool: str) -> None:
    cfg = McpServerConfig(command="python", tools={tool: RiskClass.READ})
    assert hub._mail_tool(cfg, tool)  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    "said",
    ["Such in meinen Apple-Notizen nach Urlaub", "Was steht in meiner Notizen-App?"],
)
def test_questions_about_apple_notes_stay_on_this_machine(said: str) -> None:
    assert stays_local(said)


def test_an_ordinary_note_command_is_not_affected() -> None:
    assert not stays_local("Erkläre mir, wie ein Regenbogen entsteht")
