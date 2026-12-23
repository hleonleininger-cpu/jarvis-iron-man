"""M14.6 und M14.7: Übergaben zwischen Agenten nur über das Board, Namen im Audit ohne Inhalt."""

import sqlite3
from pathlib import Path
from typing import Any

import pytest

from jarvis_core.agent import befehle
from jarvis_core.evals import default_evals_dir, load_tasks
from jarvis_core.mcp_hub.hub import RequestGuard, current_guard
from tests.test_team_rollen import SEEN, say, team_service


def _audit(tmp_path: Path) -> tuple[list[str], str]:
    with sqlite3.connect(next(tmp_path.rglob("*audit*"))) as con:
        rows = con.execute("SELECT * FROM audit ORDER BY id").fetchall()
        tools = [row[0] for row in con.execute("SELECT tool FROM audit ORDER BY id") if row[0]]
    return tools, str(rows)


@pytest.mark.anyio
async def test_a_handover_lands_on_the_board_with_its_sender(tmp_path: Path) -> None:
    service = team_service(tmp_path)
    await say(service, "Neon bittet Astra um ein Video für das Restaurant")
    assert await say(service, "Was hat Astra offen?") == (
        "Astra hat offen: ein Video für das Restaurant (von Neon)."
    )
    assert SEEN == []
    tools, everything = _audit(tmp_path)
    assert "uebergabe_neon_astra" in tools
    assert "Restaurant" not in everything and "Video" not in everything


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("sender", "kategorie", "text", "noted"),
    [
        ("Neon", "Astra", "Clip (von Neon)", "uebergabe_neon_astra"),
        ("Neon", "Neon", "Clip", None),  # eigene Aufgabe
        ("Neon", "Haus", "Clip", None),  # kein Agent
        ("", "Astra", "Clip", None),  # Master selbst
    ],
)
async def test_what_a_role_hands_over_itself(
    tmp_path: Path, sender: str, kategorie: str, text: str, noted: str | None
) -> None:
    service = team_service(tmp_path)
    got: list[dict[str, Any]] = []

    async def call(name: str, args: dict[str, Any]) -> Any:
        got.append(args)
        return {"ok": True}

    token = current_guard.set(RequestGuard(absender=sender))
    try:
        args = {"text": "Clip", "kategorie": kategorie}
        await service.hub.gated_call("notes", call, "add_note", args)
    finally:
        current_guard.reset(token)
    assert got == [{"text": text, "kategorie": kategorie}]
    tools, _ = _audit(tmp_path)
    assert [t for t in tools if t.startswith("uebergabe")] == ([noted] if noted else [])


def test_nobody_hands_something_to_himself() -> None:
    found = befehle.parse_befehl("Astra bittet Astra um einen Clip")
    assert found is None or found.befehl is not befehle.Befehl.BOARD_ADD


def test_the_team_has_eval_tasks_that_never_send() -> None:
    tasks = [t for t in load_tasks(default_evals_dir() / "tasks.toml") if t.id.startswith("team-")]
    assert len(tasks) >= 5
    assert not any("send" in tool for task in tasks for tool in task.expect_tools)
