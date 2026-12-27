"""Erinnerungen (ADR-013): Ablage, Werkzeug, Wächter, Stream /v1/events."""

import asyncio
import json
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ReminderWatcher
from jarvis_core.agent.reminders import parse_reminders
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.evals.runner import eval_servers
from mcp_servers.notes import server
from mcp_servers.notes.store import NoteStore

TZ = ZoneInfo("Europe/Berlin")
NOW = datetime(2026, 11, 12, 17, 0, tzinfo=TZ)


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> NoteStore:
    notes = NoteStore(tmp_path / "notizen.sqlite3")
    monkeypatch.setattr(server, "store", lambda: notes)
    return notes


def _reminded(store: NoteStore, note_id: int) -> datetime | None:
    found = store.get(note_id)
    assert found is not None
    return found.reminded_at


# ------------------------------------------------------------------------------- Ablage/Werkzeug
def test_reminder_is_stored_and_shown(store: NoteStore) -> None:
    result = server.add_data("Müll rausbringen", None, "2026-11-12T18:00", now=NOW)
    assert result["gespeichert"] == "Merken: Müll rausbringen (Erinnerung 12.11.2026 18:00)"
    entry = server.list_data(now=NOW)["eintraege"][0]
    assert entry["erinnern_um"] == "2026-11-12T18:00" and "erinnert" not in entry


@pytest.mark.parametrize(
    ("value", "message"),
    [
        ("2026-11-12T16:59", "Vergangenheit"),
        ("2026-11-12", "mit Uhrzeit"),
        ("heute abend", "Ungültiger Erinnerungszeitpunkt"),
        ("9999-12-31T10:00", "nicht plausibel"),
    ],
)
def test_bad_reminder_times_are_rejected(store: NoteStore, value: str, message: str) -> None:
    result = server.add_data("X", None, value, now=NOW)
    assert result["ok"] is False and message in result["fehler"]
    assert store.count() == 0


def test_due_reminders_are_handed_out_exactly_once(store: NoteStore) -> None:
    store.add("früh", None, remind_at=NOW + timedelta(minutes=5))
    store.add("spät", None, remind_at=NOW + timedelta(hours=2))
    done = store.add("erledigt", None, remind_at=NOW + timedelta(minutes=1))
    store.complete(done.id)
    later = NOW + timedelta(minutes=10)
    taken = server.take_due_data(later)["erinnerungen"]
    assert [r["text"] for r in taken] == ["früh"]
    assert server.take_due_data(later)["erinnerungen"] == []  # nicht doppelt
    server.take_due_data(later, bestaetigt=[r["id"] for r in taken])
    assert server.take_due_data(later)["erinnerungen"] == []
    shown = server.list_data(now=later)["eintraege"]
    assert next(e for e in shown if e["text"] == "früh")["erinnert"] is True


def test_a_reminder_lost_before_the_announcement_comes_again(store: NoteStore) -> None:
    """J-020: Endet der Core nach dem Abholen und vor der Ansage, darf sie nicht verloren sein."""
    note = store.add("Müll", None, remind_at=NOW + timedelta(minutes=5))
    later = NOW + timedelta(minutes=10)
    assert [r["text"] for r in server.take_due_data(later)["erinnerungen"]] == ["Müll"]
    unsure = later + timedelta(seconds=30)
    assert server.take_due_data(unsure)["erinnerungen"] == []  # noch unterwegs: nicht doppelt
    assert _reminded(store, note.id) is None  # abgeholt heißt noch nicht angesagt
    gone = later + timedelta(minutes=5)  # der Core hat sich nie gemeldet
    assert [r["text"] for r in server.take_due_data(gone)["erinnerungen"]] == ["Müll"]


def test_a_confirmed_reminder_never_comes_again(store: NoteStore) -> None:
    note = store.add("Müll", None, remind_at=NOW + timedelta(minutes=5))
    later = NOW + timedelta(minutes=10)
    ids = [r["id"] for r in server.take_due_data(later)["erinnerungen"]]
    assert server.take_due_data(later, bestaetigt=ids) == {"ok": True, "erinnerungen": []}
    assert _reminded(store, note.id) is not None
    assert server.take_due_data(later + timedelta(hours=1))["erinnerungen"] == []
    assert next(e for e in server.list_data(now=later)["eintraege"])["erinnert"] is True


def test_a_timer_is_done_only_when_its_ring_is_confirmed(store: NoteStore) -> None:
    server.timer_data(minuten=5, text="Nudeln", now=NOW)
    rings = NOW + timedelta(minutes=5, seconds=3)
    ids = [r["id"] for r in server.take_due_data(rings)["erinnerungen"]]
    assert server.take_due_data(rings, bestaetigt=ids)["erinnerungen"] == []
    assert server.list_timers_data(rings)["anzahl"] == 0
    assert server.take_due_data(rings + timedelta(hours=1))["erinnerungen"] == []


def test_confirming_an_unknown_or_foreign_id_changes_nothing(store: NoteStore) -> None:
    waiting = store.add("später", None, remind_at=NOW + timedelta(hours=2))
    assert server.take_due_data(NOW, bestaetigt=[waiting.id, 999])["erinnerungen"] == []
    assert _reminded(store, waiting.id) is None
    assert [r["text"] for r in server.take_due_data(NOW + timedelta(hours=3))["erinnerungen"]] == [
        "später"
    ]


def test_old_note_files_get_the_new_columns(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    path = tmp_path / "alt.sqlite3"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(
            "CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, "
            "due TEXT, created TEXT NOT NULL, done_at TEXT)"
        )
        conn.execute("INSERT INTO notes (text, created) VALUES ('alt', '2026-11-01T10:00:00')")
    store = NoteStore(path)
    assert [n.text for n in store.entries()] == ["alt"]
    store.add("neu", None, remind_at=datetime.now(UTC) + timedelta(hours=1))
    assert store.count() == 2


def test_parse_reminders_skips_garbage() -> None:
    data = {"erinnerungen": [{"id": 1, "text": "ok", "zeitpunkt": "2026-11-12T18:00"},
                             {"id": "x"}, "kaputt"]}  # fmt: skip
    assert [r.text for r in parse_reminders(data)] == ["ok"]
    assert parse_reminders(None) == [] and parse_reminders({"erinnerungen": "nein"}) == []


# ------------------------------------------------------------------------------- Wächter
def _settings(tmp_path: Path) -> tuple[Settings, Path]:
    notes_file = tmp_path / "notizen.sqlite3"
    servers = {"notes": eval_servers(tmp_path / "w.jsonl", notes_file)["notes"]}
    return Settings(data_dir=tmp_path / "data", mcp_servers=servers), notes_file


@pytest.mark.anyio
async def test_watcher_delivers_due_reminders_to_listeners(tmp_path: Path) -> None:
    settings, notes_file = _settings(tmp_path)
    NoteStore(notes_file).add("Müll", None, remind_at=datetime.now(UTC) - timedelta(seconds=1))
    audit = AuditLog(settings.audit_db_path)
    watcher = ReminderWatcher(settings.mcp_servers, audit, poll_seconds=0.2)
    task = asyncio.create_task(watcher.run())
    try:
        with watcher.listen() as queue:
            reminder = await asyncio.wait_for(queue.get(), 15)
        assert reminder.text == "Müll"
    finally:
        task.cancel()
    import sqlite3
    from contextlib import closing

    with closing(sqlite3.connect(settings.audit_db_path)) as conn:
        rows = conn.execute("SELECT channel, tool, risk, status FROM audit").fetchall()
    assert rows == [("system", "take_due_reminders", "WRITE_LOCAL", "ok")]  # nur bei Zustellung
    assert "Müll".encode() not in settings.audit_db_path.read_bytes()


@pytest.mark.anyio
async def test_watcher_confirms_a_reminder_after_handing_it_out(tmp_path: Path) -> None:
    settings, notes_file = _settings(tmp_path)
    store = NoteStore(notes_file)
    note = store.add("Müll", None, remind_at=datetime.now(UTC) - timedelta(seconds=1))
    watcher = ReminderWatcher(
        settings.mcp_servers, AuditLog(settings.audit_db_path), poll_seconds=0.2
    )
    task = asyncio.create_task(watcher.run())
    try:
        with watcher.listen() as queue:
            reminder = await asyncio.wait_for(queue.get(), 15)
            assert reminder.text == "Müll"
            watcher.taken(reminder)
            for _ in range(100):
                if _reminded(store, note.id) is not None:
                    break
                await asyncio.sleep(0.1)
    finally:
        task.cancel()
    assert _reminded(store, note.id) is not None


@pytest.mark.anyio
async def test_watcher_takes_nothing_while_nobody_listens(tmp_path: Path) -> None:
    settings, notes_file = _settings(tmp_path)
    store = NoteStore(notes_file)
    store.add("wartet", None, remind_at=datetime.now(UTC) - timedelta(seconds=1))
    watcher = ReminderWatcher(
        settings.mcp_servers, AuditLog(settings.audit_db_path), poll_seconds=0.1
    )
    task = asyncio.create_task(watcher.run())
    await asyncio.sleep(2.5)
    task.cancel()
    assert store.entries()[0].reminded_at is None  # nicht verloren, kommt beim nächsten Zuhörer


def test_watcher_is_off_without_reminder_servers(tmp_path: Path) -> None:
    assert not ReminderWatcher({}, AuditLog(tmp_path / "a.sqlite3")).enabled


# ------------------------------------------------------------------------------- Stream
def test_events_stream_delivers_a_reminder(tmp_path: Path) -> None:
    settings, notes_file = _settings(tmp_path)
    NoteStore(notes_file).add("Zahnarzt anrufen", None,
                              remind_at=datetime.now(UTC) - timedelta(seconds=1))  # fmt: skip
    app = create_app(
        settings, TestModel(), "test", keepalive_seconds=0.5, reminder_poll_seconds=0.2
    )
    with (
        TestClient(app, base_url="http://127.0.0.1") as client,
        client.stream("GET", "/v1/events") as response,
    ):
        events: list[tuple[str, dict[str, object]]] = []
        name = ""
        for line in response.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                events.append((name, json.loads(line[6:])))
                if name == "reminder":
                    break
    assert events[0] == ("ready", {"erinnerungen": True})
    assert events[-1][0] == "reminder" and events[-1][1]["text"] == "Zahnarzt anrufen"


def test_events_stream_is_guarded_by_the_token(tmp_path: Path) -> None:
    settings, _ = _settings(tmp_path)
    guarded = settings.model_copy(update={"require_api_token": True})
    app = create_app(guarded, TestModel(), "test", api_token="geheim")
    client = TestClient(app, base_url="http://127.0.0.1")
    assert client.get("/v1/events").status_code == 401


# ------------------------------------------------------------------------------- CLI-Dialog
def test_cli_dialog_prints_due_reminders(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    import time

    from jarvis_core.agent import ChatService, build_service
    from jarvis_core.cli import main as cli_main

    settings, notes_file = _settings(tmp_path)
    NoteStore(notes_file).add("Tee aufgießen", None,
                              remind_at=datetime.now(UTC) - timedelta(seconds=1))  # fmt: skip
    lines = iter(["/ende"])
    printed: list[str] = []

    def slow_input(prompt: str = "") -> str:
        # Warten, bis der Wächter die Erinnerung gebracht hat (unter Last dauert der Start länger).
        deadline = time.monotonic() + 60
        while "Tee aufgießen" not in "".join(printed) and time.monotonic() < deadline:
            time.sleep(0.2)
            printed.append(capfd.readouterr().out)
        return next(lines)

    def fake_build(s: Settings, audit: AuditLog) -> ChatService:
        return build_service(s, audit, TestModel(), "test")

    monkeypatch.setattr(cli_main, "REMINDER_POLL_SECONDS", 0.2)
    monkeypatch.setattr(cli_main, "load_settings", lambda: settings)
    monkeypatch.setattr(cli_main, "build_service", fake_build)
    monkeypatch.setattr("builtins.input", slow_input)
    cli_main.chat(None)
    out = "".join(printed) + capfd.readouterr().out
    assert "⏰ Erinnerung" in out and "Tee aufgießen" in out


# --------------------------------------------------------------- Bestätigung erst nach Übergabe
class _FakeHub:
    """Liefert je Abruf, was der Server gerade wartend hat, und leert die Liste dabei."""

    def __init__(self, *answers: dict[str, object]) -> None:
        self.answers = list(answers)
        self.calls: list[dict[str, object] | None] = []

    async def call_internal(
        self, server: str, tool: str, risk: object, worth_recording: object = None,
        args: dict[str, object] | None = None,
    ) -> dict[str, object]:  # fmt: skip
        self.calls.append(args)
        return self.answers.pop(0) if self.answers else {"ok": True, "erinnerungen": []}


def _item(note_id: int, text: str) -> dict[str, object]:
    return {"id": note_id, "text": text, "zeitpunkt": "2026-11-12T18:00"}


def _watcher(tmp_path: Path) -> ReminderWatcher:
    settings, _ = _settings(tmp_path)
    return ReminderWatcher(settings.mcp_servers, AuditLog(settings.audit_db_path))


@pytest.mark.anyio
async def test_a_server_without_confirmation_is_never_fetched_twice(tmp_path: Path) -> None:
    """`take_updates` und `take_warnings` leeren beim Abholen: ein zweiter Aufruf als
    "Bestätigung" verschluckt, was inzwischen dazugekommen ist."""
    watcher = _watcher(tmp_path)
    hub = _FakeHub(
        {"ok": True, "erinnerungen": [_item(1, "A")]},
        {"ok": True, "erinnerungen": [_item(2, "B")]},
    )
    with watcher.listen() as queue:
        await watcher._poll_once(hub)  # pyright: ignore[reportPrivateUsage,reportArgumentType]
        watcher.taken(queue.get_nowait())
        await watcher._poll_once(hub)  # pyright: ignore[reportPrivateUsage,reportArgumentType]
        assert queue.get_nowait().text == "B"
    assert hub.calls == [None, None]


@pytest.mark.anyio
async def test_a_queued_reminder_is_not_confirmed_until_a_listener_takes_it(
    tmp_path: Path,
) -> None:
    watcher = _watcher(tmp_path)
    due: dict[str, object] = {"ok": True, "bestaetigen": True, "erinnerungen": [_item(7, "Müll")]}
    hub = _FakeHub(due)
    with watcher.listen() as queue:
        await watcher._poll_once(hub)  # pyright: ignore[reportPrivateUsage,reportArgumentType]
        assert hub.calls == [None]  # liegt nur in der Warteschlange: noch nichts bestätigt
        watcher.taken(queue.get_nowait())
        await watcher._confirm_taken(hub)  # pyright: ignore[reportPrivateUsage,reportArgumentType]
    assert hub.calls == [None, {"bestaetigt": [7]}]


@pytest.mark.anyio
async def test_a_reminder_handed_out_again_is_not_listed_twice_for_the_phone(
    tmp_path: Path,
) -> None:
    watcher = _watcher(tmp_path)
    due: dict[str, object] = {"ok": True, "bestaetigen": True, "erinnerungen": [_item(7, "Müll")]}
    hub = _FakeHub(due, due)
    watcher.touch_remote()
    await watcher._poll_once(hub)  # pyright: ignore[reportPrivateUsage,reportArgumentType]
    await watcher._poll_once(hub)  # pyright: ignore[reportPrivateUsage,reportArgumentType]
    assert [r.text for _, r in watcher.recent(0)[1]] == ["Müll"]


def test_the_note_server_asks_for_a_confirmation(store: NoteStore) -> None:
    store.add("Müll", None, remind_at=NOW + timedelta(minutes=5))
    assert server.take_due_data(NOW + timedelta(minutes=10))["bestaetigen"] is True


def test_events_stream_and_meldungen_confirm_what_they_handed_out(tmp_path: Path) -> None:
    settings, notes_file = _settings(tmp_path)
    store = NoteStore(notes_file)
    note = store.add("Müll", None, remind_at=datetime.now(UTC) - timedelta(seconds=1))
    app = create_app(
        settings, TestModel(), "test", keepalive_seconds=0.5, reminder_poll_seconds=0.2
    )
    with TestClient(app, base_url="http://127.0.0.1") as client:
        deadline = time.monotonic() + 30
        while not client.get("/v1/meldungen").json()["meldungen"]:
            assert time.monotonic() < deadline
            time.sleep(0.2)
        while _reminded(store, note.id) is None:
            assert time.monotonic() < deadline
            time.sleep(0.2)
