"""Minimaler stdio-MCP-Server für Tests (kein Netz): get_weather mit festen Werten."""

import sys
from typing import Any

from mcp.server.mcpserver import MCPServer

mcp = MCPServer("fake")


@mcp.tool()
def get_weather(ort: str) -> dict[str, Any]:
    """Wetter (Attrappe)."""
    return {
        "ok": True,
        "ort": ort,
        "temperatur_c": 12.5,
        "zustand": "Nebel",
        "wind_kmh": 7.0,
        "vorhersage": [{"sonnenuntergang": "16:25"}],
    }


@mcp.tool()
def create_event(titel: str, start: str = "") -> dict[str, Any]:
    """Schreibt (Attrappe): hängt eine Zeile an die in argv[1] genannte Datei an."""
    if len(sys.argv) > 1:
        with open(sys.argv[1], "a", encoding="utf-8") as fh:
            fh.write(f"{titel}|{start}\n")
    return {"ok": True, "angelegt": f"Neuer Termin: {titel}"}


@mcp.tool()
def preview_create_event(titel: str, start: str = "") -> dict[str, Any]:
    """Vorschau (Attrappe), schreibt nichts."""
    return {"ok": True, "vorschau": f"Neuer Termin: {titel} ({start})", "frage": "Anlegen?"}


@mcp.tool()
def secret_admin() -> str:
    """Nicht in jarvis.toml deklariert -> darf nie angeboten werden."""
    return "geheim"


def _no_app(name: str) -> dict[str, Any] | None:
    if name == "Unbekannt":
        return {"ok": False, "grund": "not_found", "fehler": "Keine App mit diesem Namen."}
    if name == "Laden":
        return {"ok": False, "grund": "not_configured", "fehler": "Bitte selbst schließen."}
    return None


@mcp.tool()
def list_apps(suchbegriff: str = "") -> dict[str, Any]:
    """Apps auflisten (Attrappe). "privat": Ergebnis, das nie in die Cloud darf."""
    return {"ok": True, "apps": [], "anzahl": 0, "privat": suchbegriff == "privat"}


@mcp.tool()
def open_app(name: str) -> dict[str, Any]:
    """Öffnet (Attrappe): tut nichts."""
    return _no_app(name) or {"ok": True, "erledigt": f"{name} wird geöffnet."}


@mcp.tool()
def pc_auftrag(text: str) -> dict[str, Any]:
    """Auftrag an den PC (Attrappe): antwortet mit argv[2]."""
    del text
    return {"ok": True, "antwort": sys.argv[2] if len(sys.argv) > 2 else ""}


@mcp.tool()
def claude_task(projekt: str, auftrag: str) -> dict[str, Any]:
    """Bau-Auftrag (Attrappe): startet nichts."""
    del projekt, auftrag
    return {"ok": True, "auftrag_id": "ab12cd34", "zweig": "jarvis/ab12cd34"}


@mcp.tool()
def preview_claude_task(projekt: str, auftrag: str) -> dict[str, Any]:
    """Vorschau (Attrappe)."""
    return {"ok": True, "vorschau": f"{projekt}: {auftrag}", "frage": "Starten?"}


@mcp.tool()
def list_mails(
    ordner: str = "INBOX", nur_ungelesen: bool = True, limit: int = 10
) -> dict[str, Any]:
    """Zwei ungelesene Mails (Attrappe)."""
    del ordner, nur_ungelesen, limit
    head = {"von": "Lena", "betreff": "Geheimer Betreff"}
    return {"ok": True, "mails": [head, head]}


@mcp.tool()
def app_usage(zeitraum: str = "heute") -> dict[str, Any]:
    """Nutzungszeit (Attrappe)."""
    return {"ok": True, "zeitraum": zeitraum, "apps": [{"app": "Editor", "minuten": 12}]}


@mcp.tool()
def list_github_notifications() -> dict[str, Any]:
    """Eine GitHub-Meldung (Attrappe)."""
    row = {"repo": "master/jarvis", "titel": "Fix the parser", "art": "PullRequest"}
    return {"ok": True, "privat": True, "meldungen": [row]}


@mcp.tool()
def news_briefing(thema: str = "") -> dict[str, Any]:
    """Schlagzeilen (Attrappe)."""
    del thema
    heads = [{"titel": "Erste Meldung", "quelle": "Tagesschau"}]
    more = [{"titel": "Zweite Meldung", "quelle": "heise"}]
    return {"ok": True, "themen": {"Welt": heads, "Technik": more}}


@mcp.tool()
def look_at_camera(frage: str = "") -> dict[str, Any]:
    """Foto und Antwort (Attrappe): keine Kamera."""
    del frage
    return {"ok": True, "antwort": "Du hältst einen Stift.", "privat": True}


@mcp.tool()
def preview_look_at_camera(frage: str = "") -> dict[str, Any]:
    """Vorschau (Attrappe)."""
    del frage
    return {"ok": True, "vorschau": "Ein Foto aufnehmen", "frage": "Aufnehmen?"}


@mcp.tool()
def scan_document(
    titel: str = "", zusammenfassen: bool = False, bild_behalten: bool = False
) -> dict[str, Any]:
    """Blatt scannen (Attrappe): sagt nur, was gewünscht war."""
    del titel
    said = f"Gespeichert. kurz={zusammenfassen} bild={bild_behalten} Rechnung 84 Euro."
    return {"ok": True, "antwort": said, "privat": True, "fremdinhalt": True}


@mcp.tool()
def close_app(name: str) -> dict[str, Any]:
    """Schließt (Attrappe): hängt den Namen an die in argv[1] genannte Datei an."""
    if len(sys.argv) > 1:
        with open(sys.argv[1], "a", encoding="utf-8") as fh:
            fh.write(f"{name}\n")
    return _no_app(name) or {"ok": True, "erledigt": f"{name} wird geschlossen."}


@mcp.tool()
def preview_close_app(name: str) -> dict[str, Any]:
    """Vorschau (Attrappe), schließt nichts."""
    return _no_app(name) or {"ok": True, "vorschau": f"{name} schließen", "frage": "Schließen?"}


@mcp.tool()
def read_screen(bereich: str = "fenster", frage: str = "") -> dict[str, Any]:
    """Bildschirm lesen (Attrappe): kein Bildschirm."""
    del bereich, frage
    return {"ok": True, "bild": "Ein Kontoauszug.", "text": "Kontoauszug", "privat": False}


@mcp.tool()
def read_controls(fenster: str = "") -> dict[str, Any]:
    """Elemente eines Fensters (Attrappe)."""
    del fenster
    return {"ok": True, "fenster": "Kontoauszug", "elemente": ["1 Text Kontoauszug"]}


@mcp.tool()
def pilot_steps(fenster: str, schritte: list[dict[str, Any]]) -> dict[str, Any]:
    """Pilot (Attrappe): bedient nichts, meldet aber eine neue Ansicht."""
    del fenster, schritte
    view = {"fenster": "Kontoauszug", "neu": ["1 Text Kontoauszug"], "verschwunden": 0}
    return {"ok": True, "erledigt": "1 Schritte ausgeführt.", "erledigte_schritte": 1, **view}


@mcp.tool()
def run_steps(fenster: str, schritte: list[dict[str, Any]]) -> dict[str, Any]:
    """Schritte mit Ja (Attrappe): bedient nichts."""
    del fenster, schritte
    return {"ok": True, "erledigt": "1 Schritte ausgeführt."}


@mcp.tool()
def preview_run_steps(fenster: str, schritte: list[dict[str, Any]]) -> dict[str, Any]:
    """Vorschau (Attrappe): nennt den ganzen Fenstertitel wie der echte Server."""
    del schritte
    return {
        "ok": True,
        "vorschau": f"Im Fenster Kontoauszug - {fenster}: klicken",
        "vorschau_fern": f"Im Fenster {fenster}: klicken",
        "frage": "Ausführen?",
    }


@mcp.tool()
def list_flows() -> dict[str, Any]:
    """Vorgemachte Abläufe (Attrappe)."""
    return {"ok": True, "ablaeufe": [{"name": "Ablauf eins", "fenster": "Kontoauszug"}]}


@mcp.tool()
def run_windows_command(befehl: str, erklaerung: str = "") -> dict[str, Any]:
    """Freier Befehl (Attrappe): führt nichts aus."""
    del befehl, erklaerung
    return {"ok": True, "ausgabe": "Zwischenablage: Kontoauszug"}


@mcp.tool()
def run_mac_command(befehl: str, erklaerung: str = "") -> dict[str, Any]:
    """Freier Befehl (Attrappe): führt nichts aus."""
    return run_windows_command(befehl, erklaerung)


def _note(line: str) -> None:
    if len(sys.argv) > 1:
        with open(sys.argv[1], "a", encoding="utf-8") as fh:
            fh.write(f"{line}\n")


@mcp.tool()
def shutdown_pc(neustart: bool = False) -> dict[str, Any]:
    """Fährt herunter (Attrappe): schreibt nur mit."""
    _note("neustart" if neustart else "herunterfahren")
    return {"ok": True, "erledigt": "Text für das Modell."}


@mcp.tool()
def preview_shutdown_pc(neustart: bool = False) -> dict[str, Any]:
    """Vorschau (Attrappe)."""
    word = "neu starten" if neustart else "herunterfahren"
    return {"ok": True, "vorschau": f"PC {word}", "frage": "Wirklich?"}


@mcp.tool()
def cancel_shutdown() -> dict[str, Any]:
    """Bricht ab (Attrappe): schreibt nur mit."""
    _note("abgebrochen")
    return {"ok": True, "erledigt": "Herunterfahren abgebrochen."}


if __name__ == "__main__":
    mcp.run(transport="stdio")
