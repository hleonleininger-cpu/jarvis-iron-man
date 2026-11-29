"""MCP-Server `system`: Systemmonitor mit Warnungen (M4.9, M4.10) und Umrechnungen (M4.13).

Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core. Nur lesend, kein Netz.
"""

from typing import Any

from mcp.server.mcpserver import MCPServer

from mcp_servers.system.convert import convert
from mcp_servers.system.monitor import read_status

mcp = MCPServer("system", log_level="WARNING")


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
    return {"ok": True, **status, **({"hinweise": hints} if hints else {})}


def convert_data(wert: float, von: str, nach: str) -> dict[str, Any]:
    try:
        result = convert(wert, von, nach)
    except ValueError as exc:
        return {"ok": False, "fehler": str(exc), "grund": "invalid_input"}
    return {"ok": True, "ergebnis": result, "text": f"{wert:g} {von} = {result:g} {nach}"}


@mcp.tool()
def system_status() -> dict[str, Any]:
    """Zustand des Rechners jetzt: CPU-Last, CPU-Temperatur, Arbeitsspeicher (RAM), Akku,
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


def main() -> None:
    mcp.run(transport="stdio")
