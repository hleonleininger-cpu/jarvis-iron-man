"""MCP-Server `apple`: Apple-Notizen, -Erinnerungen und -Kontakte lesen (M17.14, Teil Mac).

Läuft als eigener Prozess (stdio), importiert nichts aus jarvis_core und hat kein Netz.
- Nur lesen: Es gibt kein Werkzeug zum Anlegen, Ändern, Verschieben oder Löschen.
- Jede Antwort mit Inhalt trägt `privat: true`: Der Core gibt sie weder an ein
  Cloud-Modell noch an Telegram.
- Notizen sind Fremdinhalt (`fremdinhalt = true` in jarvis.toml).
- Ins Audit und ins Log kommen nie Titel oder Texte.
"""

import sys
from typing import Any

from mcp.server.mcpserver import MCPServer

from mcp_servers.apple import notes, organizer

MAX_RESULTS = 10
MAX_REMINDERS = 30
MAX_EXCERPT = 200
MAX_TEXT = 6000  # so viel Notiztext bekommt das Modell höchstens

mcp = MCPServer("apple", log_level="WARNING")


def _is_mac() -> bool:
    return sys.platform == "darwin"


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _unsupported() -> dict[str, Any]:
    return _fail("Die Apple-Apps gibt es nur auf dem Mac.", "unsupported")


def _hit(note: notes.Note) -> dict[str, str]:
    return {
        "id": note.id,
        "titel": note.title,
        "geaendert": note.changed,
        "auszug": " ".join(note.text.split())[:MAX_EXCERPT],
    }


def search_data(suche: str) -> dict[str, Any]:
    if not _is_mac():
        return _unsupported()
    words = suche.strip()
    if not words:
        return _fail("Wonach soll ich in den Notizen suchen?")
    try:
        found = notes.search(words, MAX_RESULTS)
    except notes.NotesError as exc:
        return _fail(str(exc), exc.reason)
    return {"ok": True, "privat": True, "treffer": [_hit(note) for note in found]}


def read_data(titel: str = "", id: str = "") -> dict[str, Any]:
    if not _is_mac():
        return _unsupported()
    title, note_id = titel.strip(), id.strip()
    if not title and not note_id:
        return _fail("Welche Notiz? Nenne den Titel oder die id aus der Suche.")
    try:
        found = notes.read(note_id, title)
    except notes.NotesError as exc:
        return _fail(str(exc), exc.reason)
    if not found:
        return _fail("Diese Notiz gibt es nicht (gesperrte lese ich nicht).", "not_found")
    exact = [note for note in found if note.title.casefold() == title.casefold()]
    if len(exact) == 1:
        found = exact
    if len(found) > 1:  # nicht raten
        return {"ok": True, "privat": True, "treffer": [_hit(note) for note in found]}
    note = found[0]
    return {
        "ok": True,
        "privat": True,
        "titel": note.title,
        "geaendert": note.changed,
        "text": note.text[:MAX_TEXT],
        "gekuerzt": len(note.text) > MAX_TEXT,
    }


def reminders_data(liste: str = "") -> dict[str, Any]:
    if not _is_mac():
        return _unsupported()
    try:
        rows = organizer.reminders(liste.strip(), MAX_REMINDERS)
    except notes.NotesError as exc:
        return _fail(str(exc), exc.reason)
    found = [{"titel": title, "faellig": due, "liste": name} for title, due, name in rows]
    return {"ok": True, "privat": True, "erinnerungen": found}


def contacts_data(suche: str) -> dict[str, Any]:
    if not _is_mac():
        return _unsupported()
    name = suche.strip()
    if not name:
        return _fail("Wen soll ich in den Kontakten suchen?")
    try:
        rows = organizer.contacts(name, MAX_RESULTS)
    except notes.NotesError as exc:
        return _fail(str(exc), exc.reason)
    found = [{"name": who, "telefon": phones, "mail": mails} for who, phones, mails in rows]
    return {"ok": True, "privat": True, "treffer": found}


@mcp.tool()
def search_apple_notes(suche: str) -> dict[str, Any]:
    """Durchsucht die Notizen-App des Macs (Apple-Notizen, nicht JARVIS' eigene Notizen) nach
    einem Wort im Titel oder Text. Liefert Titel, Datum, Auszug und id."""
    return search_data(suche)


@mcp.tool()
def read_apple_note(titel: str = "", id: str = "") -> dict[str, Any]:
    """Liest eine Notiz aus der Notizen-App des Macs, nach Titel oder nach der id aus der Suche.
    Passen mehrere, kommt die Liste zurück."""
    return read_data(titel, id)


@mcp.tool()
def list_apple_reminders(liste: str = "") -> dict[str, Any]:
    """Offene Erinnerungen aus der Erinnerungen-App des Macs (nicht JARVIS' eigene), auf Wunsch
    nur die einer Liste. Liefert Titel, Fälligkeit und Liste."""
    return reminders_data(liste)


@mcp.tool()
def search_apple_contacts(suche: str) -> dict[str, Any]:
    """Sucht eine Person in der Kontakte-App des Macs nach dem Namen. Liefert Name,
    Telefonnummern und Mailadressen."""
    return contacts_data(suche)


def main() -> None:
    mcp.run(transport="stdio")
