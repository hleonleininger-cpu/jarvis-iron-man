"""Lokale Ablage für Notizen und Aufgaben (SQLite). Nur dieser Server liest und schreibt sie."""

import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    due TEXT,
    created TEXT NOT NULL,
    done_at TEXT
)
"""
# Spalten, die später dazugekommen sind; ältere Dateien werden beim Öffnen ergänzt.
# kind: NULL = Notiz/Aufgabe, "timer" = Timer oder Wecker (M4.13). Timer erscheinen nicht unter
# den Aufgaben und gelten nach dem Klingeln als erledigt.
# priority: 1 niedrig, 2 normal, 3 hoch. category: freier Name (Projekt oder Ziel).
# repeat: "daily" oder "weekly"; beim Erledigen entsteht die nächste Instanz (M6.5).
_EXTRA_COLUMNS = (
    ("remind_at", "TEXT"),
    ("reminded_at", "TEXT"),
    ("kind", "TEXT"),
    ("priority", "INTEGER"),
    ("category", "TEXT"),
    ("repeat", "TEXT"),
)
_FIELDS = (
    "id, text, due, created, done_at, remind_at, reminded_at, kind, priority, category, repeat"
)
TIMER = "timer"
NORMAL_PRIORITY = 2
REPEAT_STEPS = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}


@dataclass(frozen=True)
class Note:
    id: int
    text: str
    due: date | None
    created: datetime
    done_at: datetime | None
    remind_at: datetime | None = None  # Zeitpunkt der Erinnerung (UTC)
    reminded_at: datetime | None = None  # wann sie zugestellt wurde
    kind: str | None = None  # None = Notiz/Aufgabe, TIMER = Timer oder Wecker
    priority: int = NORMAL_PRIORITY
    category: str | None = None
    repeat: str | None = None  # None, "daily" oder "weekly"

    @property
    def done(self) -> bool:
        return self.done_at is not None


def _when(value: object) -> datetime | None:
    return datetime.fromisoformat(str(value)) if value else None


def _row(row: tuple[object, ...]) -> Note:
    (
        note_id,
        text,
        due,
        created,
        done_at,
        remind_at,
        reminded_at,
        kind,
        priority,
        category,
        repeat,
    ) = row
    return Note(
        id=int(str(note_id)),
        text=str(text),
        due=date.fromisoformat(str(due)) if due else None,
        created=datetime.fromisoformat(str(created)),
        done_at=_when(done_at),
        remind_at=_when(remind_at),
        reminded_at=_when(reminded_at),
        kind=str(kind) if kind else None,
        priority=int(str(priority)) if priority else NORMAL_PRIORITY,
        category=str(category) if category else None,
        repeat=str(repeat) if repeat else None,
    )


class NoteStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(_SCHEMA)
            existing = {row[1] for row in conn.execute("PRAGMA table_info(notes)")}
            for column, kind in _EXTRA_COLUMNS:
                if column not in existing:
                    conn.execute(f"ALTER TABLE notes ADD COLUMN {column} {kind}")

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection]:
        """Verbindung mit Commit am Ende, die IMMER geschlossen wird. (`with sqlite3.connect()`
        allein schließt nicht; unter Windows bliebe die Datei gesperrt.)"""
        with closing(sqlite3.connect(self._path, timeout=10.0)) as conn, conn:
            yield conn

    def add(
        self,
        text: str,
        due: date | None,
        now: datetime | None = None,
        remind_at: datetime | None = None,
        kind: str | None = None,
        priority: int = NORMAL_PRIORITY,
        category: str | None = None,
        repeat: str | None = None,
    ) -> Note:
        created = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        remind = remind_at.astimezone(UTC).isoformat(timespec="seconds") if remind_at else None
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO notes "
                "(text, due, created, remind_at, kind, priority, category, repeat)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    text,
                    due.isoformat() if due else None,
                    created,
                    remind,
                    kind,
                    priority,
                    category,
                    repeat,
                ),  # fmt: skip
            )
            note_id = int(cur.lastrowid or 0)
        found = self.get(note_id)
        assert found is not None
        return found

    def get(self, note_id: int) -> Note | None:
        with self._connect() as conn:
            row = conn.execute(f"SELECT {_FIELDS} FROM notes WHERE id = ?", (note_id,)).fetchone()
        return _row(row) if row else None

    def entries(self, include_done: bool = False) -> list[Note]:
        """Offene (bzw. alle) Einträge: fällige zuerst nach Datum, dann die übrigen nach Alter.
        Timer und Wecker zählen nicht dazu (siehe timers)."""
        query = f"SELECT {_FIELDS} FROM notes WHERE kind IS NULL"
        if not include_done:
            query += " AND done_at IS NULL"
        query += " ORDER BY due IS NULL, due, priority DESC, id"
        with self._connect() as conn:
            return [_row(row) for row in conn.execute(query).fetchall()]

    def complete(self, note_id: int, now: datetime | None = None) -> Note | None:
        """Markiert als erledigt. None, wenn es den Eintrag nicht gibt. Bei einer Wiederholung
        entsteht dabei die nächste Instanz (siehe next_instance)."""
        stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "UPDATE notes SET done_at = ? WHERE id = ? AND done_at IS NULL", (stamp, note_id)
            )
        return self.get(note_id)

    def next_instance(self, note: Note, today: date, now: datetime | None = None) -> Note | None:
        """Legt die nächste Instanz einer wiederkehrenden Aufgabe an: Fälligkeit (sonst heute) plus
        Schritt, aber immer nach heute. Eine Erinnerung wandert um dieselbe Zahl Tage mit."""
        step = REPEAT_STEPS.get(note.repeat or "")
        if step is None:
            return None
        due = (note.due or today) + step
        while due <= today:
            due += step
        shift = due - (note.due or today)
        remind = note.remind_at + shift if note.remind_at else None
        return self.add(
            note.text,
            due,
            now=now,
            remind_at=remind,
            priority=note.priority,
            category=note.category,
            repeat=note.repeat,
        )

    def update(
        self,
        note_id: int,
        due: date | None = None,
        priority: int | None = None,
        category: str | None = None,
    ) -> Note | None:
        """Ändert Fälligkeit, Priorität oder Kategorie; nicht angegebene Felder bleiben. Eine schon
        zugestellte Erinnerung bleibt unberührt. None, wenn es den Eintrag nicht gibt."""
        sets: list[str] = []
        values: list[object] = []
        if due is not None:
            sets.append("due = ?")
            values.append(due.isoformat())
        if priority is not None:
            sets.append("priority = ?")
            values.append(priority)
        if category is not None:
            sets.append("category = ?")
            values.append(category or None)
        if sets:
            with self._connect() as conn:
                conn.execute(f"UPDATE notes SET {', '.join(sets)} WHERE id = ?", (*values, note_id))
        return self.get(note_id)

    def timers(self) -> list[Note]:
        """Laufende Timer und Wecker, der nächste zuerst."""
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {_FIELDS} FROM notes WHERE kind = ? AND done_at IS NULL "
                "ORDER BY remind_at, id",
                (TIMER,),
            ).fetchall()
        return [_row(row) for row in rows]

    def take_due_reminders(self, now: datetime | None = None) -> list[Note]:
        """Fällige, noch nicht zugestellte Erinnerungen offener Einträge; in derselben Transaktion
        als zugestellt markiert, damit jede genau einmal kommt (auch bei zwei Abholern)."""
        stamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                f"SELECT {_FIELDS} FROM notes WHERE remind_at IS NOT NULL AND remind_at <= ? "
                "AND reminded_at IS NULL AND done_at IS NULL ORDER BY remind_at, id",
                (stamp,),
            ).fetchall()
            conn.executemany(
                "UPDATE notes SET reminded_at = ? WHERE id = ?", [(stamp, row[0]) for row in rows]
            )
            # Ein Timer ist mit dem Klingeln erledigt; eine Aufgabe mit Erinnerung bleibt offen.
            conn.executemany(
                "UPDATE notes SET done_at = ? WHERE id = ? AND kind = ?",
                [(stamp, row[0], TIMER) for row in rows],
            )
        return [_row(row) for row in rows]

    def count(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0])
