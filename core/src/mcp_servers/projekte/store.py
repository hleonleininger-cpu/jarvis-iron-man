"""Lokale Ablage für Ideen, Aufträge und Aufgaben (SQLite). Nur dieser Server liest und schreibt
sie."""

import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path

IDEA, LEAD, TASK = "idee", "auftrag", "aufgabe"
IDEA_STATUS = ("neu", "in_arbeit", "veroeffentlicht", "verworfen")
LEAD_STATUS = ("offen", "angebot", "gewonnen", "bezahlt", "abgelehnt")
TASK_STATUS = ("geplant", "nicht_begonnen", "teilweise", "blockiert", "fertig")
CLAIMABLE = ("nicht_begonnen", "teilweise")
_SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT,
    category TEXT,
    status TEXT NOT NULL,
    due TEXT,
    amount_cents INTEGER,
    created TEXT NOT NULL,
    updated TEXT NOT NULL
)
"""
# Protokoll der Aufgaben (ADR-042): Checkpoints, Fehler und Testergebnisse.
_LOG_SCHEMA = """
CREATE TABLE IF NOT EXISTS task_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id INTEGER NOT NULL,
    time TEXT NOT NULL,
    worker TEXT NOT NULL,
    art TEXT NOT NULL,
    text TEXT NOT NULL,
    passed INTEGER
)
"""
# Spalten für Aufgaben; ältere Dateien werden beim Öffnen ergänzt.
_EXTRA_COLUMNS = (
    ("priority", "INTEGER"),
    ("depends", "TEXT"),  # "3,5": Nummern der Aufgaben, die vorher fertig sein müssen
    ("worker", "TEXT"),
    ("claim_until", "TEXT"),  # UTC; danach darf ein anderer Worker übernehmen
)
_FIELDS = (
    "id, kind, title, detail, category, status, due, amount_cents, created, updated, "
    "priority, depends, worker, claim_until"
)
NORMAL_PRIORITY = 2


@dataclass(frozen=True)
class Item:
    id: int
    kind: str
    title: str
    detail: str | None
    category: str | None
    status: str
    due: date | None
    amount_cents: int | None
    created: datetime
    updated: datetime
    priority: int = NORMAL_PRIORITY
    depends: tuple[int, ...] = ()
    worker: str | None = None
    claim_until: datetime | None = None

    def held(self, now: datetime) -> bool:
        """Läuft gerade eine Übernahme?"""
        return self.worker is not None and self.claim_until is not None and self.claim_until > now


@dataclass(frozen=True)
class LogEntry:
    time: datetime
    worker: str
    art: str
    text: str
    passed: bool | None


def _row(row: tuple[object, ...]) -> Item:
    item_id, kind, title, detail, category, status, due, cents, created, updated = row[:10]
    priority, depends, worker, claim_until = row[10:]
    return Item(
        id=int(str(item_id)),
        kind=str(kind),
        title=str(title),
        detail=str(detail) if detail else None,
        category=str(category) if category else None,
        status=str(status),
        due=date.fromisoformat(str(due)) if due else None,
        amount_cents=int(str(cents)) if cents is not None else None,
        created=datetime.fromisoformat(str(created)),
        updated=datetime.fromisoformat(str(updated)),
        priority=int(str(priority)) if priority else NORMAL_PRIORITY,
        depends=tuple(int(i) for i in str(depends).split(",")) if depends else (),
        worker=str(worker) if worker else None,
        claim_until=datetime.fromisoformat(str(claim_until)) if claim_until else None,
    )


def _utc(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds")


def _tasks(conn: sqlite3.Connection) -> list[Item]:
    """Alle Aufgaben, die wichtigste und älteste zuerst."""
    query = f"SELECT {_FIELDS} FROM items WHERE kind = ?"
    found = [_row(row) for row in conn.execute(query, (TASK,))]
    return sorted(found, key=lambda t: (-t.priority, t.id))


def waiting_for(task: Item, tasks: list[Item]) -> list[int]:
    done = {t.id for t in tasks if t.status == "fertig"}
    return [i for i in task.depends if i not in done]


class ProjectStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")  # zwei Prozesse ergänzen nie gleichzeitig
            conn.execute(_SCHEMA)
            conn.execute(_LOG_SCHEMA)
            existing = {row[1] for row in conn.execute("PRAGMA table_info(items)")}
            for column, kind in _EXTRA_COLUMNS:
                if column not in existing:
                    conn.execute(f"ALTER TABLE items ADD COLUMN {column} {kind}")

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection]:
        """Verbindung mit Commit am Ende, die IMMER geschlossen wird (Windows hält sonst die
        Datei fest)."""
        with closing(sqlite3.connect(self._path, timeout=10.0)) as conn, conn:
            yield conn

    def add(
        self,
        kind: str,
        title: str,
        detail: str | None,
        category: str | None,
        due: date | None,
        amount_cents: int | None,
        now: datetime | None = None,
    ) -> Item:
        stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        status = IDEA_STATUS[0] if kind == IDEA else LEAD_STATUS[0]
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO items (kind, title, detail, category, status, due, amount_cents, "
                "created, updated) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (kind, title, detail, category, status, due.isoformat() if due else None,
                 amount_cents, stamp, stamp),
            )  # fmt: skip
            item_id = int(cur.lastrowid or 0)
        found = self.get(item_id)
        assert found is not None
        return found

    def get(self, item_id: int) -> Item | None:
        with self._connect() as conn:
            row = conn.execute(f"SELECT {_FIELDS} FROM items WHERE id = ?", (item_id,)).fetchone()
        return _row(row) if row else None

    def entries(self, kind: str) -> list[Item]:
        """Einträge einer Art: Frist zuerst (soweit vorhanden), dann nach Anlage."""
        query = f"SELECT {_FIELDS} FROM items WHERE kind = ? ORDER BY due IS NULL, due, id"
        with self._connect() as conn:
            return [_row(row) for row in conn.execute(query, (kind,)).fetchall()]

    def set_status(self, item_id: int, status: str, now: datetime | None = None) -> Item | None:
        stamp = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        with self._connect() as conn:
            conn.execute(
                "UPDATE items SET status = ?, updated = ? WHERE id = ?", (status, stamp, item_id)
            )
        return self.get(item_id)

    def count(self) -> int:
        with self._connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM items").fetchone()[0])

    # ------------------------------------------------------------------ Aufgaben (ADR-042)
    def add_task(
        self,
        title: str,
        detail: str | None,
        priority: int,
        depends: tuple[int, ...],
        status: str,
        now: datetime | None = None,
    ) -> Item | None:
        """None, wenn eine Abhängigkeit keine vorhandene Aufgabe ist."""
        stamp = _utc(now or datetime.now(UTC))
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if not set(depends) <= {t.id for t in _tasks(conn)}:
                return None
            cur = conn.execute(
                "INSERT INTO items (kind, title, detail, status, priority, depends, created, "
                "updated) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (TASK, title, detail, status, priority,
                 ",".join(map(str, depends)) or None, stamp, stamp),
            )  # fmt: skip
            item_id = int(cur.lastrowid or 0)
        return self.get(item_id)

    def tasks(self) -> list[Item]:
        with self._connect() as conn:
            return _tasks(conn)

    def log(self, item_id: int) -> list[LogEntry]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT time, worker, art, text, passed FROM task_log WHERE item_id = ? "
                "ORDER BY id",
                (item_id,),
            ).fetchall()
        return [
            LogEntry(
                datetime.fromisoformat(str(time)),
                str(worker),
                str(art),
                str(text),
                None if passed is None else bool(passed),
            )
            for time, worker, art, text, passed in rows
        ]

    def claim(
        self, worker: str, item_id: int | None, now: datetime, until: datetime
    ) -> tuple[Item | None, str]:
        """Übernimmt eine Aufgabe; Prüfen und Schreiben in einer Transaktion. Ohne Nummer zuerst
        die eigene offene (Wiederaufnahme), sonst die wichtigste freie. Gibt die Aufgabe oder den
        Grund zurück, warum nicht."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            tasks = _tasks(conn)
            free = [
                t
                for t in tasks
                if t.status in CLAIMABLE
                and not waiting_for(t, tasks)
                and (t.worker == worker or not t.held(now))
            ]
            if item_id is None:
                free.sort(key=lambda t: t.worker != worker)  # stabil: Priorität bleibt
                chosen = free[0] if free else None
                if chosen is None:
                    return None, "nothing_to_do"
            else:
                chosen = next((t for t in free if t.id == item_id), None)
                if chosen is None:
                    task = next((t for t in tasks if t.id == item_id), None)
                    if task is None:
                        return None, "not_found"
                    if task.status not in CLAIMABLE:
                        return None, "not_claimable"
                    return None, "waiting" if waiting_for(task, tasks) else "busy"
            conn.execute(
                "UPDATE items SET worker = ?, claim_until = ?, updated = ? WHERE id = ?",
                (worker, _utc(until), _utc(now), chosen.id),
            )
        return self.get(chosen.id), ""

    def report(
        self,
        item_id: int,
        worker: str,
        entries: list[tuple[str, str, bool | None]],
        status: str | None,
        release: bool,
        now: datetime,
        until: datetime,
    ) -> Item | None:
        """Protokoll, Stand und Übernahme in einer Transaktion. None, wenn dieser Worker die
        Aufgabe nicht (mehr) hält; dann wird nichts geschrieben."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            task = next((t for t in _tasks(conn) if t.id == item_id), None)
            if task is None or task.worker != worker or task.status == "fertig":
                return None
            conn.executemany(
                "INSERT INTO task_log (item_id, time, worker, art, text, passed) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [(item_id, _utc(now), worker, art, text, ok) for art, text, ok in entries],
            )
            progressed = entries and task.status == "nicht_begonnen"
            conn.execute(
                "UPDATE items SET status = ?, worker = ?, claim_until = ?, updated = ? "
                "WHERE id = ?",
                (status or ("teilweise" if progressed else task.status),
                 None if release else worker, None if release else _utc(until), _utc(now),
                 item_id),
            )  # fmt: skip
        return self.get(item_id)

    def set_task_status(self, item_id: int, status: str, now: datetime) -> Item | None:
        """Stand von Hand. None, solange eine Übernahme läuft."""
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            task = next((t for t in _tasks(conn) if t.id == item_id), None)
            if task is None or task.held(now):
                return None
            conn.execute(
                "UPDATE items SET status = ?, worker = NULL, claim_until = NULL, updated = ? "
                "WHERE id = ?",
                (status, _utc(now), item_id),
            )
        return self.get(item_id)
