"""M6.8: Modi (Match, Gym, School, Focus). Ein Modus ändert nie Rechte."""

import asyncio
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import (
    ChatService,
    ConfirmRequested,
    ReminderWatcher,
    StreamEvent,
    TextDelta,
    build_service,
    modi,
)
from jarvis_core.agent.modi import ModeRequest, parse_mode
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import ModeConfig
from jarvis_core.evals.runner import eval_servers
from jarvis_core.policy import RiskClass
from jarvis_core.status import FIELDS, SNAPSHOT_KINDS


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("Match Mode", "match"),
        ("Jarvis, Gym Mode!", "gym"),
        ("School Mode", "school"),
        ("Schulmodus", "school"),
        ("Focus Mode", "focus"),
        ("/modus gym", "gym"),
        ("Schalte Match Mode", "match"),
        ("Modus aus", modi.NORMAL),
        ("Schalte Match Mode aus", modi.NORMAL),
        ("/modus aus", modi.NORMAL),
        ("Normalmodus", modi.NORMAL),
    ],
)
def test_mode_phrases(text: str, name: str) -> None:
    assert modi.parse_mode(text) == modi.ModeRequest(name)


@pytest.mark.parametrize(
    "text",
    [
        "Wie gehe ich in den Gym Mode?",
        "Match",
        "gym",
        "school",
        "Normal",
        "Was ist ein School Mode",
        "/modus xyz",
        "",
    ],
)
def test_other_sentences_are_no_mode(text: str) -> None:
    assert modi.parse_mode(text) is None


def test_defaults_and_overrides() -> None:
    assert modi.profile("match", {}).erinnerungen == "stumm"
    assert modi.profile("gym", {}).erinnerungen == "alle"
    assert modi.profile(modi.NORMAL, {}) == ModeConfig()
    custom = {"gym": ModeConfig(antwort="Nur Zahlen.", tools=["list_timers"])}
    assert modi.profile("gym", custom).tools == ["list_timers"]
    assert Settings(modi=custom).modi["gym"].antwort == "Nur Zahlen."
    with pytest.raises(ValidationError):
        Settings(modi={"party": ModeConfig()})
    with pytest.raises(ValidationError):
        ModeConfig(erinnerungen="alles aus")  # type: ignore[arg-type]


def test_status_event_carries_only_the_name() -> None:
    assert FIELDS["mode"] == frozenset({"name"}) and "mode" in SNAPSHOT_KINDS


def _service(tmp_path: Path, **updates: Any) -> ChatService:
    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"notes": servers["notes"]},
        ollama_base_url="http://127.0.0.1:9/v1",
        **updates,
    )
    return build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(call_tools=[]), "test"
    )


async def _reply(service: ChatService, text: str) -> tuple[str, list[StreamEvent]]:
    events = [e async for e in service.stream(text, channel="cli")]
    return "".join(e.text for e in events if isinstance(e, TextDelta)), events


@pytest.mark.anyio
async def test_switching_works_without_model_event_and_audit_without_content(
    tmp_path: Path,
) -> None:
    service = _service(tmp_path)
    with service.status.listen() as events:
        text, _ = await _reply(service, "Match Mode")
        assert text == "Match-Modus ist aktiv." and service.mode == "match"
        seen = [events.get_nowait() for _ in range(events.qsize())]
        assert [e.data for e in seen if e.kind == "mode"] == [{"name": "match"}]
        assert service.status.snapshot()["mode"] == {"name": "match"}
        assert (await _reply(service, "Modus aus"))[0] == "Normalmodus."
        assert service.mode == modi.NORMAL
    with closing(sqlite3.connect(tmp_path / "data" / "audit.sqlite3")) as conn:
        rows = conn.execute("SELECT tool, status FROM audit WHERE tool IS NOT NULL").fetchall()
    assert rows == [("mode_switch", "ok"), ("mode_switch", "ok")]  # nie, welcher Modus


@pytest.mark.anyio
async def test_prompt_gets_the_hint_only_in_a_mode(tmp_path: Path) -> None:
    service = _service(tmp_path)
    normal = service._prompt()  # pyright: ignore[reportPrivateUsage]
    service.set_mode("gym")
    assert "Gym-Modus" in service._prompt() and "Gym-Modus" not in normal  # pyright: ignore[reportPrivateUsage]
    service.set_mode(modi.NORMAL)
    assert service._prompt() == normal  # pyright: ignore[reportPrivateUsage]


@pytest.mark.anyio
async def test_mode_only_narrows_the_tools_never_widens(tmp_path: Path) -> None:
    service = _service(tmp_path, modi={"gym": ModeConfig(tools=["list_timers", "gibt_es_nicht"])})
    async with service.hub:
        everything = service.hub.offered_tools
        service.set_mode("gym")
        assert service.hub.offered_tools == {"list_timers"}
        service.hub.select_tools(frozenset({"list_notes"}))  # Auswahl und Modus: Schnittmenge
        assert service.hub.offered_tools == frozenset()
        service.set_mode(modi.NORMAL)
        service.hub.select_tools(None)
        assert service.hub.offered_tools == everything


@pytest.mark.anyio
async def test_questions_and_confirmations_stay_in_every_mode(tmp_path: Path) -> None:
    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    notes = servers["notes"]
    notes.tools["add_note"] = RiskClass.WRITE_REVERSIBLE
    settings = Settings(
        data_dir=tmp_path / "data", mcp_servers={"notes": notes}, ollama_base_url="http://x:9/v1"
    )
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(call_tools=["add_note"]), "t"
    )
    service.set_mode("match")
    asked: list[ConfirmRequested] = []
    async for event in service.stream("Merk dir: Milch", channel="cli"):
        if isinstance(event, ConfirmRequested):
            asked.append(event)
            service.broker.resolve(event.id, False)
    assert len(asked) == 1  # im Match-Modus gilt die Rückfrage wie sonst


@pytest.mark.anyio
async def test_focus_command_sets_the_mode_and_ending_it_resets(tmp_path: Path) -> None:
    service = _service(tmp_path)
    assert (await _reply(service, "Fokus 20"))[0].startswith("Fokus läuft")
    assert service.mode == "focus"
    assert (await _reply(service, "Fokus beenden"))[0] == "Fokus beendet."
    assert service.mode == modi.NORMAL
    await _reply(service, "Focus Mode")  # ohne Timer gestartet
    assert service.mode == "focus"
    assert (await _reply(service, "Fokus beenden"))[0] == "Es läuft kein Fokus."
    assert service.mode == modi.NORMAL  # der Modus endet trotzdem


@pytest.mark.anyio
async def test_leaving_the_focus_mode_stops_its_timer(tmp_path: Path) -> None:
    service = _service(tmp_path)
    await _reply(service, "Starte den Fokusmodus für 40 Minuten")
    assert (await _reply(service, "Beende den Fokusmodus"))[0] == "Fokus beendet."
    assert service.mode == modi.NORMAL
    assert (await _reply(service, "Fokus beenden"))[0] == "Es läuft kein Fokus."
    await _reply(service, "Focus Mode")  # ohne Timer gestartet
    assert (await _reply(service, "Beende den Fokusmodus"))[0] == modi.announce(modi.NORMAL)


def test_a_timed_mode_ends_by_itself(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import time

    service = _service(tmp_path)
    clock = {"now": 1000.0}
    monkeypatch.setattr(time, "time", lambda: clock["now"])
    service.set_mode("focus", minutes=25)
    assert service.mode == "focus"
    clock["now"] += 25 * 60 + 1
    assert service.reminders_quiet() is False  # der Wächter bemerkt das Ende
    assert service.mode == modi.NORMAL


# --------------------------------------------------------- Erinnerungen zurückhalten, nachreichen
def _notes_server(tmp_path: Path) -> tuple[Path, Any]:
    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    return tmp_path / "n.sqlite3", servers["notes"]


@pytest.mark.anyio
async def test_quiet_mode_delivers_only_timers_and_the_rest_comes_afterwards(
    tmp_path: Path,
) -> None:
    from datetime import UTC, datetime, timedelta

    from mcp_servers.notes.store import TIMER, NoteStore

    notes_file, notes = _notes_server(tmp_path)
    store = NoteStore(notes_file)
    past = datetime.now(UTC) - timedelta(minutes=5)
    store.add("Milch", None, remind_at=past)
    store.add("Nudeln", None, remind_at=past, kind=TIMER)
    quiet = {"on": True}
    watcher = ReminderWatcher(
        {"notes": notes},
        AuditLog(tmp_path / "a.sqlite3"),
        poll_seconds=0.05,
        quiet=lambda: quiet["on"],
    )
    with watcher.listen() as queue:
        task = asyncio.create_task(watcher.run())
        try:
            first = await asyncio.wait_for(queue.get(), 10)
            assert first.text == "Nudeln"  # der Timer klingelt sofort
            await asyncio.sleep(0.5)
            assert queue.empty()  # die Erinnerung wartet
            assert [n.text for n in store.entries() if n.reminded_at is None] == ["Milch"]
            quiet["on"] = False  # Modus vorbei: sie kommt, ohne dass etwas nachgeholt werden muss
            second = await asyncio.wait_for(queue.get(), 10)
            assert second.text == "Milch"
        finally:
            task.cancel()


def test_nur_timer_leaves_reminders_undelivered_in_the_file(tmp_path: Path) -> None:
    from datetime import UTC, datetime, timedelta

    from mcp_servers.notes.store import TIMER, NoteStore

    store = NoteStore(tmp_path / "n.sqlite3")
    past = datetime.now(UTC) - timedelta(minutes=5)
    store.add("Milch", None, remind_at=past)
    store.add("Nudeln", None, remind_at=past, kind=TIMER)
    assert [n.text for n in store.take_due_reminders(only_timers=True)] == ["Nudeln"]
    assert store.take_due_reminders(only_timers=True) == []
    assert [n.text for n in store.take_due_reminders()] == ["Milch"]  # nach dem Modus
    assert store.take_due_reminders() == []


@pytest.mark.anyio
async def test_system_warnings_ignore_the_quiet_flag() -> None:
    from mcp_servers.system import server as system_server

    assert system_server.take_warnings(nur_timer=True)["ok"] is True


@pytest.mark.parametrize(
    ("text", "name"),
    [
        ("/modus erklären", "erklaeren"),
        ("/modus fokus", "focus"),
        ("/modus schule", "school"),
        ("Fokusmodus an", "focus"),
        ("Geh in den Fokusmodus", "focus"),
        ("Mach den Gym Modus an", "gym"),
        ("Aktiviere den Fokusmodus", "focus"),
        ("Schalte den Fokusmodus ein", "focus"),
        ("Schalte den Fokusmodus aus", "normal"),
        ("Fokusmodus beenden", "normal"),
        ("Beende den Fokusmodus", "normal"),
        ("Normaler Modus", "normal"),
    ],
)
def test_everyday_wording_switches_the_mode(text: str, name: str) -> None:
    assert parse_mode(text) == ModeRequest(name)


@pytest.mark.parametrize(
    "text",
    ["Was macht der Fokusmodus", "Ist der Fokusmodus an", "Schalte das Licht aus", "/modus foo"],
)
def test_questions_and_other_switches_are_no_mode(text: str) -> None:
    assert parse_mode(text) is None
