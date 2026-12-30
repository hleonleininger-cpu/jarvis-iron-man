"""M14.2 und M14.3: Rollen im Team und das Board. Das Board läuft gegen den echten Notiz-Server."""

import sys
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from pydantic_ai.messages import ModelMessage
from pydantic_ai.models.function import AgentInfo, FunctionModel

from jarvis_core.agent import ChatService, TextDelta, befehle, build_service, rollen
from jarvis_core.agent.tiles import tasks_tile
from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig, RoleConfig, Settings
from jarvis_core.policy import RiskClass

SEEN: list[tuple[str, frozenset[str]]] = []


async def _model(messages: list[ModelMessage], info: AgentInfo) -> AsyncIterator[str]:
    SEEN.append((str(info.instructions), frozenset(t.name for t in info.function_tools)))
    yield "MODELL"


def team_service(tmp_path: Path, **extra: Any) -> ChatService:
    SEEN.clear()
    notes = McpServerConfig(
        command=sys.executable,
        args=["-m", "mcp_servers.notes", "--datei", str(tmp_path / "n.sqlite3")],
        tools={
            "add_note": RiskClass.WRITE_LOCAL,
            "list_notes": RiskClass.READ,
            "complete_note": RiskClass.WRITE_LOCAL,
            "set_timer": RiskClass.WRITE_LOCAL,
        },
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"notes": notes}, **extra)
    return build_service(
        settings, AuditLog(settings.audit_db_path), FunctionModel(stream_function=_model), "t"
    )


async def say(service: ChatService, said: str) -> str:
    text = ""
    async for event in service.stream(said, channel="cli", session_id="s", local=True):
        if isinstance(event, TextDelta):
            text += event.text
    return text


@pytest.mark.parametrize(
    ("said", "role", "rest"),
    [
        ("Astra, was ist gerade im Trend?", "Astra", "was ist gerade im Trend?"),
        ("Hey Jarvis, Astra, such mir drei Clips", "Astra", "such mir drei Clips"),
        ("Frag mal Neon, wie viele Kunden wir haben", "Neon", "wie viele Kunden wir haben"),
        ("Queen, was muss ich lernen?", "Qwen", "was muss ich lernen?"),
        ("Athena, plane meinen Tag", "Athena", "plane meinen Tag"),
        ("Athene, was steht heute an?", "Athena", "was steht heute an?"),
        ("Neon welche Läden fehlen noch", "Neon", "welche Läden fehlen noch"),
        ("Neon Lichter kaufen", "", "Neon Lichter kaufen"),
        ("Jarvis, wie spät ist es?", "", "Jarvis, wie spät ist es?"),
        ("Was hat Astra offen?", "", "Was hat Astra offen?"),
    ],
)
def test_who_is_addressed(said: str, role: str, rest: str) -> None:
    assert rollen.addressed(said) == (role, rest)


@pytest.mark.anyio
async def test_a_role_answers_with_its_own_job_and_fewer_tools(tmp_path: Path) -> None:
    service = team_service(tmp_path)
    answer = await say(service, "Astra, welche Farbe passt zu einem Titelbild?")
    assert answer == "Astra: MODELL"  # daran erkennt man, wer antwortet
    await say(service, "Welche Farbe passt zu einem Titelbild?")
    (as_astra, few), (as_jarvis, all_tools) = SEEN
    assert "Astra" in as_astra and "GTA-6" in as_astra and "Astra" not in as_jarvis
    assert "set_timer" in all_tools and "set_timer" not in few
    assert few == {"add_note", "list_notes", "complete_note"}


def test_athena_plans_and_keeps_the_goals() -> None:
    role = rollen.profile("Athena", {})
    assert role.farbe == "gold" and "Ziele" in role.auftrag
    tools = set(role.werkzeuge or [])
    assert {"list_events", "create_event", "set_alarm", "add_habit", "list_habits"} <= tools
    assert "delete_event" not in tools
    assert Settings(team={"athena": RoleConfig(farbe="blau")}).team["athena"].farbe == "blau"


def test_own_settings_only_replace_what_they_name() -> None:
    own = {"astra": RoleConfig(farbe="gold")}
    role = rollen.profile("Astra", own)
    assert role.farbe == "gold" and "GTA-6" in role.auftrag
    with pytest.raises(ValidationError, match="Unbekannter Agent"):
        Settings(team={"bob": RoleConfig()})


@pytest.mark.parametrize(
    ("said", "befehl", "to", "text"),
    [
        ("Was hat Astra offen?", "BOARD", "Astra", ""),
        ("Welche Aufgaben hat Neon noch?", "BOARD", "Neon", ""),
        ("Zeig mir das Board", "BOARD", "", ""),
        ("Was steht auf dem Board?", "BOARD", "", ""),
        ("Gib Astra die Aufgabe, den Clip zu schneiden", "BOARD_ADD", "Astra",
         "den Clip zu schneiden"),
        ("Aufgabe für Quen: Vokabeln lernen.", "BOARD_ADD", "Qwen", "Vokabeln lernen"),
        ("Astra soll den Clip schneiden", "BOARD_ADD", "Astra", "den Clip schneiden"),
        ("Astra ist fertig mit dem Clip", "BOARD_DONE", "Astra", "Clip"),
    ],
)  # fmt: skip
def test_board_sentences(said: str, befehl: str, to: str, text: str) -> None:
    found = befehle.parse_befehl(said)
    assert found is not None
    assert (found.befehl, found.to, found.text) == (befehle.Befehl[befehl], to, text)


def test_astra_with_something_is_not_finished() -> None:
    assert befehle.parse_befehl("Astra ist mit dem Auto da") is None
    done = befehle.parse_befehl("Astra ist mit dem Clip fertig")
    assert done is not None and (done.befehl, done.text) == (befehle.Befehl.BOARD_DONE, "Clip")


@pytest.mark.anyio
async def test_the_board_from_task_to_done(tmp_path: Path) -> None:
    service = team_service(tmp_path)
    assert await say(service, "Astra soll den Clip schneiden") == (
        "Auf dem Board für Astra: den Clip schneiden."
    )
    await say(service, "Aufgabe für Neon: Laden anrufen")
    assert await say(service, "Was hat Astra offen?") == "Astra hat offen: den Clip schneiden."
    assert await say(service, "Astra, was hast du offen?") == (
        "Astra hat offen: den Clip schneiden."
    )
    board = await say(service, "Zeig mir das Board")
    assert board == "Astra hat offen: den Clip schneiden. Neon hat offen: Laden anrufen."
    assert await say(service, "Astra ist fertig mit dem Laden") == (
        "Astra hat keine offene Aufgabe, die so heißt."
    )
    assert await say(service, "Astra ist fertig mit dem Clip") == (
        "Erledigt für Astra: den Clip schneiden."
    )
    assert await say(service, "Was hat Astra offen?") == "Astra hat nichts offen."
    assert await say(service, "Was hat Neon offen?") == "Neon hat offen: Laden anrufen."
    assert SEEN == []  # alles ohne Modell


def test_the_tile_names_the_agent_and_keeps_private_notes_out() -> None:
    entries = [
        {"id": 1, "text": "Clip schneiden", "kategorie": "Astra"},
        {"id": 2, "text": "WLAN-Passwort für Gäste"},
        {"id": 3, "text": "Müll", "faellig": "2026-12-24", "kategorie": "Haus"},
    ]
    tile = tasks_tile({"ok": True, "eintraege": entries})
    assert tile["anzahl"] == 2
    assert [(e["text"], e["agent"]) for e in tile["eintraege"]] == [
        ("Clip schneiden", "Astra"), ("Müll", None),
    ]  # fmt: skip


@pytest.mark.anyio
async def test_a_message_draft_reaches_its_tool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = team_service(tmp_path)
    calls: list[tuple[str, dict[str, Any]]] = []

    async def call(tool: str, args: dict[str, Any]) -> dict[str, Any]:
        calls.append((tool, args))
        return {"ok": True, "erledigt": "WhatsApp ist mit deinem Text offen."}

    monkeypatch.setattr(service.hub, "call_internal_args", call)
    said = await say(service, "Schreib Mama auf WhatsApp, dass ich später komme")
    assert said == "WhatsApp ist mit deinem Text offen."
    assert calls == [
        ("prepare_message", {"app": "whatsapp", "text": "Ich komme später", "an": "Mama"})
    ]
