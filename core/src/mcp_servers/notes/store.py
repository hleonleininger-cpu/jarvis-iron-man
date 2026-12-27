"""Lokale Ablage für Notizen und Aufgaben (SQLite). Nur dieser Server liest und schreibt sie."""

import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from mcp_servers.calendar.timeutil import TZ

_SCHEMA = """
CREATE TABLE IF NOT EXISTS notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    due TEXT,
    created TEXT NOT NULL,
    done_at TEXT
)
"""
# Gewohnheiten (M6.6) liegen in derselben Datei: eine Zeile je Gewohnheit, ein Eintrag je Tag.
_HABIT_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS habits (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT NOT NULL,
        created TEXT NOT NULL,
        archived_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS habit_log (
        habit_id INTEGER NOT NULL,
        day TEXT NOT NULL,
        PRIMARY KEY (habit_id, day)
    )""",
)
# Buchsätze (J-027): eigene Tabelle, damit list_notes sie nie dem Modell zeigt. Die Schlüssel sind
# Satz und Buch ohne Satzzeichen und Großschreibung: derselbe Satz kommt je Buch nur einmal hinein.
_QUOTE_SCHEMA = """CREATE TABLE IF NOT EXISTS quotes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    book TEXT NOT NULL,
    page INTEGER,
    created TEXT NOT NULL,
    text_key TEXT NOT NULL,
    book_key TEXT NOT NULL,
    UNIQUE (book_key, text_key)
)"""

# Spalten, die später dazugekommen sind; ältere Dateien werden beim Öffnen ergänzt.
# kind: NULL = Notiz/Aufgabe, "timer" = Timer oder Wecker (M4.13). Timer erscheinen nicht unter
# den Aufgaben und gelten nach dem Klingeln als erledigt.
# priority: 1 niedrig, 2 normal, 3 hoch. category: freier Name (Projekt oder Ziel).
# repeat: "daily" oder "weekly"; beim Erledigen entsteht die nächste Instanz (M6.5).
_EXTRA_COLUMNS = (
    ("remind_at", "TEXT"),
    ("reminded_at", "TEXT"),
    ("claimed_at", "TEXT"),
    ("kind", "TEXT"),
    ("priority", "INTEGER"),
    ("category", "TEXT"),
    ("repeat", "TEXT"),
)
_FIELDS = (
    "id, text, due, created, done_at, remind_at, reminded_at, kind, priority, category, repeat"
)
TIMER = "timer"
CLAIM_SECONDS = 60  # so lange gilt eine abgeholte, noch nicht bestätigte Erinnerung als unterwegs
NORMAL_PRIORITY = 2
REPEAT_STEPS = {"daily": timedelta(days=1), "weekly": timedelta(days=7)}


@dataclass(frozen=True)
class Habit:
    id: int
    name: str
    created: datetime
    days: frozenset[date]  # alle abgehakten Tage

    def streak(self, today: date) -> int:
        """Aufeinanderfolgende Tage bis heute. Ist heute noch offen, zählt die Serie bis gestern
        weiter, damit sie nicht schon morgens als gerissen gilt."""
        day = today if today in self.days else today - timedelta(days=1)
        count = 0
        while day in self.days:
            count += 1
            day -= timedelta(days=1)
        return count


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


@dataclass(frozen=True)
class Quote:
    id: int
    text: str
    book: str
    page: int | None


def quote_key(text: str) -> str:
    """Nur Buchstaben und Ziffern, klein: so vergleicht die Ablage Sätze und Buchtitel."""
    letters = "".join(c if c.isalnum() else " " for c in text.casefold())
    return " ".join(letters.split())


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
            for statement in (*_HABIT_SCHEMA, _QUOTE_SCHEMA):
                conn.execute(statement)
            existing = {row[1] for row in conn.execute("PRAGMA table_info(notes)")}
            if any(column not in existing for column, _ in _EXTRA_COLUMNS):
                # Unter Schreibsperre noch einmal nachsehen: ein zweiter Prozess ergänzt
                # dieselbe alte Datei vielleicht gerade.
                conn.execute("BEGIN IMMEDIATE")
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

    def complete(self, note_id: int, now: datetime | None = None) -> bool:
        """Markiert als erledigt. False, wenn es den Eintrag nicht gibt oder er schon erledigt war:
        Nur wer ihn wirklich abhakt, legt danach die nächste Instanz an (siehe next_instance)."""
        stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                "UPDATE notes SET done_at = ? WHERE id = ? AND done_at IS NULL", (stamp, note_id)
            )
        return cur.rowcount > 0

    def next_instance(self, note: Note, today: date, now: datetime | None = None) -> Note | None:
        """Legt die nächste Instanz einer wiederkehrenden Aufgabe an: Fälligkeit (sonst Tag der
        Erinnerung, sonst heute) plus Schritt, aber immer nach heute. Eine Erinnerung
        wandert um dieselbe Zahl Tage mit."""
        step = REPEAT_STEPS.get(note.repeat or "")
        if step is None:
            return None
        remind = note.remind_at.astimezone(TZ) if note.remind_at else None
        base = note.due or (remind.date() if remind else today)
        due = base + step
        while due <= today:
            due += step
        # In Ortszeit rechnen: "jeden Tag um 8" bleibt auch nach der Zeitumstellung um 8.
        remind = remind + (due - base) if remind else None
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
        remind_at: datetime | None = None,
    ) -> Note | None:
        """Ändert Fälligkeit, Priorität, Kategorie oder Erinnerung; nicht angegebene Felder bleiben.
        None, wenn es den Eintrag nicht gibt."""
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
        if remind_at is not None:
            sets.append("remind_at = ?")
            values.append(remind_at.astimezone(UTC).isoformat(timespec="seconds"))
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

    def take_due_reminders(
        self, now: datetime | None = None, only_timers: bool = False
    ) -> list[Note]:
        """Fällige, noch nicht angesagte Erinnerungen offener Einträge; in derselben Transaktion
        als abgeholt vermerkt (`claimed_at`), damit zwei Abholer nicht dieselbe bekommen. Als
        zugestellt gilt sie erst mit `confirm_reminders` nach der Ansage (J-020). Bleibt die
        Bestätigung aus, weil der Core dazwischen endete, kommt sie nach CLAIM_SECONDS wieder.
        Mit `only_timers` (ein Modus hält Erinnerungen zurück, M6.8) nur Timer und Wecker: die
        übrigen bleiben in der Datei und kommen nach dem Modus, auch nach einem Neustart."""
        moment = (now or datetime.now(UTC)).astimezone(UTC)
        stamp = moment.isoformat(timespec="seconds")
        stale = (moment - timedelta(seconds=CLAIM_SECONDS)).isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                f"SELECT {_FIELDS} FROM notes WHERE remind_at IS NOT NULL AND remind_at <= ? "
                "AND reminded_at IS NULL AND done_at IS NULL "
                "AND (claimed_at IS NULL OR claimed_at <= ?)"
                + (" AND kind = ?" if only_timers else "")
                + " ORDER BY remind_at, id",
                (stamp, stale, TIMER) if only_timers else (stamp, stale),
            ).fetchall()
            conn.executemany(
                "UPDATE notes SET claimed_at = ? WHERE id = ?", [(stamp, row[0]) for row in rows]
            )
        return [_row(row) for row in rows]

    def confirm_reminders(self, ids: list[int], now: datetime | None = None) -> None:
        """Die Erinnerungen sind angesagt: jetzt gelten sie als zugestellt. Nur, was vorher
        abgeholt wurde; alles andere bleibt unberührt."""
        stamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds")
        if not ids:
            return
        marks = ", ".join("?" for _ in ids)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            rows = conn.execute(
                f"SELECT id FROM notes WHERE id IN ({marks}) AND claimed_at IS NOT NULL "
                "AND reminded_at IS NULL AND done_at IS NULL",
                ids,
            ).fetchall()
            conn.executemany(
                "UPDATE notes SET reminded_at = ? WHERE id = ?", [(stamp, row[0]) for row in rows]
            )
            # Ein Timer ist mit dem Klingeln erledigt; eine Aufgabe mit Erinnerung bleibt offen.
            conn.executemany(
                "UPDATE notes SET done_at = ? WHERE id = ? AND kind = ?",
                [(stamp, row[0], TIMER) for row in rows],
            )

    def count(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM notes").fetchone()[0])

    # ------------------------------------------------------------------ Gewohnheiten (M6.6)
    def add_habit(self, name: str, now: datetime | None = None) -> Habit | None:
        """None, wenn es eine laufende Gewohnheit mit diesem Namen schon gibt (auch bei zwei
        Anfragen zugleich)."""
        created = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        with self._connect() as conn:
            # NOCASE von SQLite kennt nur ASCII: "Übung" und "übung" wären dort zweierlei.
            conn.create_function("falten", 1, str.casefold, deterministic=True)
            cur = conn.execute(
                "INSERT INTO habits (name, created) SELECT ?, ? WHERE NOT EXISTS (SELECT 1 FROM"
                " habits WHERE archived_at IS NULL AND falten(name) = falten(?))",
                (name, created, name),
            )
            habit_id = int(cur.lastrowid or 0) if cur.rowcount == 1 else None
        return self.get_habit(habit_id) if habit_id is not None else None

    def get_habit(self, habit_id: int) -> Habit | None:
        found = [h for h in self.habits(include_archived=True) if h.id == habit_id]
        return found[0] if found else None

    def habits(self, include_archived: bool = False) -> list[Habit]:
        query = "SELECT id, name, created, archived_at FROM habits"
        if not include_archived:
            query += " WHERE archived_at IS NULL"
        with self._connect() as conn:
            rows = conn.execute(query + " ORDER BY id").fetchall()
            logged = conn.execute("SELECT habit_id, day FROM habit_log").fetchall()
        days: dict[int, set[date]] = {}
        for habit_id, day in logged:
            days.setdefault(int(habit_id), set()).add(date.fromisoformat(str(day)))
        return [
            Habit(
                int(r[0]),
                str(r[1]),
                datetime.fromisoformat(str(r[2])),
                frozenset(days.get(int(r[0]), ())),
            )
            for r in rows
        ]

    def check_habit(self, habit_id: int, day: date) -> bool:
        """Hakt den Tag ab. False, wenn er schon abgehakt war."""
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT OR IGNORE INTO habit_log (habit_id, day) VALUES (?, ?)",
                (habit_id, day.isoformat()),
            )
            return cur.rowcount > 0

    def archive_habit(self, habit_id: int, now: datetime | None = None) -> None:
        stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "UPDATE habits SET archived_at = ? WHERE id = ? AND archived_at IS NULL",
                (stamp, habit_id),
            )

    # ------------------------------------------------------------------ Buchsätze (J-027)
    def add_quote(
        self, text: str, book: str, page: int | None, now: datetime | None = None
    ) -> tuple[Quote, bool]:
        """Der gespeicherte Satz und ob er neu ist. Ein bekanntes Buch behält seine Schreibweise."""
        created = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        keys = (quote_key(book), quote_key(text))
        with self._connect() as conn:
            known = conn.execute(
                "SELECT book FROM quotes WHERE book_key = ? ORDER BY id LIMIT 1", keys[:1]
            ).fetchone()
            cur = conn.execute(
                "INSERT OR IGNORE INTO quotes (text, book, page, created, book_key, text_key)"
                " VALUES (?, ?, ?, ?, ?, ?)",
                (text, known[0] if known else book, page, created, *keys),
            )
            row = conn.execute(
                "SELECT id, text, book, page FROM quotes WHERE book_key = ? AND text_key = ?", keys
            ).fetchone()
        return Quote(*row), cur.rowcount > 0

    def quotes(self) -> list[Quote]:
        """Alle Sätze, nach Buch und Seite sortiert (ohne Seite am Ende)."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, text, book, page FROM quotes ORDER BY book_key, page IS NULL, page, id"
            ).fetchall()
        return [Quote(*row) for row in rows]
