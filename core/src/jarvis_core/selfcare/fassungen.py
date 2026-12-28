"""Aufbewahrte Fassungen des Abgleichs (ADR-061).

Eine zusätzliche Tabelle in denselben Ablagen, kein zweiter Speicher; die MCP-Server lesen sie
nicht, eine wartende Regel wirkt also nicht. Darin steht, was der Abgleich nicht selbst
entscheidet (Konflikt, Regel, unterwegs geändert und am PC gelöscht), und jeder Stand, den er
überschreibt. Nur die Felder, die abweichen: Text und Titel stehen nur darin, solange es den
Eintrag auf diesem Rechner noch nicht gibt.
"""

import json
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from jarvis_core.selfcare import zusammen
from jarvis_core.selfcare.zusammen import ITEMS, MEMORIES, NOTES, Row, Table

NAME = "abgleich_fassungen"
TABLES = {table.db.removesuffix(".sqlite3"): table for table in (NOTES, MEMORIES, ITEMS)}
_SCHEMA = f"""CREATE TABLE IF NOT EXISTS {NAME} (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    erstellt TEXT NOT NULL,
    seite TEXT NOT NULL,
    art TEXT NOT NULL,
    nummer INTEGER,
    anker TEXT NOT NULL,
    pruefsumme TEXT NOT NULL,
    werte TEXT NOT NULL,
    entscheidung TEXT,
    stand TEXT
)"""


class DecisionError(Exception):
    """Entscheidung nicht möglich (deutsche Meldung)."""


@dataclass(frozen=True)
class Version:
    ref: str  # "notizen:3"
    table: Table
    created: str
    side: str  # von welchem Rechner die Werte stammen: "mac" | "pc"
    kind: str  # "konflikt" | "regel" | "geloescht" | "ersetzt"
    number: int | None
    anchor: str
    checksum: str
    values: dict[str, Any]
    decision: str | None  # None = offen, "uebernommen", "behalten"
    state: str | None  # bei "behalten": Prüfsumme des Eintrags, gegen den entschieden wurde


def add(
    conn: sqlite3.Connection,
    table: Table,
    *,
    side: str,
    kind: str,
    number: int | None,
    anchor: str,
    values: Row,
    now: datetime,
) -> None:
    """Bewahrt eine Fassung auf. Dieselbe offene (oder schon archivierte) kommt nicht doppelt."""
    conn.execute(_SCHEMA)
    checksum = zusammen.content_hash(table, values)
    closed = "ersetzt" if kind == "ersetzt" else None
    if conn.execute(
        f"SELECT 1 FROM {NAME} WHERE seite = ? AND anker = ? AND pruefsumme = ?"
        " AND entscheidung IS ?",
        (side, anchor, checksum, closed),
    ).fetchone():
        return
    conn.execute(
        f"INSERT INTO {NAME} (erstellt, seite, art, nummer, anker, pruefsumme, werte,"
        " entscheidung) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            now.isoformat(timespec="seconds"),
            side,
            kind,
            number,
            anchor,
            checksum,
            json.dumps(values, ensure_ascii=False),
            closed,
        ),
    )


def listing(home: Path) -> list[Version]:
    """Alle Fassungen dieses Rechners, nur lesend."""
    return [
        Version(
            f"{prefix}:{row['id']}",
            table,
            row["erstellt"],
            row["seite"],
            row["art"],
            row["nummer"],
            row["anker"],
            row["pruefsumme"],
            json.loads(row["werte"]),
            row["entscheidung"],
            row["stand"],
        )
        for prefix, table in TABLES.items()
        for row in zusammen.read_rows(home / table.db, NAME)
    ]


def current(conn: sqlite3.Connection, version: Version) -> Row | None:
    """Der Eintrag, zu dem die Fassung gehört, so wie er jetzt ist."""
    for row in zusammen.rows_of(conn, version.table):
        if version.number is not None and row["id"] != version.number:
            continue
        if zusammen.anchor_hash(version.table, row) == version.anchor:
            return row
    return None


def read_current(home: Path, version: Version) -> Row | None:
    path = home / version.table.db
    if not path.is_file():
        return None
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        return current(conn, version)


def replace(
    conn: sqlite3.Connection,
    table: Table,
    row: Row,
    values: Row,
    *,
    side: str,
    now: datetime,
) -> None:
    """Ändert die Vergleichsfelder eines Eintrags; der bisherige Stand (von `side`) bleibt in
    derselben Transaktion erhalten."""
    columns = [c for c in (*table.compare, "updated") if c in table.columns and c in values]
    if not columns:
        return
    before = {c: row.get(c) for c in columns}
    add(
        conn,
        table,
        side=side,
        kind="ersetzt",
        number=row["id"],
        anchor=zusammen.anchor_hash(table, row),
        values=before,
        now=now,
    )
    sets = ", ".join(f"{column} = ?" for column in columns)  # Namen aus der Tabellenliste
    conn.execute(
        f"UPDATE {table.name} SET {sets} WHERE id = ?",
        (*(values[c] for c in columns), row["id"]),
    )


def decide(home: Path, ref: str, *, take: bool, now: datetime) -> None:
    """Entscheidung an diesem Rechner: `take` übernimmt die Fassung in den Eintrag, sonst bleibt
    der Eintrag. Beides löscht nichts."""
    version = next((v for v in listing(home) if v.ref == ref), None)
    if version is None:
        raise DecisionError(f"Keine Fassung {ref}.")
    if not take and version.decision is not None:
        raise DecisionError(f"{ref} ist schon entschieden.")
    table, number = version.table, int(ref.partition(":")[2])
    zusammen.STORES[table.db](home / table.db)
    with closing(sqlite3.connect(home / table.db, timeout=10.0)) as conn, conn:
        conn.execute("PRAGMA secure_delete = ON")  # wie die Ablage des Gedächtnisses
        conn.execute("PRAGMA journal_mode = TRUNCATE")
        conn.execute("BEGIN IMMEDIATE")
        row = current(conn, version)
        if not take:
            state = None if row is None else zusammen.content_hash(table, row)
            conn.execute(
                f"UPDATE {NAME} SET entscheidung = 'behalten', stand = ? WHERE id = ?",
                (state, number),
            )
            return
        values = version.values
        if row is None:
            if version.number is not None or not all(values.get(c) for c in table.identity[:1]):
                raise DecisionError("Den Eintrag gibt es hier nicht mehr.")
            zusammen.insert(conn, table, values)
        elif zusammen.content(table, row) != zusammen.content(table, values):
            # Ersetzt wird der Stand dieses Rechners: beim Zurückholen derselbe wie damals,
            # sonst der des PC (Fassungen vom Mac werden am PC entschieden).
            other = version.side if version.kind == "ersetzt" else "pc"
            replace(conn, table, row, values, side=other, now=now)
        if version.decision != "ersetzt":
            # Der Eintrag steht jetzt in der Ablage: Text nicht ein zweites Mal aufheben, sonst
            # bliebe er nach "Vergiss das" hier liegen.
            rest = {c: v for c, v in values.items() if c in (*table.compare, "updated")}
            conn.execute(
                f"UPDATE {NAME} SET entscheidung = 'uebernommen', werte = ? WHERE id = ?",
                (json.dumps(rest, ensure_ascii=False), number),
            )
