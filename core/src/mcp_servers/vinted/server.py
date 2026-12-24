"""MCP-Server `vinted`: Bestand für den Vinted-Verkauf (M14.8), lokal in einer SQLite-Datei.

Kein Netz und kein Bot: Vinted hat keine offene Schnittstelle und sperrt Konten, die automatisch
bedient werden. JARVIS führt Buch, schreibt das Inserat als Textdatei und Antwortvorlagen.
Hochladen, antworten und verkaufen macht Master selbst.
"""

import argparse
import re
import sqlite3
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

DEFAULT_FILE = Path.home() / ".jarvis" / "vinted.sqlite3"
DEFAULT_LISTINGS = Path.home() / ".jarvis" / "vinted"
STATES = ("offen", "online", "verkauft")
# So heißen die Zustände bei Vinted; links, wie man es sagt.
CONDITIONS = {
    "neu mit etikett": "Neu mit Etikett",
    "neu ohne etikett": "Neu ohne Etikett",
    "neu": "Neu ohne Etikett",
    "wie neu": "Sehr gut",
    "sehr gut": "Sehr gut",
    "gut": "Gut",
    "zufriedenstellend": "Zufriedenstellend",
    "gebraucht": "Gut",
}
MAX_FIELD = 120
MAX_LISTED = 50
MAX_PRICE = 5000.0
LOWER_AFTER = timedelta(days=14)
# Ab hier meldet eine Plattform private Verkäufe ans Finanzamt (Plattformen-Steuertransparenzgesetz)
REPORT_SALES, REPORT_EUROS = 30, 2000

mcp = MCPServer("vinted", log_level="WARNING")
_file = DEFAULT_FILE
_listings = DEFAULT_LISTINGS


def _db() -> sqlite3.Connection:
    _file.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(_file)
    db.row_factory = sqlite3.Row
    db.execute(
        "CREATE TABLE IF NOT EXISTS artikel (id INTEGER PRIMARY KEY, titel TEXT NOT NULL, "
        "marke TEXT NOT NULL, groesse TEXT NOT NULL, zustand TEXT NOT NULL, cent INTEGER NOT NULL, "
        "foto TEXT NOT NULL, stand TEXT NOT NULL DEFAULT 'offen', seit TEXT NOT NULL)"
    )
    return db


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _clean(value: str, what: str, required: bool = False) -> str:
    text = " ".join(value.split())
    if required and not text:
        raise ValueError(f"{what} fehlt.")
    if len(text) > MAX_FIELD:
        raise ValueError(f"{what} darf höchstens {MAX_FIELD} Zeichen lang sein.")
    return text


def _cents(price: float) -> int:
    if not 0 < price <= MAX_PRICE:
        raise ValueError(f"Der Preis muss zwischen 0 und {MAX_PRICE:.0f} Euro liegen.")
    return round(price * 100)


def euros(cents: int) -> str:
    return f"{cents // 100}" + (f",{cents % 100:02d}" if cents % 100 else "") + " €"


def _entry(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"], "titel": row["titel"], "marke": row["marke"], "groesse": row["groesse"],
        "zustand": row["zustand"], "preis": euros(row["cent"]), "stand": row["stand"],
        "seit": row["seit"],
    }  # fmt: skip


def _find(db: sqlite3.Connection, wanted: str) -> sqlite3.Row | dict[str, Any]:
    """Ein Artikel per Nummer oder Teil des Titels, ohne zu raten."""
    word = wanted.strip()
    if word.isdigit():
        rows = db.execute("SELECT * FROM artikel WHERE id = ?", (int(word),)).fetchall()
    else:
        rows = [
            row
            for row in db.execute("SELECT * FROM artikel WHERE stand != 'verkauft'").fetchall()
            if word and word.casefold() in f"{row['marke']} {row['titel']}".casefold()
        ]
    if len(rows) == 1:
        return rows[0]
    if rows:
        return _fail("Mehrere Artikel passen. Nenn die Nummer.", "ambiguous")
    return _fail("Diesen Artikel gibt es im Bestand nicht.", "not_found")


def add_data(
    titel: str, preis: float, marke: str, groesse: str, zustand: str, foto: str, today: date
) -> dict[str, Any]:
    try:
        condition = CONDITIONS.get(_clean(zustand, "Der Zustand").casefold() or "gut")
        if condition is None:
            raise ValueError(f"Zustand: {', '.join(sorted(set(CONDITIONS.values())))}.")
        values = (
            _clean(titel, "Der Titel", required=True), _clean(marke, "Die Marke"),
            _clean(groesse, "Die Größe"), condition, _cents(preis), _clean(foto, "Der Foto-Pfad"),
            today.isoformat(),
        )  # fmt: skip
    except ValueError as exc:
        return _fail(str(exc))
    with _db() as db:
        done = db.execute(
            "INSERT INTO artikel (titel, marke, groesse, zustand, cent, foto, seit) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            values,
        )
    return {
        "ok": True,
        "id": done.lastrowid,
        "erledigt": f"Im Bestand: {values[0]}, {condition}, {euros(values[4])}.",
    }


def update_data(artikel: str, stand: str, preis: float | None, today: date) -> dict[str, Any]:
    state = stand.strip().casefold()
    if state and state not in STATES:
        return _fail(f"Stand muss einer von {', '.join(STATES)} sein.")
    try:
        cents = None if preis is None else _cents(preis)
    except ValueError as exc:
        return _fail(str(exc))
    if not state and cents is None:
        return _fail("Sag, was sich ändert: Stand oder Preis.")
    with _db() as db:
        row = _find(db, artikel)
        if isinstance(row, dict):
            return row
        # Ein nachträglich korrigierter Preis verschiebt den Verkauf nicht in ein anderes Jahr.
        sold_before = row["stand"] == "verkauft" and state in ("", "verkauft")
        since = row["seit"] if sold_before else today.isoformat()
        db.execute(
            "UPDATE artikel SET stand = ?, cent = ?, seit = ? WHERE id = ?",
            (state or row["stand"], cents or row["cent"], since, row["id"]),
        )
    changed = [f"Stand {state}"] if state else []
    changed += [f"Preis {euros(cents)}"] if cents else []
    return {"ok": True, "erledigt": f"{row['titel']}: {', '.join(changed)}."}


def tasks_data(today: date) -> dict[str, Any]:
    """Was zu tun ist: hochladen, Preis senken. Dazu die Verkäufe des Jahres."""
    with _db() as db:
        rows = db.execute("SELECT * FROM artikel ORDER BY id").fetchall()
    waiting = [row["titel"] for row in rows if row["stand"] == "offen"]
    old = [
        row
        for row in rows
        if row["stand"] == "online" and date.fromisoformat(row["seit"]) <= today - LOWER_AFTER
    ]
    sold = [r for r in rows if r["stand"] == "verkauft" and r["seit"][:4] == str(today.year)]
    income = sum(row["cent"] for row in sold)
    todo: list[str] = []
    if waiting:
        todo.append(f"{len(waiting)} Artikel hochladen: {', '.join(waiting[:3])}")
    todo += [f"Preis senken: {row['titel']}, jetzt {euros(row['cent'])}" for row in old[:3]]
    result: dict[str, Any] = {
        "ok": True,
        "aufgaben": todo,
        "verkauft": len(sold),
        "einnahmen": euros(income),
    }
    if len(sold) >= REPORT_SALES - 5 or income >= (REPORT_EUROS - 300) * 100:
        result["hinweis"] = (
            f"Ab {REPORT_SALES} Verkäufen oder {REPORT_EUROS} Euro im Jahr meldet die Plattform "
            "die Verkäufe ans Finanzamt."
        )
    return result


def _reduced(cents: int, factor: float) -> int:
    """Auf halbe Euro gerundet, mindestens 1 Euro, nie über dem Preis selbst."""
    return min(cents, max(100, round(cents * factor / 50) * 50))


def listing_text(row: sqlite3.Row) -> str:
    """Inserat nur aus dem, was im Bestand steht: nichts dazuerfunden."""
    title = " ".join(p for p in (row["marke"], row["titel"], row["groesse"]) if p)
    words = [w for w in re.findall(r"\w+", f"{row['marke']} {row['titel']}".casefold()) if w]
    facts = [f"Marke: {row['marke']}" if row["marke"] else "", f"Zustand: {row['zustand']}"]
    facts.insert(1, f"Größe: {row['groesse']}" if row["groesse"] else "")
    lowest = _reduced(row["cent"], 0.8)
    return "\n".join(
        [
            f"Titel: {title}", "", "Beschreibung:",
            f"Ich verkaufe: {row['titel']}.", *(fact for fact in facts if fact),
            "[Hier ergänzen: Farbe, Maße, Mängel]",
            "Privatverkauf, keine Garantie oder Rücknahme.", "",
            "Suchbegriffe: " + " ".join(f"#{word}" for word in dict.fromkeys(words)), "",
            f"Preis: {euros(row['cent'])}", f"Nicht unter: {euros(lowest)}",
            f"Fotos: {row['foto'] or 'noch keine angegeben'}", "",
        ]
    )  # fmt: skip


def listing_data(artikel: str) -> dict[str, Any]:
    with _db() as db:
        row = _find(db, artikel)
    if isinstance(row, dict):
        return row
    _listings.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r"[^a-z0-9]+", "-", row["titel"].casefold()).strip("-")[:40] or "artikel"
    path = _listings / f"{row['id']:03d}-{slug}.txt"
    path.write_text(listing_text(row), encoding="utf-8")  # gehört dem Server, wird neu erzeugt
    return {
        "ok": True,
        "datei": str(path),
        "text": listing_text(row),
        "erledigt": f"Das Inserat für {row['titel']} liegt bereit. Hochladen machst du selbst.",
    }


def reply_data(artikel: str, anlass: str) -> dict[str, Any]:
    with _db() as db:
        row = _find(db, artikel)
    if isinstance(row, dict):
        return row
    price = euros(row["cent"])
    lower = euros(_reduced(row["cent"], 0.9))
    templates = {
        "verfuegbar": f"Hi, ja, {row['titel']} ist noch da. Der Preis ist {price}.",
        "preis": f"Hi, danke für dein Angebot. Für {lower} gehört es dir.",
        "versand": "Hi, ich verschicke es innerhalb von zwei Tagen nach dem Kauf.",
        "absage": "Hi, danke für dein Interesse, zu dem Preis gebe ich es nicht ab.",
    }
    text = templates.get(anlass.strip().casefold().replace("ü", "ue"))
    if text is None:
        return _fail(f"Anlass muss einer von {', '.join(templates)} sein.")
    return {"ok": True, "antwort": text, "hinweis": "Abschicken macht Master selbst."}


@mcp.tool()
def vinted_add(
    titel: str, preis: float, marke: str = "", groesse: str = "", zustand: str = "", foto: str = ""
) -> dict[str, Any]:
    """Nimmt einen Artikel in den Vinted-Bestand auf. preis in Euro; zustand: neu mit Etikett, neu,
    wie neu, sehr gut, gut oder zufriedenstellend; foto = Pfad zum Bild."""
    return add_data(titel, preis, marke, groesse, zustand, foto, date.today())


@mcp.tool()
def vinted_list(stand: str = "") -> dict[str, Any]:
    """Der Vinted-Bestand, optional nur mit einem Stand: offen, online oder verkauft."""
    if stand and stand not in STATES:
        return _fail(f"Stand muss einer von {', '.join(STATES)} sein.")
    with _db() as db:
        rows = db.execute("SELECT * FROM artikel ORDER BY id").fetchall()
    found = [_entry(row) for row in rows if not stand or row["stand"] == stand]
    result: dict[str, Any] = {"ok": True, "anzahl": len(found), "artikel": found[-MAX_LISTED:]}
    if len(found) > MAX_LISTED:
        result["hinweis"] = f"Nur die neuesten {MAX_LISTED} von {len(found)} gezeigt."
    return result


@mcp.tool()
def vinted_update(artikel: str, stand: str = "", preis: float | None = None) -> dict[str, Any]:
    """Ändert Stand (offen, online, verkauft) oder Preis. artikel = Nummer oder Teil des Titels;
    beim Verkauf ist preis der erzielte Preis."""
    return update_data(artikel, stand, preis, date.today())


@mcp.tool()
def vinted_aufgaben() -> dict[str, Any]:
    """Was beim Vinted-Verkauf ansteht: hochladen, Preis nach 14 Tagen senken, Verkäufe im Jahr."""
    return tasks_data(date.today())


@mcp.tool()
def vinted_inserat(artikel: str) -> dict[str, Any]:
    """Schreibt das Inserat (Titel, Beschreibung, Suchbegriffe, Preis) als Textdatei. Hochladen
    macht Master selbst."""
    return listing_data(artikel)


@mcp.tool()
def vinted_antwort(artikel: str, anlass: str) -> dict[str, Any]:
    """Antwortvorlage für Käufer. anlass: verfuegbar, preis, versand oder absage. Sendet nichts."""
    return reply_data(artikel, anlass)


def main() -> None:
    global _file, _listings
    parser = argparse.ArgumentParser(prog="mcp_servers.vinted")
    parser.add_argument("--datei", type=Path, default=DEFAULT_FILE, help="SQLite-Datei")
    parser.add_argument("--inserate", type=Path, default=DEFAULT_LISTINGS, help="Ordner der Texte")
    args = parser.parse_args()
    _file, _listings = args.datei.expanduser(), args.inserate.expanduser()
    mcp.run(transport="stdio")
