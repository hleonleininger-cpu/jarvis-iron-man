"""MCP-Server `system`: Systemmonitor mit Warnungen (M4.9, M4.10) und Umrechnungen (M4.13).

Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core. Kein Netz. Geschrieben
wird nur die eigene Datei mit der Nutzungszeit je App (nutzung.py).
"""

import platform
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from mcp.server.mcpserver import MCPServer

from mcp_servers.system.convert import convert
from mcp_servers.system.monitor import read_status, warnings_for
from mcp_servers.system.nutzung import Tracker

mcp = MCPServer("system", log_level="WARNING")

TZ = ZoneInfo("Europe/Berlin")
QUIET_SECONDS = 600.0  # eine Warnung kommt erst wieder, wenn sie 10 Minuten weg war
CHECK_SECONDS = 60.0  # der Core fragt alle 5 s (wegen der Timer); gemessen wird nur je Minute

_reported: dict[str, float] = {}  # Schlüssel der gemeldeten Warnung -> zuletzt gesehen
_next_id = 0
_last_check: float | None = None
tracker = Tracker(Path.home() / ".jarvis" / "nutzung.json")


def status_data() -> dict[str, Any]:
    try:
        status = read_status()
    except Exception as exc:  # exotische Systeme: ehrlich sagen statt raten
        return {"ok": False, "fehler": "Systemwerte nicht lesbar.", "grund": type(exc).__name__}
    hints: list[str] = []
    if status["akku"] is None:
        hints.append("Kein Akku gefunden (Desktop-PC) oder das System meldet ihn nicht.")
    if status["cpu_temperatur"] is None:
        hints.append("Die CPU-Temperatur meldet dieses System nicht: keine Daten.")
    system = {"Darwin": "Mac (macOS)", "Windows": "Windows-PC"}.get(
        platform.system(), platform.system()
    )
    note = (
        f"Diese Werte gelten nur für den Rechner, auf dem dieser Core läuft: {system}. "
        "Fragt der Nutzer nach einem anderen Rechner, sagen, dass dessen Werte hier nicht "
        "vorliegen."
    )
    return {
        "ok": True,
        "geraet": system,
        "gilt_fuer": note,
        **status,
        **({"hinweise": hints} if hints else {}),
    }


def convert_data(wert: float, von: str, nach: str) -> dict[str, Any]:
    try:
        result = convert(wert, von, nach)
    except ValueError as exc:
        return {"ok": False, "fehler": str(exc), "grund": "invalid_input"}
    return {"ok": True, "ergebnis": result, "text": f"{wert:g} {von} = {result:g} {nach}"}


def take_warnings_data(
    status: Callable[[], dict[str, Any]] | None = None, now: float | None = None
) -> dict[str, Any]:
    """Neue Warnungen im Format der Erinnerungen (ADR-013), damit der Core sie wie Timer an HUD
    und Stimme verteilt (M4.10). Jede Warnung kommt einmal; erst wenn sie QUIET_SECONDS lang
    nicht mehr bestand, darf sie wieder kommen (kein Flattern bei RAM um 90 %)."""
    global _next_id, _last_check
    moment = time.monotonic() if now is None else now
    if _last_check is not None and moment - _last_check < CHECK_SECONDS:
        return {"ok": True, "erinnerungen": []}
    _last_check = moment
    try:
        current = warnings_for((status or (lambda: read_status(cpu_interval=None)))())
    except Exception:
        return {"ok": True, "erinnerungen": []}  # Werte nicht lesbar: nichts melden
    fresh: list[dict[str, Any]] = []
    stamp = datetime.now(TZ).strftime("%Y-%m-%dT%H:%M")
    for warning in current:
        if warning.key not in _reported:
            _next_id += 1
            fresh.append({"id": _next_id, "text": f"Warnung: {warning.text}", "zeitpunkt": stamp})
        _reported[warning.key] = moment
    for key, seen in list(_reported.items()):
        if moment - seen > QUIET_SECONDS:
            del _reported[key]
    return {"ok": True, "erinnerungen": fresh}


@mcp.tool()
def system_status() -> dict[str, Any]:
    """Zustand NUR des Rechners, auf dem dieser Core läuft (Feld `geraet`; nie für einen anderen
    Rechner ausgeben): CPU-Last, CPU-Temperatur, Arbeitsspeicher (RAM), Akku,
    Festplatten (freier Speicher) und Netz. `warnungen` nennt, was kritisch ist (Speicher fast
    voll, RAM knapp, Akku leer, CPU heiß). Fehlende Werte sind None: dann sagen, dass es keine
    Daten gibt, nichts schätzen."""
    return status_data()


@mcp.tool()
def convert_units(wert: float, von: str, nach: str) -> dict[str, Any]:
    """Rechnet Einheiten exakt um, z. B. wert=5, von='Meilen', nach='km'. Kennt Länge, Gewicht,
    Volumen, Fläche, Geschwindigkeit, Zeit, Datenmengen und Temperatur (°C, °F, K). Immer dieses
    Werkzeug nutzen statt selbst zu rechnen. Keine Währungen."""
    return convert_data(wert, von, nach)


@mcp.tool()
def take_warnings(nur_timer: bool = False) -> dict[str, Any]:
    """Interne Abfrage für den Core (nicht fürs Modell): neue Systemwarnungen. `nur_timer` wird
    ignoriert: Warnungen kommen in jedem Modus sofort (M4.10, M6.8)."""
    del nur_timer
    tracker.sample()  # der Core fragt alle 5 s: dabei die Nutzungszeit mitzählen
    return take_warnings_data()


@mcp.tool()
def app_usage(zeitraum: str = "heute") -> dict[str, Any]:
    """Wie lange Master welches Programm auf DIESEM Rechner benutzt hat: zeitraum "heute",
    "gestern" oder "woche". Antwort in Minuten je App. Gezählt wird nur, während JARVIS läuft."""
    return tracker.usage(zeitraum)


def main() -> None:
    mcp.run(transport="stdio")
