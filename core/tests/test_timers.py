"""M4.13: Timer und Wecker über die vorhandenen Erinnerungen (Server `notes`)."""

import sqlite3
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.evals.runner import eval_servers
from mcp_servers.memory.vault import _open_notes  # pyright: ignore[reportPrivateUsage]
from mcp_servers.notes import server
from mcp_servers.notes.store import NoteStore

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 29, 22, 0, tzinfo=TZ)


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> NoteStore:
    notes = NoteStore(tmp_path / "notizen.sqlite3")
    monkeypatch.setattr(server, "store", lambda: notes)
    return notes


def test_timer_rings_once_and_is_then_done(store: NoteStore) -> None:
    result = server.timer_data(minuten=5, text="Nudeln", now=NOW)
    assert result["ok"] is True
    assert result["gestellt"]["klingelt_um"] == "29.11.2026 22:05:00"
    assert result["gestellt"]["restzeit"] == "5 Min."
    assert server.take_due_data(NOW + timedelta(minutes=4))["erinnerungen"] == []
    due = server.take_due_data(NOW + timedelta(minutes=5, seconds=3))["erinnerungen"]
    assert [r["text"] for r in due] == ["Nudeln"]
    ids = [r["id"] for r in due]
    server.take_due_data(NOW + timedelta(minutes=5, seconds=4), bestaetigt=ids)
    assert server.take_due_data(NOW + timedelta(minutes=6))["erinnerungen"] == []
    assert server.list_timers_data(NOW)["anzahl"] == 0  # abgelaufen = erledigt


def test_timer_without_text_names_its_length(store: NoteStore) -> None:
    result = server.timer_data(stunden=1, sekunden=30, now=NOW)
    assert result["gestellt"]["text"] == "Timer (1 Std. 30 Sek.)"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        ({"sekunden": 2}, "mindestens 5 Sekunden"),
        ({"minuten": -1}, "negativ"),
        ({"stunden": 24 * 8}, "höchstens 7 Tage"),
    ],
)
def test_bad_timers_are_rejected(store: NoteStore, kwargs: dict[str, int], message: str) -> None:
    result = server.timer_data(
        kwargs.get("stunden", 0), kwargs.get("minuten", 0), kwargs.get("sekunden", 0), now=NOW
    )
    assert result["ok"] is False and message in result["fehler"]
    assert store.count() == 0


def test_timers_are_not_tasks(store: NoteStore, tmp_path: Path) -> None:
    """Timer tauchen nicht unter Notizen/Aufgaben auf (HUD-Kachel, list_notes, Vault)."""
    server.add_data("Milch kaufen", None)
    server.timer_data(minuten=10, now=NOW)
    assert [e["text"] for e in server.list_data()["eintraege"]] == ["Milch kaufen"]
    assert list((_open_notes(tmp_path / "notizen.sqlite3") or {}).values()) == ["Milch kaufen"]


def test_alarm_without_date_is_the_next_time(store: NoteStore) -> None:
    tomorrow = server.alarm_data("07:00", now=NOW)
    assert tomorrow["gestellt"]["klingelt_um"] == "30.11.2026 07:00:00"
    assert tomorrow["gestellt"]["text"] == "Wecker 07:00"
    tonight = server.alarm_data("23.15", text="Tagesschau", now=NOW)
    assert tonight["gestellt"]["klingelt_um"] == "29.11.2026 23:15:00"


def test_alarm_checks_its_input(store: NoteStore) -> None:
    assert "Uhrzeit" in server.alarm_data("sieben", now=NOW)["fehler"]
    assert "Vergangenheit" in server.alarm_data("07:00", "2026-11-28", now=NOW)["fehler"]
    assert "7 Tage" in server.alarm_data("07:00", "2026-12-24", now=NOW)["fehler"]


def test_list_and_cancel_timers(store: NoteStore) -> None:
    first = server.timer_data(minuten=10, now=NOW)["gestellt"]["id"]
    server.alarm_data("06:30", now=NOW)
    listed = server.list_timers_data(NOW)
    assert listed["anzahl"] == 2 and listed["timer"][0]["restzeit"] == "10 Min."
    assert server.cancel_timer_data(first)["ok"] is True
    assert server.cancel_timer_data(first)["grund"] == "already_done"
    note = server.add_data("Keine Uhr", None)["id"]
    assert server.cancel_timer_data(note)["grund"] == "not_found"  # Notizen bleiben unberührt
    assert server.list_timers_data(NOW)["anzahl"] == 1


def test_old_notes_file_gets_the_new_column(tmp_path: Path) -> None:
    path = tmp_path / "alt.sqlite3"
    with closing(sqlite3.connect(path)) as conn:
        conn.execute(
            "CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, "
            "due TEXT, created TEXT NOT NULL, done_at TEXT)"
        )
        conn.execute("INSERT INTO notes (text, created) VALUES ('alt', '2026-01-01T00:00:00')")
        conn.commit()
    assert [n.text for n in NoteStore(path).entries()] == ["alt"]


@pytest.mark.anyio
async def test_set_timer_runs_without_asking(tmp_path: Path) -> None:
    notes_file = tmp_path / "notizen.sqlite3"
    servers = {"notes": eval_servers(tmp_path / "w.jsonl", notes_file)["notes"]}
    settings = Settings(data_dir=tmp_path / "data", mcp_servers=servers)
    model = TestModel(call_tools=["set_timer"])
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    events = [e async for e in service.stream("Timer 5 Minuten", channel="cli")]
    assert not any(isinstance(e, ConfirmRequested) for e in events)
    with closing(sqlite3.connect(settings.audit_db_path)) as conn:
        rows = conn.execute("SELECT tool, risk, decision FROM audit WHERE tool IS NOT NULL")
        assert rows.fetchall() == [("set_timer", "WRITE_LOCAL", "ALLOW")]
