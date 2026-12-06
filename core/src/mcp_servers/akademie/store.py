"""Lokale Ablage der Academy (M9): Lernzettel, Karteikarten, Klausuren in einer SQLite-Datei.
Nur dieser Server liest und schreibt sie."""

import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS lernzettel (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fach TEXT NOT NULL,
        titel TEXT NOT NULL,
        inhalt TEXT NOT NULL,
        quelle TEXT,
        created TEXT NOT NULL
    )""",
)


@dataclass(frozen=True)
class Lernzettel:
    id: int
    fach: str
    titel: str
    inhalt: str
    quelle: str | None
    created: datetime


def _zettel(row: tuple[object, ...]) -> Lernzettel:
    zettel_id, fach, titel, inhalt, quelle, created = row
    return Lernzettel(
        id=int(str(zettel_id)),
        fach=str(fach),
        titel=str(titel),
        inhalt=str(inhalt),
        quelle=str(quelle) if quelle else None,
        created=datetime.fromisoformat(str(created)),
    )


class AkademieStore:
    def __init__(self, path: Path) -> None:
        self._path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            for statement in _SCHEMA:
                conn.execute(statement)

    @contextmanager
    def _connect(self) -> Generator[sqlite3.Connection]:
        """Verbindung mit Commit am Ende, die IMMER geschlossen wird (unter Windows bliebe die
        Datei sonst gesperrt)."""
        with closing(sqlite3.connect(self._path, timeout=10.0)) as conn, conn:
            yield conn

    # ------------------------------------------------------------------ Lernzettel (M9.1)
    def add_zettel(
        self, fach: str, titel: str, inhalt: str, quelle: str | None, now: datetime | None = None
    ) -> Lernzettel:
        created = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO lernzettel (fach, titel, inhalt, quelle, created) VALUES (?,?,?,?,?)",
                (fach, titel, inhalt, quelle, created),
            )
            zettel_id = int(cur.lastrowid or 0)
        found = self.get_zettel(zettel_id)
        assert found is not None
        return found

    def get_zettel(self, zettel_id: int) -> Lernzettel | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, fach, titel, inhalt, quelle, created FROM lernzettel WHERE id = ?",
                (zettel_id,),
            ).fetchone()
        return _zettel(row) if row else None

    def zettel(self, fach: str | None = None) -> list[Lernzettel]:
        query = "SELECT id, fach, titel, inhalt, quelle, created FROM lernzettel"
        args: tuple[str, ...] = ()
        if fach:
            query += " WHERE fach = ? COLLATE NOCASE"
            args = (fach,)
        with self._connect() as conn:
            rows = conn.execute(query + " ORDER BY fach COLLATE NOCASE, id", args).fetchall()
        return [_zettel(row) for row in rows]
