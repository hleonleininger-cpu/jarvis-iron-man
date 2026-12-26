"""Notiz-Server (ADR-012): Ablage, Werkzeuge, Vorschau, Weg über Agent + Bestätigung."""

import sqlite3
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.evals.runner import eval_servers
from mcp_servers.notes import server
from mcp_servers.notes.store import NoteStore

NOW = datetime(2026, 11, 12, 9, 0, tzinfo=UTC)


@pytest.fixture
def store(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> NoteStore:
    notes = NoteStore(tmp_path / "notizen.sqlite3")
    monkeypatch.setattr(server, "store", lambda: notes)
    return notes


def test_add_list_complete(store: NoteStore) -> None:
    first = server.add_data("Milch kaufen", None)
    second = server.add_data("Steuer abgeben", "2026-11-10")
    third = server.add_data("Zahnarzt anrufen", "2026-11-20")
    assert first["ok"] and first["gespeichert"] == "Merken: Milch kaufen"
    assert second["gespeichert"] == "Merken: Steuer abgeben (fällig 10.11.2026)"

    listed = server.list_data(now=NOW)
    assert [e["text"] for e in listed["eintraege"]] == [
        "Steuer abgeben", "Zahnarzt anrufen", "Milch kaufen",
    ]  # fällige zuerst nach Datum, dann die übrigen  # fmt: skip
    assert listed["eintraege"][0]["ueberfaellig"] is True
    assert "ueberfaellig" not in listed["eintraege"][1]

    done = server.complete_data(third["id"])
    assert done == {"ok": True, "erledigt": "Zahnarzt anrufen", "id": third["id"]}
    assert server.list_data(now=NOW)["anzahl"] == 2
    everything = server.list_data(erledigte_einbeziehen=True, now=NOW)
    assert everything["anzahl"] == 3
    assert any("erledigt_am" in e for e in everything["eintraege"])


def test_filter_is_case_insensitive(store: NoteStore) -> None:
    server.add_data("Milch kaufen", None)
    server.add_data("Brot holen", None)
    assert [e["text"] for e in server.list_data("MILCH")["eintraege"]] == ["Milch kaufen"]


@pytest.mark.parametrize(
    ("text", "faellig", "message"),
    [
        ("   ", None, "braucht einen Text"),
        ("x" * 1001, None, "höchstens 1000"),
        ("Milch", "irgendwann", "Ungültiges Datum"),
        ("Milch", "9999-12-31", "nicht plausibel"),
    ],
)
def test_invalid_input_writes_nothing(
    store: NoteStore, text: str, faellig: str | None, message: str
) -> None:
    for result in (server.preview_add_data(text, faellig), server.add_data(text, faellig)):
        assert result["ok"] is False and message in result["fehler"]
    assert store.count() == 0


def test_previews_write_nothing(store: NoteStore) -> None:
    preview = server.preview_add_data("Milch kaufen", "2026-11-13")
    assert preview == {
        "ok": True, "vorschau": "Merken: Milch kaufen (fällig 13.11.2026)", "frage": "Speichern?",
    }  # fmt: skip
    assert store.count() == 0
    note_id = server.add_data("Milch kaufen", None)["id"]
    assert (
        server.preview_complete_data(note_id)["vorschau"] == "Als erledigt markieren: Milch kaufen"
    )
    assert server.list_data()["anzahl"] == 1  # Vorschau hakt nichts ab


def test_complete_unknown_or_twice(store: NoteStore) -> None:
    assert server.complete_data(99)["grund"] == "not_found"
    note_id = server.add_data("Milch", None)["id"]
    server.complete_data(note_id)
    assert server.complete_data(note_id)["grund"] == "already_done"
    assert server.preview_complete_data(note_id)["grund"] == "already_done"


def test_list_says_when_it_truncates(store: NoteStore) -> None:
    for i in range(server.MAX_LISTED + 5):
        store.add(f"Eintrag {i}", None)
    result = server.list_data()
    assert result["anzahl"] == 55 and len(result["eintraege"]) == 50
    assert "50 von 55" in result["hinweis"]


# ------------------------------------------------------------------- über Agent und Policy
@pytest.mark.anyio
async def test_add_note_saves_without_asking_but_is_audited(tmp_path: Path) -> None:
    """Entscheidung vom 12.11.: Notizen ohne Rückfrage (WRITE_LOCAL), Audit trotzdem."""
    notes_file = tmp_path / "notizen.sqlite3"
    servers = {"notes": eval_servers(tmp_path / "w.jsonl", notes_file)["notes"]}
    settings = Settings(data_dir=tmp_path / "data", mcp_servers=servers)
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(call_tools=["add_note"]), "test"
    )
    events = [e async for e in service.stream("Merk dir: Milch kaufen", channel="cli")]
    assert not any(isinstance(e, ConfirmRequested) for e in events)
    assert NoteStore(notes_file).count() == 1
    with closing(sqlite3.connect(settings.audit_db_path)) as conn:
        rows = conn.execute(
            "SELECT tool, risk, decision, status FROM audit WHERE tool IS NOT NULL"
        ).fetchall()
    assert rows == [("add_note", "WRITE_LOCAL", "ALLOW", "ok")]
    assert b"Milch" not in settings.audit_db_path.read_bytes()  # Inhalte nie im Audit


# ------------------------------------------------------------------ Aufgabenverwaltung (M6.5)
TODAY = datetime(2026, 11, 12, 9, 0, tzinfo=UTC)  # Donnerstag


def test_priority_category_and_repeat_are_stored_and_shown(store: NoteStore) -> None:
    result = server.add_data(
        "Training planen", "2026-11-13", None, TODAY, "hoch", "Fitness", "woechentlich"
    )
    assert result["gespeichert"] == (
        "Merken: Training planen (fällig 13.11.2026, Priorität hoch, Kategorie Fitness, "
        "wiederholt woechentlich)"
    )
    entry = server.list_data(now=TODAY)["eintraege"][0]
    assert entry["prioritaet"] == "hoch"
    assert entry["kategorie"] == "Fitness" and entry["wiederholung"] == "woechentlich"
    plain = server.add_data("Milch", None)
    assert "prioritaet" not in server.list_data("Milch", now=TODAY)["eintraege"][0]
    assert plain["ok"]


@pytest.mark.parametrize(
    ("prio", "kategorie", "wdh", "message"),
    [
        ("dringend", None, None, "niedrig"),
        (None, None, "monatlich", "taeglich"),
        (None, "x" * 61, None, "höchstens 60"),
    ],
)
def test_bad_new_fields_are_rejected(
    store: NoteStore, prio: str | None, kategorie: str | None, wdh: str | None, message: str
) -> None:
    result = server.add_data("Text", None, None, None, prio, kategorie, wdh)
    assert result["ok"] is False and message in result["fehler"]
    assert server.preview_add_data("Text", None, None, None, prio, kategorie, wdh)["ok"] is False
    assert store.count() == 0


def test_same_day_orders_by_priority(store: NoteStore) -> None:
    server.add_data("normal", "2026-11-12")
    server.add_data("hoch", "2026-11-12", prioritaet="hoch")
    server.add_data("niedrig", "2026-11-12", prioritaet="niedrig")
    texts = [e["text"] for e in server.list_data(now=TODAY)["eintraege"]]
    assert texts == ["hoch", "normal", "niedrig"]


def test_views_today_week_overdue_and_category(store: NoteStore) -> None:
    server.add_data("gestern", "2026-11-11", kategorie="Schule")
    server.add_data("heute", "2026-11-12")
    server.add_data("in fünf Tagen", "2026-11-17")
    server.add_data("in zehn Tagen", "2026-11-22")
    server.add_data("ohne Datum", None)

    def texts(ansicht: str | None = None, kategorie: str | None = None) -> list[str]:
        listed = server.list_data(None, False, TODAY, ansicht, kategorie)
        return [e["text"] for e in listed["eintraege"]]

    assert texts("ueberfaellig") == ["gestern"]
    assert texts("heute") == ["gestern", "heute"]
    assert texts("woche") == ["gestern", "heute", "in fünf Tagen"]
    assert texts(kategorie="schule") == ["gestern"]
    bad = server.list_data(None, False, TODAY, "monat")
    assert bad["ok"] is False and "heute" in bad["fehler"]


def test_completing_a_repeating_task_creates_the_next_one(store: NoteStore) -> None:
    daily = server.add_data("Zähne", "2026-11-12", wiederholung="taeglich", prioritaet="hoch")
    done = server.complete_data(daily["id"], TODAY)
    assert done["naechste"]["faellig"] == "2026-11-13"
    following = store.get(done["naechste"]["id"])
    assert following is not None and following.priority == 3 and following.repeat == "daily"
    assert store.get(daily["id"]).done  # type: ignore[union-attr]

    weekly = server.add_data("Müll", "2026-11-01", wiederholung="woechentlich")
    late = server.complete_data(weekly["id"], TODAY)  # lange überfällig: nächste liegt nach heute
    assert late["naechste"]["faellig"] == "2026-11-15"

    once = server.add_data("einmalig", "2026-11-12")
    assert "naechste" not in server.complete_data(once["id"], TODAY)


def test_completing_twice_at_once_creates_only_one_next_task(
    store: NoteStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Beide Aufrufe haben die Aufgabe noch offen gesehen; nur einer hakt sie wirklich ab."""
    daily = server.add_data("Zähne", "2026-11-12", wiederholung="taeglich")
    still_open = store.get(daily["id"])
    monkeypatch.setattr(server, "_find", lambda _id: still_open)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    first = server.complete_data(daily["id"], TODAY)
    second = server.complete_data(daily["id"], TODAY)
    assert "naechste" in first
    assert second["ok"] is False and second["grund"] == "already_done"
    assert len(store.entries()) == 1


def test_repeating_reminder_moves_with_the_due_date(store: NoteStore) -> None:
    created = server.add_data(
        "Tabletten", "2026-11-13", "2026-11-13T08:00", TODAY, wiederholung="taeglich"
    )
    done = server.complete_data(created["id"], TODAY)
    following = store.get(done["naechste"]["id"])
    assert following is not None and following.remind_at is not None
    assert following.due is not None and following.due.isoformat() == "2026-11-14"
    assert following.remind_at.astimezone(server.TZ).strftime("%d.%m. %H:%M") == "14.11. 08:00"


def test_update_note_postpones_and_changes_fields(store: NoteStore) -> None:
    note = server.add_data("Bericht", "2026-11-12", kategorie="Schule")
    preview = server.preview_update_data(note["id"], faellig="2026-11-20", prioritaet="hoch")
    assert preview["vorschau"] == "Ändern: Bericht → fällig 20.11.2026, Priorität hoch"
    assert store.get(note["id"]).due.isoformat() == "2026-11-12"  # type: ignore[union-attr]

    changed = server.update_data(note["id"], faellig="2026-11-20", prioritaet="hoch")
    assert changed["faellig"] == "2026-11-20" and changed["prioritaet"] == "hoch"
    assert changed["kategorie"] == "Schule"  # nicht genannt: bleibt
    cleared = server.update_data(note["id"], kategorie="")
    assert "kategorie" not in cleared

    assert server.update_data(note["id"])["ok"] is False
    assert server.update_data(999, faellig="2026-11-20")["grund"] == "not_found"
    assert server.update_data(note["id"], prioritaet="mittel")["ok"] is False
    server.complete_data(note["id"])
    assert server.update_data(note["id"], faellig="2026-12-01")["grund"] == "already_done"


def test_old_notes_file_gets_the_new_columns(tmp_path: Path) -> None:
    old = tmp_path / "alt.sqlite3"
    with closing(sqlite3.connect(old)) as conn, conn:
        conn.execute(
            "CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, "
            "due TEXT, created TEXT NOT NULL, done_at TEXT)"
        )
        conn.execute(
            "INSERT INTO notes (text, created) VALUES ('Altbestand', '2026-01-01T00:00:00')"
        )
    migrated = NoteStore(old)
    entry = migrated.entries()[0]
    assert entry.text == "Altbestand" and entry.priority == 2
    assert entry.category is None and entry.repeat is None
    assert migrated.add("neu", None, priority=3).priority == 3


# ------------------------------------------------------------------ Gewohnheiten (M6.6)
def test_habit_streak_week_and_open_today(store: NoteStore) -> None:
    habit = server.add_habit_data("Lesen")
    assert habit["ok"] and habit["angelegt"] == "Lesen"
    for day in ("2026-11-10", "2026-11-11"):
        assert server.check_habit_data(habit["id"], day, TODAY)["ok"]
    listed = server.list_habits_data(TODAY)  # heute (12.11.) noch offen, Serie bis gestern
    entry = listed["gewohnheiten"][0]
    assert entry["serie"] == 2 and entry["heute_erledigt"] is False
    assert listed["offen_heute"] == ["Lesen"]
    assert entry["woche"] == "Fr· Sa· So· Mo· Di✓ Mi✓ Do·"

    done = server.check_habit_data(habit["id"], None, TODAY)
    assert done["serie"] == 3 and done["heute_erledigt"] is True
    assert server.list_habits_data(TODAY)["offen_heute"] == []


def test_two_requests_at_once_create_a_habit_only_once(
    store: NoteStore, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Zwei Anfragen zugleich: Beide sehen noch keine Gewohnheit, nur die erste legt sie an."""
    assert store.add_habit("Lesen") is not None
    seen = store.habits
    with monkeypatch.context() as stale:
        stale.setattr(store, "habits", lambda include_archived=False: seen(True) * include_archived)
        second = server.add_habit_data("lesen")
    assert second["ok"] is False and second["grund"] == "duplicate"
    assert [h.name for h in store.habits()] == ["Lesen"]


def test_an_ended_habit_can_be_started_again(store: NoteStore) -> None:
    old = server.add_habit_data("Lesen")["id"]
    server.archive_habit_data(old)
    assert server.add_habit_data("Lesen")["ok"] is True


def test_habit_restart_after_a_pause_is_reported(store: NoteStore) -> None:
    habit = server.add_habit_data("Sport")["id"]
    server.check_habit_data(habit, "2026-11-05", TODAY)
    again = server.check_habit_data(habit, None, TODAY)
    assert again["wieder_angefangen"] is True and again["pause_tage"] == 6
    assert again["serie"] == 1
    next_day = server.check_habit_data(habit, "2026-11-06", TODAY)  # direkt nach dem 5.
    assert "wieder_angefangen" not in next_day
    one_gap = server.check_habit_data(habit, "2026-11-08", TODAY)  # nur ein Tag Lücke
    assert "wieder_angefangen" not in one_gap


def test_habit_rules_and_errors(store: NoteStore) -> None:
    first = server.add_habit_data("Wasser")
    assert server.add_habit_data("wasser")["grund"] == "duplicate"
    assert server.add_habit_data("  ")["ok"] is False
    assert server.add_habit_data("x" * 81)["ok"] is False
    assert server.check_habit_data(99, None, TODAY)["grund"] == "not_found"
    assert server.check_habit_data(first["id"], "2026-11-13", TODAY)["ok"] is False  # Zukunft
    assert server.check_habit_data(first["id"], "2026-10-01", TODAY)["ok"] is False  # zu alt
    assert server.check_habit_data(first["id"], "kaputt", TODAY)["ok"] is False
    server.check_habit_data(first["id"], None, TODAY)
    assert server.check_habit_data(first["id"], None, TODAY)["grund"] == "already_done"


def test_ended_habit_disappears_but_keeps_its_days(store: NoteStore) -> None:
    habit = server.add_habit_data("Tagebuch")["id"]
    server.check_habit_data(habit, None, TODAY)
    assert server.archive_habit_data(habit)["beendet"] == "Tagebuch"
    assert server.list_habits_data(TODAY)["anzahl"] == 0
    assert len(store.get_habit(habit).days) == 1  # type: ignore[union-attr]
    assert server.archive_habit_data(99)["grund"] == "not_found"
    assert server.add_habit_data("Tagebuch")["ok"]  # Name wieder frei


def test_habit_limit(store: NoteStore) -> None:
    for number in range(server.MAX_HABITS):
        assert server.add_habit_data(f"Gewohnheit {number}")["ok"]
    assert server.add_habit_data("Eine zu viel")["grund"] == "too_many"


def test_relative_due_dates_are_resolved_in_code(store: NoteStore) -> None:
    """NOW ist Donnerstag, der 12.11.2026: das Modell muss keine Wochentage ausrechnen."""
    cases = {
        "heute": "2026-11-12",
        "morgen": "2026-11-13",
        "Übermorgen": "2026-11-14",
        "Freitag": "2026-11-13",
        "am Montag": "2026-11-16",
        "nächsten Donnerstag": "2026-11-19",  # heute ist Donnerstag: der nächste, nicht heute
        "in 3 Tagen": "2026-11-15",
        "2026-12-01": "2026-12-01",
    }
    for text, expected in cases.items():
        result = server.add_data("Test", text, None, NOW)
        assert result["ok"], text
        assert store.get(result["id"]).due.isoformat() == expected, text  # type: ignore[union-attr]
    bad = server.add_data("Test", "irgendwann", None, NOW)
    assert bad["ok"] is False and "Wochentag" in bad["fehler"]
    assert server.add_data("Test", "in 999 Tagen", None, NOW)["ok"] is False


def test_update_note_finds_the_task_by_text(store: NoteStore) -> None:
    first = server.add_data("Zahnarzt anrufen", "2026-11-20", None, NOW)
    server.add_data("Steuer abgeben", None, None, NOW)
    moved = server.update_data(faellig="Freitag", suche="zahnarzt", now=NOW)
    assert moved["ok"] and moved["id"] == first["id"]
    assert store.get(first["id"]).due.isoformat() == "2026-11-13"  # type: ignore[union-attr]
    preview = server.preview_update_data(faellig="Montag", suche="Zahnarzt", now=NOW)
    assert preview["ok"] and "16.11.2026" in preview["vorschau"]
    assert store.get(first["id"]).due.isoformat() == "2026-11-13"  # type: ignore[union-attr]

    assert server.update_data(faellig="morgen", suche="gibt es nicht")["grund"] == "not_found"
    assert server.update_data(faellig="morgen")["ok"] is False  # weder id noch suche
    server.add_data("Zahnarzt Termin", None, None, NOW)
    ambiguous = server.update_data(faellig="morgen", suche="Zahnarzt")
    assert ambiguous["grund"] == "ambiguous" and "Zahnarzt Termin" in ambiguous["fehler"]


def test_list_view_accepts_umlauts_and_this_week(store: NoteStore) -> None:
    server.add_data("Steuer abgeben", "2026-11-10", None, NOW)
    for name in ("überfällig", "Überfällig", "ueberfaellig"):
        result = server.list_data(now=NOW, ansicht=name)
        assert result["ok"] and [e["text"] for e in result["eintraege"]] == ["Steuer abgeben"], name
    assert server.list_data(now=NOW, ansicht="diese Woche")["ok"]


def test_a_habit_can_be_checked_for_yesterday(store: NoteStore) -> None:
    habit = server.add_habit_data("Lesen")["id"]
    assert server.check_habit_data(habit, "gestern", TODAY)["ok"] is True
    assert server.check_habit_data(habit, "vorgestern", TODAY)["serie"] == 2


# ------------------------------------------------------------------ Erinnerungen wandern mit
def test_postponing_a_task_moves_its_reminder(store: NoteStore) -> None:
    note = server.add_data("Zahnarzt anrufen", "2026-11-13", "2026-11-13T08:00", TODAY)
    preview = server.preview_update_data(note["id"], faellig="2026-11-16", now=TODAY)
    assert preview["vorschau"] == (
        "Ändern: Zahnarzt anrufen → fällig 16.11.2026, Erinnerung 16.11.2026 08:00"
    )
    changed = server.update_data(note["id"], faellig="2026-11-16", now=TODAY)
    assert changed["erinnern_um"] == "2026-11-16T08:00"
    assert store.take_due_reminders(datetime(2026, 11, 14, tzinfo=UTC)) == []


def test_a_reminder_never_moves_into_the_past_or_after_delivery(store: NoteStore) -> None:
    note = server.add_data("Brief", "2026-11-20", "2026-11-14T08:00", TODAY)
    changed = server.update_data(note["id"], faellig="2026-11-13", now=TODAY)
    assert changed["erinnern_um"] == "2026-11-14T08:00"
    delivered = store.take_due_reminders(datetime(2026, 11, 15, tzinfo=UTC))
    assert len(delivered) == 1
    store.confirm_reminders([n.id for n in delivered], datetime(2026, 11, 15, tzinfo=UTC))
    later = server.update_data(note["id"], faellig="2026-11-25", now=TODAY)
    assert later["erinnern_um"] == "2026-11-14T08:00"


def test_next_reminder_without_a_due_date_lies_ahead(store: NoteStore) -> None:
    """Erinnerung am 13., erst am 16. abgehakt: die nächste kommt am 17., nicht sofort."""
    note = server.add_data("Tabletten", None, "2026-11-13T08:00", TODAY, wiederholung="taeglich")
    done = server.complete_data(note["id"], datetime(2026, 11, 16, 12, tzinfo=UTC))
    following = store.get(done["naechste"]["id"])
    assert following is not None and following.remind_at is not None
    assert following.remind_at.astimezone(server.TZ).strftime("%d.%m. %H:%M") == "17.11. 08:00"
    assert following.due is not None and following.due.isoformat() == "2026-11-17"


def test_the_question_names_priority_category_and_repetition(store: NoteStore) -> None:
    shown = server.preview_add_note(
        "Müll", prioritaet="hoch", kategorie="Haushalt", wiederholung="woechentlich"
    )
    assert shown["vorschau"] == (
        "Merken: Müll (Priorität hoch, Kategorie Haushalt, wiederholt woechentlich)"
    )


@pytest.mark.parametrize("said", ["7:30", "07:30", "7.30"])
def test_alarm_time_without_a_leading_zero(store: NoteStore, said: str) -> None:
    alarm = server.alarm_data(said, now=NOW)
    assert alarm["ok"] and alarm["gestellt"]["klingelt_um"] == "13.11.2026 07:30:00"


def test_in_one_day_is_understood() -> None:
    today = TODAY.date()
    found = server._relative_due("in 1 Tag", today)  # pyright: ignore[reportPrivateUsage]
    assert found is not None and (found - today).days == 1


def test_the_store_keeps_a_habit_once_even_with_umlauts(store: NoteStore) -> None:
    # Zwei Anfragen zugleich kommen beide an der Vorprüfung vorbei: dann zählt die Ablage.
    assert store.add_habit("Übung") is not None
    assert store.add_habit("übung") is None
