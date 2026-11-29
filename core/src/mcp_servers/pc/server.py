"""MCP-Server `pc`: bedient den Windows-PC (M4.1, M4.2, M4.4, M4.11).

Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core. Kein Netz.
Regeln (docs/PLAN-M4.md, Abschnitt 3):
- Apps nur aus der Liste in jarvis.toml (`--app NAME=ZIEL[|PROZESS.exe]`), nie ein frei genannter
  Befehl. Schließen und Abschießen gehen nur für Apps dieser Liste.
- Riskantes hat ein Vorschau-Werkzeug; die Rückfrage holt der Core (Policy), nicht dieser Server.
- Herunterfahren und Neustart laufen immer mit Frist (Standard 60 s) und lassen sich mit
  `cancel_shutdown` (oder `shutdown /a`) abbrechen.
- Ins Audit kommt wie immer nur der Werkzeugname; Fenstertitel liest dieser Server nicht.
"""

import argparse
import contextlib
from dataclasses import dataclass
from pathlib import PureWindowsPath
from typing import Any, get_args

from mcp.server.mcpserver import MCPServer

from mcp_servers.pc.adapter import OsAdapter, PcError, Position, Power, Volume, default_adapter

MAX_APPS = 50
MAX_CLIPBOARD = 10_000
MIN_SHUTDOWN_SECONDS, MAX_SHUTDOWN_SECONDS = 30, 3600
DEFAULT_SHUTDOWN_SECONDS = 60
MAX_VOLUME_STEPS = 25  # je Schritt 2 %: höchstens halbe Lautstärke auf einmal

mcp = MCPServer("pc", log_level="WARNING")


@dataclass(frozen=True)
class App:
    name: str
    target: str  # Programm, Verknüpfung oder shell:-Adresse
    exe: str | None  # Prozessname fürs Schließen; None = nicht schließbar


_apps: dict[str, App] = {}
_adapter: OsAdapter | None = None


def adapter() -> OsAdapter:
    """Wird in Tests ersetzt; im Betrieb von main() gesetzt."""
    global _adapter
    if _adapter is None:
        _adapter = default_adapter()
    return _adapter


def parse_app(spec: str) -> App:
    """'Editor=notepad.exe' oder 'Spotify=C:/.../Spotify.lnk|Spotify.exe' -> App."""
    name, sep, rest = spec.partition("=")
    target, _, exe = rest.partition("|")
    name, target, exe = name.strip(), target.strip(), exe.strip()
    if not sep or not name or not target:
        raise ValueError(f"App-Eintrag '{spec}' ist ungültig. Erwartet NAME=ZIEL[|PROZESS.exe].")
    if not exe and target.casefold().endswith(".exe"):
        exe = PureWindowsPath(target).name
    return App(name, target, exe or None)


def configure(specs: list[str]) -> None:
    _apps.clear()
    for spec in specs[:MAX_APPS]:
        app = parse_app(spec)
        _apps[app.name.casefold()] = app


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _find(name: str) -> App | dict[str, Any]:
    app = _apps.get(name.strip().casefold())
    if app is None:
        known = ", ".join(a.name for a in _apps.values()) or "keine (in jarvis.toml eintragen)"
        return _fail(f"'{name}' steht nicht in der App-Liste. Erlaubt: {known}.", "not_allowed")
    return app


def _closable(name: str) -> App | dict[str, Any]:
    found = _find(name)
    if isinstance(found, dict):
        return found
    if found.exe is None:
        return _fail(
            f"Für '{found.name}' ist kein Prozessname eingetragen (NAME=ZIEL|PROZESS.exe).",
            "not_configured",
        )
    return found


def _os(action: str, call: Any) -> dict[str, Any]:
    try:
        result = call()
    except PcError as exc:
        return _fail(str(exc), "os_error")
    return {
        "ok": True,
        "erledigt": action,
        **({"anzahl": result} if isinstance(result, int) else {}),
    }


# ------------------------------------------------------------------------- Apps (M4.2)
def list_apps_data() -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for app in _apps.values():
        entry: dict[str, Any] = {"name": app.name}
        if app.exe:
            with contextlib.suppress(PcError):  # anderes System: dann ohne Angabe
                entry["laeuft"] = adapter().running(app.exe) > 0
        entries.append(entry)
    return {"ok": True, "apps": entries}


def open_app_data(name: str) -> dict[str, Any]:
    found = _find(name)
    if isinstance(found, dict):
        return found
    return _os(f"{found.name} wird geöffnet.", lambda: adapter().launch(found.target))


def preview_close_data(name: str) -> dict[str, Any]:
    found = _closable(name)
    if isinstance(found, dict):
        return found
    return {
        "ok": True,
        "vorschau": f"{found.name} schließen (wie ein Klick auf X; ungespeicherte Arbeit fragt).",
        "frage": "Schließen?",
    }


def close_app_data(name: str) -> dict[str, Any]:
    found = _closable(name)
    if isinstance(found, dict):
        return found
    exe = found.exe or ""
    result = _os(f"{found.name}: Fenster gebeten, sich zu schließen.", lambda: adapter().close(exe))
    if result.get("anzahl") == 0:
        return _fail(f"{found.name} hat gerade kein offenes Fenster.", "not_running")
    return result


def preview_kill_data(name: str) -> dict[str, Any]:
    found = _closable(name)
    if isinstance(found, dict):
        return found
    return {
        "ok": True,
        "vorschau": f"{found.name} SOFORT beenden. Ungespeicherte Arbeit geht verloren.",
        "frage": "Hart beenden?",
    }


def kill_app_data(name: str) -> dict[str, Any]:
    found = _closable(name)
    if isinstance(found, dict):
        return found
    exe = found.exe or ""
    result = _os(f"{found.name} beendet.", lambda: adapter().kill(exe))
    if result.get("anzahl") == 0:
        return _fail(f"{found.name} läuft gerade nicht.", "not_running")
    return result


# --------------------------------------------------- Fenster, Ton, Bild, Ablage (M4.4)
def arrange_data(position: str) -> dict[str, Any]:
    if position not in get_args(Position.__value__):
        return _fail(
            f"Unbekannte Position '{position}'. Erlaubt: {', '.join(get_args(Position.__value__))}."
        )
    chosen: Position = position  # pyright: ignore[reportAssignmentType]
    return _os(f"Fenster: {position}.", lambda: adapter().arrange(chosen))


def volume_data(aktion: str, schritte: int = 5) -> dict[str, Any]:
    if aktion not in get_args(Volume.__value__):
        return _fail("aktion muss 'lauter', 'leiser' oder 'stumm' sein.")
    if not 1 <= schritte <= MAX_VOLUME_STEPS:
        return _fail(f"schritte muss zwischen 1 und {MAX_VOLUME_STEPS} liegen.")
    chosen: Volume = aktion  # pyright: ignore[reportAssignmentType]
    done = "Ton umgeschaltet (stumm/an)." if aktion == "stumm" else f"{schritte} Stufen {aktion}."
    return _os(done, lambda: adapter().volume(chosen, schritte))


def brightness_data(prozent: int) -> dict[str, Any]:
    if not 0 <= prozent <= 100:
        return _fail("prozent muss zwischen 0 und 100 liegen.")
    return _os(f"Helligkeit {prozent} %.", lambda: adapter().brightness(prozent))


def clipboard_data(text: str) -> dict[str, Any]:
    if not text:
        return _fail("Der Text ist leer.")
    if len(text) > MAX_CLIPBOARD:
        return _fail(f"Höchstens {MAX_CLIPBOARD} Zeichen.")
    return _os("Text liegt in der Zwischenablage.", lambda: adapter().set_clipboard(text))


# ------------------------------------------------------------- Sperren, Energie (M4.11)
def lock_data() -> dict[str, Any]:
    return _os("PC gesperrt.", lambda: adapter().lock())


def preview_sleep_data() -> dict[str, Any]:
    return {"ok": True, "vorschau": "PC in den Energiesparmodus schicken.", "frage": "Jetzt?"}


def sleep_data() -> dict[str, Any]:
    return _os("Energiesparmodus.", lambda: adapter().power("ruhezustand", 0))


def _shutdown_args(neustart: bool, sekunden: int) -> tuple[Power, str] | dict[str, Any]:
    if not MIN_SHUTDOWN_SECONDS <= sekunden <= MAX_SHUTDOWN_SECONDS:
        return _fail(
            f"Die Frist muss zwischen {MIN_SHUTDOWN_SECONDS} und {MAX_SHUTDOWN_SECONDS} Sekunden "
            "liegen (Zeit zum Abbrechen)."
        )
    return ("neustart", "neu starten") if neustart else ("herunterfahren", "herunterfahren")


def preview_shutdown_data(
    neustart: bool = False, sekunden: int = DEFAULT_SHUTDOWN_SECONDS
) -> dict[str, Any]:
    parsed = _shutdown_args(neustart, sekunden)
    if isinstance(parsed, dict):
        return parsed
    word = parsed[1]
    return {
        "ok": True,
        "vorschau": (
            f"PC in {sekunden} Sekunden {word}. Offene Programme werden geschlossen, "
            'ungespeicherte Arbeit kann verloren gehen. Abbrechen: "Herunterfahren abbrechen".'
        ),
        "frage": f"Wirklich {word}?",
    }


def shutdown_data(
    neustart: bool = False, sekunden: int = DEFAULT_SHUTDOWN_SECONDS
) -> dict[str, Any]:
    parsed = _shutdown_args(neustart, sekunden)
    if isinstance(parsed, dict):
        return parsed
    action, word = parsed
    done = f"PC wird in {sekunden} Sekunden {word}. Abbrechen mit cancel_shutdown."
    return _os(done, lambda: adapter().power(action, sekunden))


def cancel_shutdown_data() -> dict[str, Any]:
    return _os("Herunterfahren abgebrochen.", lambda: adapter().cancel_shutdown())


# ------------------------------------------------------------------------- Werkzeuge
@mcp.tool()
def list_apps() -> dict[str, Any]:
    """Apps, die JARVIS öffnen darf (Liste aus jarvis.toml), mit laeuft=true/false."""
    return list_apps_data()


@mcp.tool()
def open_app(name: str) -> dict[str, Any]:
    """Öffnet eine App aus der erlaubten Liste ("Öffne Spotify" -> name='Spotify')."""
    return open_app_data(name)


@mcp.tool()
def close_app(name: str) -> dict[str, Any]:
    """Schließt eine App sauber (wie das X; sie darf nach Speichern fragen). Direkt aufrufen:
    die Bestätigung holt das System selbst."""
    return close_app_data(name)


@mcp.tool()
def kill_app(name: str) -> dict[str, Any]:
    """Beendet eine hängende App SOFORT (ungespeicherte Arbeit geht verloren). Nur, wenn der
    Nutzer ausdrücklich 'abschießen' oder 'hart beenden' sagt; sonst close_app."""
    return kill_app_data(name)


@mcp.tool()
def arrange_window(position: str) -> dict[str, Any]:
    """Ordnet das Fenster im Vordergrund an: 'links', 'rechts' (Bildschirmhälfte), 'maximieren',
    'minimieren' oder 'wiederherstellen'."""
    return arrange_data(position)


@mcp.tool()
def set_volume(aktion: str, schritte: int = 5) -> dict[str, Any]:
    """Lautstärke über die Medientasten: aktion 'lauter', 'leiser' oder 'stumm' (schaltet um).
    Ein Schritt sind etwa 2 %, Standard 5 Schritte."""
    return volume_data(aktion, schritte)


@mcp.tool()
def set_brightness(prozent: int) -> dict[str, Any]:
    """Bildschirmhelligkeit 0 bis 100 (nur eingebaute Laptop-Bildschirme)."""
    return brightness_data(prozent)


@mcp.tool()
def set_clipboard(text: str) -> dict[str, Any]:
    """Legt Text in die Zwischenablage (zum Einfügen mit Strg+V)."""
    return clipboard_data(text)


@mcp.tool()
def lock_pc() -> dict[str, Any]:
    """Sperrt den PC (Anmeldebildschirm). Nichts geht verloren."""
    return lock_data()


@mcp.tool()
def sleep_pc() -> dict[str, Any]:
    """Schickt den PC in den Energiesparmodus. Direkt aufrufen: die Bestätigung holt das System."""
    return sleep_data()


@mcp.tool()
def shutdown_pc(neustart: bool = False, sekunden: int = DEFAULT_SHUTDOWN_SECONDS) -> dict[str, Any]:
    """Fährt den PC herunter (neustart=true: Neustart), mit Frist in Sekunden (Standard 60) zum
    Abbrechen. Direkt aufrufen: die Bestätigung holt das System."""
    return shutdown_data(neustart, sekunden)


@mcp.tool()
def cancel_shutdown() -> dict[str, Any]:
    """Bricht ein angekündigtes Herunterfahren oder einen Neustart ab."""
    return cancel_shutdown_data()


@mcp.tool()
def preview_close_app(name: str) -> dict[str, Any]:
    """Interne Vorschau für close_app (tut nichts)."""
    return preview_close_data(name)


@mcp.tool()
def preview_kill_app(name: str) -> dict[str, Any]:
    """Interne Vorschau für kill_app (tut nichts)."""
    return preview_kill_data(name)


@mcp.tool()
def preview_sleep_pc() -> dict[str, Any]:
    """Interne Vorschau für sleep_pc (tut nichts)."""
    return preview_sleep_data()


@mcp.tool()
def preview_shutdown_pc(
    neustart: bool = False, sekunden: int = DEFAULT_SHUTDOWN_SECONDS
) -> dict[str, Any]:
    """Interne Vorschau für shutdown_pc (tut nichts)."""
    return preview_shutdown_data(neustart, sekunden)


def main() -> None:
    parser = argparse.ArgumentParser(prog="mcp_servers.pc")
    parser.add_argument(
        "--app", action="append", default=[], help="erlaubte App: NAME=ZIEL[|PROZESS.exe]"
    )
    configure(parser.parse_args().app)
    mcp.run(transport="stdio")
