"""M17.14: GitHub-Meldungen, nur lesen, Titel bleiben lokal."""

import json
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import TextDelta, befehle, build_service
from jarvis_core.agent.cloud import stays_local
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, Settings
from jarvis_core.mcp_hub import hub
from jarvis_core.policy import RiskClass
from mcp_servers.github import server

ROW = {
    "reason": "review_requested",
    "subject": {"title": "Fix the parser", "type": "PullRequest"},
    "repository": {"full_name": "master/jarvis"},
}


def test_the_call_only_reads(monkeypatch: pytest.MonkeyPatch) -> None:
    ran: list[list[str]] = []

    def run(args: list[str]) -> str:
        ran.append(args)
        return json.dumps([ROW])

    monkeypatch.setattr(server, "run_gh", run)
    result = server.notifications_data()
    assert ran == [["api", "--method", "GET", "notifications?per_page=20"]]
    assert result["privat"] is True
    assert result["meldungen"] == [
        {"repo": "master/jarvis", "titel": "Fix the parser", "art": "PullRequest",
         "grund": "review_requested"}
    ]  # fmt: skip


@pytest.mark.parametrize("output", ["kein json", "{}"])
def test_unreadable_answers_are_an_error(monkeypatch: pytest.MonkeyPatch, output: str) -> None:

    def run(args: list[str]) -> str:
        del args
        return output

    monkeypatch.setattr(server, "run_gh", run)
    result = server.notifications_data()
    assert result["ok"] is False and "kein json" not in result["fehler"]


def test_the_titles_count_as_private() -> None:
    cfg = McpServerConfig(command="python", tools={"list_github_notifications": RiskClass.READ})
    assert hub._mail_tool(cfg, "list_github_notifications")  # pyright: ignore[reportPrivateUsage]
    assert stays_local("Was gibt es auf GitHub?")


@pytest.mark.parametrize(
    "said", ["Was gibt es auf GitHub?", "GitHub Meldungen", "Jarvis, was gibt's Neues auf GitHub"]
)
def test_asking_for_github_is_a_fixed_command(said: str) -> None:
    request = befehle.parse_befehl(said)
    assert request is not None and request.befehl is befehle.Befehl.GITHUB


async def _say(tmp_path: Path, channel: str) -> tuple[str, str]:
    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    cfg = McpServerConfig(
        command="python",
        args=[fake, str(tmp_path / "x.txt")],
        tools={"list_github_notifications": RiskClass.READ},
        fremdinhalt=True,
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"github": cfg})
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "t")
    text = ""
    async for event in service.stream("GitHub Meldungen", channel=channel, session_id="s"):
        if isinstance(event, TextDelta):
            text += event.text
    return text, str(service.sessions.history("s"))


@pytest.mark.anyio
async def test_the_titles_are_read_out_but_never_reach_the_model(tmp_path: Path) -> None:
    text, history = await _say(tmp_path, "cli")
    assert text == "1 Meldung auf GitHub: master/jarvis: Fix the parser."
    assert "parser" not in history
    text, _ = await _say(tmp_path, "telegram")
    assert "parser" not in text


def test_a_full_page_is_only_a_lower_bound() -> None:
    row = {"repo": "a/b", "titel": "T"}
    full = {"ok": True, "meldungen": [row] * befehle.GITHUB_PAGE}
    assert befehle.github_text(full).startswith("Mindestens 20 Meldungen auf GitHub: ")
    assert server.ARGS[-1] == f"notifications?per_page={befehle.GITHUB_PAGE}"
