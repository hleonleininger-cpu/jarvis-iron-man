"""Lokale Ablage der Academy (M9): Lernzettel, Karteikarten, Klausuren in einer SQLite-Datei.
Nur dieser Server liest und schreibt sie."""

import sqlite3
from collections.abc import Generator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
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
    # Karteikarten (M9.2) im Leitner-System: box 1 bis 5, due = nächster Abfragetag.
    """CREATE TABLE IF NOT EXISTS karten (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fach TEXT NOT NULL,
        frage TEXT NOT NULL,
        antwort TEXT NOT NULL,
        zettel_id INTEGER,
        box INTEGER NOT NULL DEFAULT 1,
        due TEXT NOT NULL,
        created TEXT NOT NULL
    )""",
    # Klausuren (M9.3)
    """CREATE TABLE IF NOT EXISTS klausuren (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        fach TEXT NOT NULL,
        datum TEXT NOT NULL,
        thema TEXT,
        created TEXT NOT NULL
    )""",
)
# Tage bis zur nächsten Abfrage je Fach; falsch beantwortet heißt: zurück in Fach 1.
BOX_DAYS = (1, 2, 4, 8, 16)


@dataclass(frozen=True)
class Karte:
    id: int
    fach: str
    frage: str
    antwort: str
    zettel_id: int | None
    box: int
    due: date


@dataclass(frozen=True)
class Klausur:
    id: int
    fach: str
    datum: date
    thema: str | None


_CARD_FIELDS = "id, fach, frage, antwort, zettel_id, box, due"


def _karte(row: tuple[object, ...]) -> Karte:
    card_id, fach, frage, antwort, zettel_id, box, due = row
    return Karte(
        id=int(str(card_id)),
        fach=str(fach),
        frage=str(frage),
        antwort=str(antwort),
        zettel_id=int(str(zettel_id)) if zettel_id is not None else None,
        box=int(str(box)),
        due=date.fromisoformat(str(due)),
    )


def _klausur(row: tuple[object, ...]) -> Klausur:
    exam_id, fach, datum, thema = row
    return Klausur(
        id=int(str(exam_id)),
        fach=str(fach),
        datum=date.fromisoformat(str(datum)),
        thema=str(thema) if thema else None,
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

    # ------------------------------------------------------------ Karteikarten (M9.2)
    def add_cards(
        self,
        fach: str,
        cards: list[tuple[str, str]],
        zettel_id: int | None,
        today: date,
        now: datetime | None = None,
    ) -> int:
        """Legt Karten an (neu = heute fällig). Dieselbe Frage im selben Fach zählt nur einmal."""
        created = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        added = 0
        with self._connect() as conn:
            for frage, antwort in cards:
                dup = conn.execute(
                    "SELECT 1 FROM karten "
                    "WHERE fach = ? COLLATE NOCASE AND frage = ? COLLATE NOCASE",
                    (fach, frage),
                ).fetchone()
                if dup:
                    continue
                conn.execute(
                    "INSERT INTO karten (fach, frage, antwort, zettel_id, box, due, created) "
                    "VALUES (?,?,?,?,1,?,?)",
                    (fach, frage, antwort, zettel_id, today.isoformat(), created),
                )
                added += 1
        return added

    def get_card(self, card_id: int) -> Karte | None:
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {_CARD_FIELDS} FROM karten WHERE id = ?", (card_id,)
            ).fetchone()
        return _karte(row) if row else None

    def due_cards(self, today: date, fach: str | None = None, limit: int = 1) -> list[Karte]:
        """Fällige Karten, die am längsten warten (niedrigstes Fach, dann älteste) zuerst."""
        query = f"SELECT {_CARD_FIELDS} FROM karten WHERE due <= ?"
        args: list[object] = [today.isoformat()]
        if fach:
            query += " AND fach = ? COLLATE NOCASE"
            args.append(fach)
        query += " ORDER BY due, box, id LIMIT ?"
        args.append(limit)
        with self._connect() as conn:
            return [_karte(r) for r in conn.execute(query, args).fetchall()]

    def grade_card(self, card_id: int, correct: bool, today: date) -> Karte | None:
        card = self.get_card(card_id)
        if card is None:
            return None
        box = min(card.box + 1, len(BOX_DAYS)) if correct else 1
        due = today + timedelta(days=BOX_DAYS[box - 1])
        with self._connect() as conn:
            conn.execute(
                "UPDATE karten SET box = ?, due = ? WHERE id = ?", (box, due.isoformat(), card_id)
            )
        return self.get_card(card_id)

    def card_counts(self, today: date) -> list[tuple[str, int, int]]:
        """(Fach, Karten gesamt, davon fällig) je Fach."""
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT fach, COUNT(*), SUM(CASE WHEN due <= ? THEN 1 ELSE 0 END) FROM karten "
                "GROUP BY fach COLLATE NOCASE ORDER BY fach COLLATE NOCASE",
                (today.isoformat(),),
            ).fetchall()
        return [(str(f), int(n), int(d or 0)) for f, n, d in rows]

    def card_totals(self, fach: str) -> tuple[int, int]:
        """(Karten, davon schon im höchsten Fach) eines Fachs."""
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*), SUM(CASE WHEN box >= ? THEN 1 ELSE 0 END) FROM karten "
                "WHERE fach = ? COLLATE NOCASE",
                (len(BOX_DAYS), fach),
            ).fetchone()
        return int(row[0]), int(row[1] or 0)

    # --------------------------------------------------------------------- Klausuren (M9.3)
    def add_exam(
        self, fach: str, datum: date, thema: str | None, now: datetime | None = None
    ) -> Klausur:
        created = (now or datetime.now(UTC)).isoformat(timespec="seconds")
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO klausuren (fach, datum, thema, created) VALUES (?,?,?,?)",
                (fach, datum.isoformat(), thema, created),
            )
            exam_id = int(cur.lastrowid or 0)
        found = self.get_exam(exam_id)
        assert found is not None
        return found

    def get_exam(self, exam_id: int) -> Klausur | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, fach, datum, thema FROM klausuren WHERE id = ?", (exam_id,)
            ).fetchone()
        return _klausur(row) if row else None

    def upcoming_exams(self, today: date) -> list[Klausur]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, fach, datum, thema FROM klausuren WHERE datum >= ? ORDER BY datum, id",
                (today.isoformat(),),
            ).fetchall()
        return [_klausur(r) for r in rows]
