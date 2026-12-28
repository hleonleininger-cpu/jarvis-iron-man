"""Zeilen zweier Ablagen zusammenführen (Datenumzug ADR-056, Reisemodus ADR-057).

Nur anfügen. Jeder Rechner nummeriert für sich, deshalb wird nie über die Nummer verglichen,
sondern darüber, was der Eintrag ist (`identity`, z. B. Text und Anlagezeit). Gleicher Eintrag mit
anderem Stand (`compare`) ist ein Konflikt und bleibt auf beiden Seiten, wie er ist.
"""

import hashlib
import json
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Sequence
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp_servers.memory.store import MemoryStore
from mcp_servers.notes.store import NoteStore
from mcp_servers.projekte.store import ProjectStore

Row = dict[str, Any]


@dataclass(frozen=True)
class Table:
    db: str
    name: str
    identity: tuple[str, ...]
    compare: tuple[str, ...]
    carried: tuple[str, ...] = ()  # beim Anfügen mitgenommen, aber nicht verglichen
    skip: Callable[[Row], bool] = lambda row: False

    @property
    def key(self) -> str:
        return f"{self.db.removesuffix('.sqlite3')}.{self.name}"

    @property
    def columns(self) -> tuple[str, ...]:
        return (*self.identity, *self.compare, *self.carried)


NOTES = Table(
    "notizen.sqlite3",
    "notes",
    ("text", "created", "kind"),
    ("due", "done_at", "remind_at", "reminded_at", "priority", "category", "repeat"),
    # Laufende Timer und Wecker gehören dem Gerät: sie klingelten sonst zweimal.
    skip=lambda row: row.get("kind") == "timer",
)
MEMORIES = Table(
    "gedaechtnis.sqlite3", "memories", ("text",), ("kind",), ("created", "embedding", "embed_model")
)
ITEMS = Table(
    "projekte.sqlite3",
    "items",
    ("kind", "title", "created"),
    ("detail", "category", "status", "due", "amount_cents"),
    ("updated",),
)
HABITS = Table("notizen.sqlite3", "habits", ("name", "created"), ("archived_at",))
QUOTES = Table(
    "notizen.sqlite3",
    "quotes",
    ("book_key", "text_key"),
    ("page",),
    ("text", "book", "created"),
)
TABLES = (NOTES, MEMORIES, ITEMS, HABITS, QUOTES)
STORES: dict[str, Callable[[Path], object]] = {
    "notizen.sqlite3": NoteStore,
    "gedaechtnis.sqlite3": MemoryStore,
    "projekte.sqlite3": ProjectStore,
}
# Zeilen ohne eigene Nummer: Tage einer Gewohnheit. Die Dokumentstücke im Gedächtnis sind nur ein
# Index über Dateien dieses Rechners und werden nicht übertragen.
HABIT_LOG = "habit_log"


def normal(table: Table, column: str, value: Any) -> Any:
    if table is MEMORIES and column == "text":  # wie die Ablage: ohne Groß-/Kleinschreibung
        return str(value).casefold()
    if table is HABITS and column == "name":
        return str(value).casefold()
    if table is NOTES and column == "priority":  # alte Zeilen haben keine: gilt als normal
        return value or 2
    # Erledigt und zugestellt zählen als Ja oder Nein: eine Erinnerung, die auf beiden Rechnern
    # geklingelt hat, ist kein Konflikt, nur weil die Uhrzeiten abweichen.
    if table is NOTES and column in ("done_at", "reminded_at"):
        return value is not None
    return value


def anchor(table: Table, row: Row) -> tuple[Any, ...]:
    """Was sich an einem Eintrag nie ändert: daran erkennt der Abgleich seine Nummer wieder."""
    return tuple(normal(table, c, row.get(c)) for c in table.identity)


def identity(table: Table, row: Row) -> tuple[Any, ...]:
    """Woran derselbe Eintrag auf zwei Rechnern erkannt wird."""
    if table is NOTES and row.get("repeat"):
        # Wird eine wiederkehrende Aufgabe auf beiden Rechnern erledigt, legt jeder die nächste
        # an: gleiche Fälligkeit ist dann derselbe Eintrag, auch mit anderer Anlagezeit.
        return (row.get("text"), row.get("repeat"), row.get("due"), row.get("kind"))
    return anchor(table, row)


def content(table: Table, row: Row) -> tuple[Any, ...]:
    return tuple(normal(table, c, row.get(c)) for c in table.compare)


def _checksum(values: tuple[Any, ...]) -> str:
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def content_hash(table: Table, row: Row) -> str:
    return _checksum(content(table, row))


def anchor_hash(table: Table, row: Row) -> str:
    return _checksum(anchor(table, row))


@dataclass
class Pairs:
    same: list[tuple[Row, Row]]
    differ: list[tuple[Row, Row]]
    new: list[Row]  # nur in der Quelle
    only_target: list[Row]


def pair(table: Table, source: Sequence[Row], target: Sequence[Row]) -> Pairs:
    """Ordnet jeder Quellzeile höchstens eine Zielzeile zu: erst gleiche, dann geänderte. Zwei
    gleiche Einträge in der Quelle bleiben zwei."""
    free: dict[tuple[Any, ...], list[Row]] = defaultdict(list)
    for row in target:
        free[identity(table, row)].append(row)
    result = Pairs([], [], [], [])
    rest: list[Row] = []
    for row in source:
        candidates = free[identity(table, row)]
        match = next((c for c in candidates if content(table, c) == content(table, row)), None)
        if match is None:
            rest.append(row)
            continue
        candidates.remove(match)
        result.same.append((row, match))
    for row in rest:
        candidates = free[identity(table, row)]
        if candidates:
            result.differ.append((row, candidates.pop(0)))
        else:
            result.new.append(row)
    result.only_target = [row for rows in free.values() for row in rows]
    return result


def differing(table: Table, a: Row, b: Row) -> list[str]:
    """Namen der abweichenden Felder, nie ihre Werte."""
    return [c for c, x, y in zip(table.compare, content(table, a), content(table, b), strict=True)
            if x != y]  # fmt: skip


def _read(conn: sqlite3.Connection, name: str) -> list[Row]:
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)
    ).fetchone():
        return []
    cursor = conn.execute(f'SELECT * FROM "{name}" ORDER BY rowid')
    columns = [column[0] for column in cursor.description]
    return [dict(zip(columns, row, strict=True)) for row in cursor]


def read_rows(path: Path, name: str) -> list[Row]:
    """Nur lesend: eine fehlende Datei oder Tabelle ist leer, nichts wird angelegt oder geändert."""
    if not path.is_file():
        return []
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        return _read(conn, name)


def rows_of(conn: sqlite3.Connection, table: Table) -> list[Row]:
    return [row for row in _read(conn, table.name) if not table.skip(row)]


def insert(conn: sqlite3.Connection, table: Table, row: Row) -> int:
    """Fügt eine Zeile mit neuer Nummer an. Spalten, die der Quelle fehlen, bleiben leer."""
    columns = [c for c in table.columns if row.get(c) is not None]
    marks = ", ".join("?" for _ in columns)
    cursor = conn.execute(
        f"INSERT INTO {table.name} ({', '.join(columns)}) VALUES ({marks})",
        [row[c] for c in columns],
    )
    return int(cursor.lastrowid or 0)
