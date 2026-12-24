"""MCP-Server `pc`: bedient den Windows-PC (M4.1, M4.2, M4.4, M4.11).

Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core. Kein Netz.
Regeln (docs/PLAN-M4.md, Abschnitt 3):
- Apps aus dem Startmenü (Masters Entscheidung 29.11., PLAN-M4 Abschnitt 7, Punkt 3) und aus der
  Liste in jarvis.toml (`--app NAME=ZIEL[|PROZESS.exe]`, geht vor). Das Modell nennt nur einen
  Namen, nie einen Befehl oder Argumente. Das Ziel wird erst beim Start aufgelöst, und die
  Sperrliste prüft das aufgelöste Ziel, nicht den Namen (BLOCKED_PROGRAMS, `--gesperrt`).
- Riskantes hat ein Vorschau-Werkzeug; die Rückfrage holt der Core (Policy), nicht dieser Server.
- Herunterfahren und Neustart laufen immer mit Frist (Standard 60 s) und lassen sich mit
  `cancel_shutdown` (oder `shutdown /a`) abbrechen.
- Wecken legt genau eine Aufgabe `\\JARVIS\\Wecken` im Aufgabenplaner an, die sich beim Ausführen
  selbst löscht; `cancel_wake` löscht sie früher.
- Ins Audit kommt wie immer nur der Werkzeugname; Fenstertitel liest dieser Server nicht.
"""

import argparse
import contextlib
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path, PureWindowsPath
from typing import Any, get_args

from mcp.server.mcpserver import MCPServer

from mcp_servers.pc import freecmd, macextras, pflege
from mcp_servers.pc.adapter import (
    Media,
    OsAdapter,
    PcError,
    Position,
    Power,
    StartEntry,
    Volume,
    default_adapter,
)
from mcp_servers.pc.mac import PROTECTED as MAC_PROTECTED
from mcp_servers.pc.mac import MacAdapter

MAX_APPS = 50
MAX_LISTED = 40  # so viele Namen zeigt list_apps höchstens
MAX_CHOICES = 6  # so viele Treffer nennt die Rückfrage "Welche meinst du?"
# Programme, die Befehle ausführen oder das System umbauen: nie starten, egal wie die Verknüpfung
# heißt (verglichen mit dem Programmnamen ohne Endung).
BLOCKED_PROGRAMS = frozenset(
    {
        "powershell", "powershell_ise", "pwsh", "cmd", "wscript", "cscript", "mshta", "rundll32",
        "regsvr32", "msiexec", "reg", "regedit", "regedt32", "schtasks", "taskschd", "mmc",
        "wt", "windowsterminal", "bash", "wsl", "conhost", "certutil", "bitsadmin", "msbuild",
        "installutil", "control", "gpedit",
    }
)  # fmt: skip
# Ziele mit diesen Endungen sind Skripte oder Systemwerkzeuge, keine Apps.
BLOCKED_SUFFIXES = (
    ".bat", ".cmd", ".ps1", ".vbs", ".vbe", ".js", ".jse", ".wsf", ".wsh", ".hta", ".msi", ".msc",
    ".reg", ".scr", ".com", ".cpl", ".lnk",
)  # fmt: skip
BLOCKED_STORE_APPS = ("microsoft.windowsterminal", "microsoft.powershell")
HIDDEN_WORDS = ("uninstall", "deinstall", "entfernen")  # Deinstallations-Verknüpfungen
MAX_CLIPBOARD = 10_000
MIN_SHUTDOWN_SECONDS, MAX_SHUTDOWN_SECONDS = 30, 3600
DEFAULT_SHUTDOWN_SECONDS = 60
MIN_WAKE_MINUTES, MAX_WAKE_DAYS = 2, 7
MAX_VOLUME_STEPS = 25  # je Schritt 2 %: höchstens halbe Lautstärke auf einmal

mcp = MCPServer("pc", log_level="WARNING")


@dataclass(frozen=True)
class App:
    name: str
    target: str  # Programm, Verknüpfung oder shell:-Adresse
    exe: str | None  # Prozessname fürs Schließen; None = nicht schließbar


_apps: dict[str, App] = {}
_blocked: set[str] = set()  # eigene Sperren aus `--gesperrt` (Name oder Programm)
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


def configure(specs: list[str], blocked: list[str] | None = None) -> None:
    _apps.clear()
    for spec in specs[:MAX_APPS]:
        app = parse_app(spec)
        _apps[_key(app.name)] = app
    _blocked.clear()
    _blocked.update(_stem(b) for b in blocked or [] if b.strip())


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


# Nie beenden: die Windows-Oberfläche (explorer.exe trägt Taskleiste und Desktop) und JARVIS selbst.
WINDOWS_PROTECTED = frozenset(
    {"explorer.exe", "jarvis-hud.exe", "ollama.exe", "ollama app.exe", "python.exe", "pythonw.exe"}
)
# Deutsche Namen von Windows-Apps, deren Programm anders heißt.
STORE_PROGRAMS = {"editor": "notepad.exe", "paint": "mspaint.exe"}
# Kurzformen, die man sagt, aber in keinem Programmnamen stehen.
ALIASES = {"vs code": "visual studio code"}


def _key(name: str) -> str:
    """Vergleichsform eines App-Namens: "Schach-Coach" und "Schach Coach" sind dasselbe."""
    key = " ".join(name.casefold().replace("-", " ").split())
    return ALIASES.get(key, key)


def _stem(value: str) -> str:
    """'C:\\Windows\\System32\\cmd.exe' -> 'cmd'; 'Spotify' -> 'spotify'."""
    name = PureWindowsPath(value.strip()).name.casefold()
    return name.removesuffix(".exe")


def blocked_reason(entry: StartEntry) -> str | None:
    """Warum ein Startmenü-Eintrag nicht starten darf, oder None. Geprüft wird das Ziel."""
    resolved = entry.resolved.strip().casefold()
    if entry.target.casefold().startswith("shell:appsfolder"):
        if resolved.startswith(BLOCKED_STORE_APPS) or _stem(entry.name) in _blocked:
            return "Diese App öffnet eine Befehlszeile und ist gesperrt."
        return None
    if resolved.endswith(BLOCKED_SUFFIXES):
        return "Das Ziel ist ein Skript oder Systemwerkzeug, keine App."
    if _stem(resolved) in BLOCKED_PROGRAMS or _stem(resolved) in _blocked:
        return f"'{PureWindowsPath(entry.resolved).name}' ist gesperrt (führt Befehle aus)."
    if _stem(entry.name) in _blocked:
        return "Diese App ist in jarvis.toml gesperrt."
    return None


def _start_menu() -> list[StartEntry]:
    """Startmenü ohne Deinstallations-Einträge, je Name nur einmal. Anderes System: leer."""
    try:
        entries = adapter().start_menu()
    except PcError:
        return []
    seen: dict[str, StartEntry] = {}
    for entry in entries:
        key = entry.name.strip().casefold()
        if key and key not in seen and not any(word in key for word in HIDDEN_WORDS):
            seen[key] = entry
    return list(seen.values())


def _matches(query: str, entries: list[StartEntry]) -> list[StartEntry]:
    """Erst genau gleicher Name, sonst alle Namen, die jedes Wort der Anfrage enthalten."""
    wanted = _key(query)
    exact = [e for e in entries if _key(e.name) == wanted]
    if exact:
        return exact
    words = wanted.split()
    return [e for e in entries if words and all(w in _key(e.name) for w in words)]


def _program_of(entry: StartEntry) -> str | None:
    resolved = entry.resolved.casefold()
    if resolved.endswith(".app"):  # Mac: der Prozessname der App ist ihr Dateiname ohne .app
        return Path(entry.resolved).stem
    return PureWindowsPath(entry.resolved).name if resolved.endswith(".exe") else None


def _installed(name: str) -> App | None:
    """Genau eine erlaubte installierte App dieses Namens, deren Programm bekannt ist."""
    found = [e for e in _matches(name, _start_menu()) if blocked_reason(e) is None]
    if len(found) == 1 and (exe := _program_of(found[0])) is not None:
        return App(found[0].name, found[0].target, exe)
    return None


def _find(name: str) -> App | dict[str, Any]:
    # "Disziplin-App" und "die Spotify App" meinen "Disziplin" und "Spotify".
    stripped = name.strip()
    if stripped.casefold().endswith(("-app", " app")):
        name = stripped[:-4].strip()
    app = _apps.get(_key(name))
    if app is not None:
        return app
    if not name.strip():
        return _fail("Kein App-Name angegeben.")
    found = _matches(name, _start_menu())
    if not found:
        return _fail(f"'{name}' gibt es weder im Startmenü noch in der App-Liste.", "not_found")
    if len(found) > 1:
        names = [e.name for e in found[:MAX_CHOICES]]
        more = " und weitere" if len(found) > MAX_CHOICES else ""
        return {
            **_fail(f"Mehrere Apps passen: {', '.join(names)}{more}. Welche?", "ambiguous"),
            "treffer": names,
        }
    entry = found[0]
    reason = blocked_reason(entry)
    if reason is not None:
        return _fail(reason, "not_allowed")
    return App(entry.name, entry.target, _program_of(entry))


def _running_program(name: str) -> str | None:
    """Store-Apps nennen kein Programm. Läuft eines, das genau so heißt, ist es gemeint."""
    exe = STORE_PROGRAMS.get(_key(name), f"{name}.exe")
    if _stem(exe) in _blocked or _stem(exe) in BLOCKED_PROGRAMS:
        return None
    with contextlib.suppress(PcError):
        return exe if adapter().running(exe) else None
    return None


def _closable(name: str, by_name: bool = False) -> App | dict[str, Any]:
    found = _find(name)
    if isinstance(found, dict):
        return found
    if found.exe is None and by_name:  # Store-App oder Web-Adresse in jarvis.toml
        program = _running_program(found.name)
        found = (
            App(found.name, found.target, program) if program else _installed(found.name) or found
        )
    if found.exe is None:
        return _fail(
            f"Für '{found.name}' ist kein Programmname bekannt (Store-App oder ohne Angabe in "
            "jarvis.toml, NAME=ZIEL|PROZESS.exe). Bitte selbst schließen.",
            "not_configured",
        )
    if (
        found.exe.casefold() in MAC_PROTECTED | WINDOWS_PROTECTED
    ):  # schon vor der Rückfrage ablehnen
        return _fail(
            "Diese App beendet JARVIS nicht (System oder eigene Oberfläche).", "not_allowed"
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
def list_apps_data(suchbegriff: str = "") -> dict[str, Any]:
    """Eigene Liste (mit laeuft) und Startmenü, gefiltert nach suchbegriff, höchstens
    MAX_LISTED Namen."""
    wanted = suchbegriff.strip().casefold()
    entries: list[dict[str, Any]] = []
    for app in _apps.values():
        if wanted and wanted not in app.name.casefold():
            continue
        entry: dict[str, Any] = {"name": app.name}
        if app.exe:
            with contextlib.suppress(PcError):  # anderes System: dann ohne Angabe
                entry["laeuft"] = adapter().running(app.exe) > 0
        entries.append(entry)
    menu = [e for e in _start_menu() if _key(e.name) not in _apps]
    if wanted:
        menu = _matches(suchbegriff, menu)
    allowed = sorted((e.name for e in menu if blocked_reason(e) is None), key=str.casefold)
    entries.extend({"name": name} for name in allowed)
    total = len(entries)
    return {"ok": True, "apps": entries[:MAX_LISTED], "anzahl": total}


def open_app_data(name: str) -> dict[str, Any]:
    found = _find(name)
    if isinstance(found, dict):
        return found
    result = _os(f"{found.name} wird geöffnet.", lambda: adapter().launch(found.target))
    current = adapter()
    if result.get("ok") is True and isinstance(current, MacAdapter):
        try:
            current.place_beside(found.target)
        except PcError:
            result["erledigt"] += (
                " Zum Daneben-Legen fehlt am Mac die Freigabe unter Bedienungshilfen."
            )
    return result


def preview_close_data(name: str) -> dict[str, Any]:
    found = _closable(name, by_name=True)
    if isinstance(found, dict):
        return found
    return {
        "ok": True,
        "vorschau": f"{found.name} schließen (wie ein Klick auf X; ungespeicherte Arbeit fragt).",
        "frage": "Schließen?",
    }


def close_app_data(name: str) -> dict[str, Any]:
    found = _closable(name, by_name=True)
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


# ------------------------------------------------------------- freie Befehle am Mac (M15.5)
def preview_command_data(befehl: str, erklaerung: str) -> dict[str, Any]:
    reason = freecmd.check(befehl)
    if reason is not None:
        return _fail(reason, "blocked")
    return {
        "ok": True,
        "vorschau": freecmd.preview(befehl, erklaerung),
        "frage": "Diesen Befehl am Mac ausführen?",
    }


def run_command_data(befehl: str, erklaerung: str) -> dict[str, Any]:
    return freecmd.execute(befehl)  # Sperrfilter und Mac-Prüfung stecken in execute()


def preview_windows_command_data(befehl: str, erklaerung: str) -> dict[str, Any]:
    reason = freecmd.check_windows(befehl)
    if reason is not None:
        return _fail(reason, "blocked")
    return {
        "ok": True,
        "vorschau": freecmd.preview(befehl, erklaerung),
        "frage": "Diesen Befehl am PC ausführen?",
    }


# --------------------------------------------------- Fenster, Ton, Bild, Ablage (M4.4)
def arrange_data(position: str) -> dict[str, Any]:
    if position not in get_args(Position.__value__):
        return _fail(
            f"Unbekannte Position '{position}'. Erlaubt: {', '.join(get_args(Position.__value__))}."
        )
    chosen: Position = position  # pyright: ignore[reportAssignmentType]
    return _os(f"Fenster: {position}.", lambda: adapter().arrange(chosen))


def volume_data(aktion: str = "", schritte: int = 5, prozent: int | None = None) -> dict[str, Any]:
    if prozent is not None:  # genaue Lautstärke (M4.4, pycaw)
        if not 0 <= prozent <= 100:
            return _fail("prozent muss zwischen 0 und 100 liegen.")
        return _os(f"Lautstärke {prozent} %.", lambda: adapter().set_volume_percent(prozent))
    if aktion not in get_args(Volume.__value__):
        return _fail("aktion muss 'lauter', 'leiser', 'an', 'aus' oder 'stumm' sein.")
    if not 1 <= schritte <= MAX_VOLUME_STEPS:
        return _fail(f"schritte muss zwischen 1 und {MAX_VOLUME_STEPS} liegen.")
    chosen: Volume = aktion  # pyright: ignore[reportAssignmentType]
    fixed = {"stumm": "Ton umgeschaltet (stumm/an).", "an": "Ton ist an.", "aus": "Ton ist aus."}
    done = fixed.get(aktion, f"{schritte} Stufen {aktion}.")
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


# ------------------------------------------------------------------ Wecken (M4.11)
def parse_wake(uhrzeit: str, now: datetime) -> datetime | dict[str, Any]:
    """'07:30' (nächstes Mal diese Uhrzeit) oder '2026-12-01 07:30'. Mindestens 2 Minuten in der
    Zukunft, höchstens 7 Tage."""
    text = uhrzeit.strip().replace("T", " ").replace(".", ":")
    when: datetime | None = None
    for pattern in ("%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            parsed = datetime.strptime(text, pattern)
        except ValueError:
            continue
        if pattern == "%H:%M":
            when = now.replace(hour=parsed.hour, minute=parsed.minute, second=0, microsecond=0)
            if when <= now:
                when += timedelta(days=1)
        else:
            when = parsed.replace(second=0, microsecond=0)
        break
    if when is None:
        return _fail("uhrzeit als 'HH:MM' oder 'JJJJ-MM-TT HH:MM' angeben.")
    if when < now + timedelta(minutes=MIN_WAKE_MINUTES):
        return _fail(
            f"Die Weckzeit muss mindestens {MIN_WAKE_MINUTES} Minuten in der Zukunft liegen."
        )
    if when > now + timedelta(days=MAX_WAKE_DAYS):
        return _fail(f"Wecken geht höchstens {MAX_WAKE_DAYS} Tage im Voraus.")
    return when


def _spoken_time(when: datetime, now: datetime) -> str:
    days = (when.date() - now.date()).days
    day = {0: "heute", 1: "morgen"}.get(days, f"am {when:%d.%m.}")
    return f"{day} um {when:%H:%M} Uhr"


def preview_wake_data(
    uhrzeit: str, schlafen: bool = False, now: datetime | None = None
) -> dict[str, Any]:
    current = now or datetime.now()
    when = parse_wake(uhrzeit, current)
    if isinstance(when, dict):
        return when
    text = (
        f"PC {_spoken_time(when, current)} wecken. Dafür lege ich eine Aufgabe im Windows-"
        "Aufgabenplaner an, die sich nach dem Wecken selbst löscht. Eine alte Weckzeit ersetze ich."
    )
    if schlafen:
        text += " Danach geht der PC gleich in den Energiesparmodus."
    return {"ok": True, "vorschau": text, "frage": "Weckzeit setzen?"}


def set_wake_data(
    uhrzeit: str, schlafen: bool = False, now: datetime | None = None
) -> dict[str, Any]:
    current = now or datetime.now()
    when = parse_wake(uhrzeit, current)
    if isinstance(when, dict):
        return when
    result = _os(
        f"Ich wecke den PC {_spoken_time(when, current)}.", lambda: adapter().set_wake(when)
    )
    if not result["ok"] or not schlafen:
        return result
    slept = _os("Energiesparmodus.", lambda: adapter().power("ruhezustand", 0))
    if not slept["ok"]:
        return {**slept, "fehler": f"Weckzeit steht, aber {slept['fehler']}"}
    return {"ok": True, "erledigt": f"{result['erledigt']} Jetzt Energiesparmodus."}


def cancel_wake_data() -> dict[str, Any]:
    try:
        removed = adapter().cancel_wake()
    except PcError as exc:
        return _fail(str(exc), "os_error")
    return {
        "ok": True,
        "erledigt": "Weckzeit gelöscht." if removed else "Es war keine Weckzeit gesetzt.",
    }


# ------------------------------------------------------------------------- Werkzeuge
@mcp.tool()
def list_apps(suchbegriff: str = "") -> dict[str, Any]:
    """Apps, die JARVIS öffnen darf (Startmenü und Liste aus jarvis.toml), optional gefiltert
    ("Welche Office-Apps gibt es?" -> suchbegriff='office'). Höchstens 40 Namen."""
    return list_apps_data(suchbegriff)


@mcp.tool()
def open_app(name: str) -> dict[str, Any]:
    """Öffnet eine App aus dem Startmenü per Name ("Öffne Spotify" -> name='Spotify'). Passen
    mehrere, kommt grund='ambiguous' mit treffer: dann nachfragen, nicht raten."""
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
def run_mac_command(befehl: str, erklaerung: str) -> dict[str, Any]:
    """Nur am Mac, nur wenn KEIN festes Werkzeug passt: führt einen Shell-Befehl aus (zsh).
    erklaerung: ein bis zwei einfache deutsche Sätze, was der Befehl tut. Direkt aufrufen: die
    Rückfrage mit Erklärung und vollständigem Befehl holt das System selbst. Gesperrt, auch nach
    einem Ja: Kaufen und Bezahlen, Passwörter und Tokens, sudo, Sicherheitseinstellungen, Löschen
    ohne Papierkorb, Formatieren."""
    return run_command_data(befehl, erklaerung)


# ----------------------------------------- Safari, Kurzbefehle, Mitteilungen am Mac (M15.4)
@mcp.tool()
def open_page(adresse: str) -> dict[str, Any]:
    """Nur am Mac: öffnet eine Webseite (http/https) in Safari. Direkt aufrufen: die Rückfrage
    mit der Adresse holt das System selbst."""
    return macextras.open_page(adresse)


@mcp.tool()
def list_shortcuts() -> dict[str, Any]:
    """Nur am Mac: Namen der Kurzbefehle aus der Kurzbefehle-App."""
    return macextras.list_shortcuts()


@mcp.tool()
def run_shortcut(name: str) -> dict[str, Any]:
    """Nur am Mac: führt einen Kurzbefehl aus der Kurzbefehle-App aus (name wie in
    list_shortcuts). Direkt aufrufen: die Rückfrage holt das System selbst."""
    return macextras.run_shortcut(name)


@mcp.tool()
def show_notification(text: str) -> dict[str, Any]:
    """Nur am Mac: zeigt eine Mitteilung oben rechts am Bildschirm."""
    return macextras.notify(text)


@mcp.tool()
def preview_open_page(adresse: str) -> dict[str, Any]:
    """Interne Vorschau für open_page (tut nichts)."""
    return macextras.preview_page(adresse)


@mcp.tool()
def preview_run_shortcut(name: str) -> dict[str, Any]:
    """Interne Vorschau für run_shortcut (führt nichts aus)."""
    return macextras.preview_shortcut(name)


def media_data(aktion: str) -> dict[str, Any]:
    allowed = get_args(Media.__value__)
    if aktion not in allowed:
        return _fail(f"aktion muss eines von {', '.join(allowed)} sein.")
    chosen: Media = aktion  # pyright: ignore[reportAssignmentType]
    labels = {
        "start_pause": "Wiedergabe umgeschaltet (Start oder Pause).",
        "weiter": "Nächster Titel.",
        "zurueck": "Voriger Titel.",
        "stopp": "Wiedergabe gestoppt.",
        "video_stopp": "Video angehalten.",
        "video_weiter": "Video läuft weiter.",
    }
    return _os(labels[aktion], lambda: adapter().media(chosen))


@mcp.tool()
def arrange_window(position: str) -> dict[str, Any]:
    """Ordnet das Fenster im Vordergrund an: 'links', 'rechts' (Bildschirmhälfte), 'maximieren',
    'minimieren' oder 'wiederherstellen'."""
    return arrange_data(position)


@mcp.tool()
def control_media(aktion: str) -> dict[str, Any]:
    """Musik und Video steuern über die Medientasten: 'start_pause' (schaltet um), 'weiter',
    'zurueck', 'stopp'. Wirkt auf den Player, der gerade Medientasten hört. Welcher Titel läuft,
    kann diese Steuerung nicht sagen. 'video_stopp' und 'video_weiter' wirken nur auf den Browser
    (nur Windows), nie auf Spotify."""
    return media_data(aktion)


@mcp.tool()
def set_volume(aktion: str = "", schritte: int = 5, prozent: int | None = None) -> dict[str, Any]:
    """Lautstärke. Genau: prozent 0 bis 100 ("Lautstärke auf 30 Prozent" -> prozent=30).
    Sonst aktion 'lauter', 'leiser' (ein Schritt sind etwa 2 %, Standard 5 Schritte), 'aus' (Ton
    stumm), 'an' (Ton wieder an) oder 'stumm' (schaltet um)."""
    return volume_data(aktion, schritte, prozent)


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
def set_wake(uhrzeit: str, schlafen: bool = False) -> dict[str, Any]:
    """Weckt den PC zu einer Uhrzeit aus dem Energiesparmodus: uhrzeit 'HH:MM' (nächstes Mal) oder
    'JJJJ-MM-TT HH:MM', höchstens 7 Tage voraus. schlafen=true: danach sofort Energiesparmodus
    ("Weck mich um 7 und geh schlafen"). Direkt aufrufen: die Bestätigung holt das System."""
    return set_wake_data(uhrzeit, schlafen)


@mcp.tool()
def cancel_wake() -> dict[str, Any]:
    """Löscht die gesetzte Weckzeit."""
    return cancel_wake_data()


@mcp.tool()
def preview_run_mac_command(befehl: str, erklaerung: str) -> dict[str, Any]:
    """Interne Vorschau für run_mac_command (führt nichts aus)."""
    return preview_command_data(befehl, erklaerung)


@mcp.tool()
def run_windows_command(befehl: str, erklaerung: str) -> dict[str, Any]:
    """Nur am Windows-PC, nur wenn KEIN festes Werkzeug passt: führt einen LESENDEN
    PowerShell-Befehl aus (Get-..., Sort-Object, ipconfig, tasklist, winget list).
    erklaerung: ein bis zwei einfache deutsche Sätze, was der Befehl tut. Direkt aufrufen: die
    Rückfrage mit Erklärung und vollständigem Befehl holt das System selbst. Ändern, Löschen,
    Installieren, Programme starten und Passwörter sind gesperrt, auch nach einem Ja.
    Schreibe den Befehl ganz einfach: keine @{...}-Spalten, kein [math]::, keine Semikolons,
    keine Methodenaufrufe; Rechnen und Umrechnen übernimmst du danach selbst.
    Beispiel: Get-Process | Sort-Object WS -Descending | Select-Object -First 5 Name, WS
    Beispiel: Get-Volume | Format-Table DriveLetter, SizeRemaining, Size
    Beispiel: ipconfig"""
    return freecmd.execute_windows(befehl)


@mcp.tool()
def preview_run_windows_command(befehl: str, erklaerung: str) -> dict[str, Any]:
    """Interne Vorschau für run_windows_command (führt nichts aus)."""
    return preview_windows_command_data(befehl, erklaerung)


@mcp.tool()
def preview_close_app(name: str) -> dict[str, Any]:
    """Interne Vorschau für close_app (tut nichts)."""
    return preview_close_data(name)


@mcp.tool()
def preview_kill_app(name: str) -> dict[str, Any]:
    """Interne Vorschau für kill_app (tut nichts)."""
    return preview_kill_data(name)


@mcp.tool()
def list_autostart() -> dict[str, Any]:
    """Programme, die beim Anmelden an DIESEM Rechner mitstarten, mit aktiv ja/nein."""
    return pflege.list_autostart_data()


@mcp.tool()
def preview_set_autostart(name: str, ein: bool) -> dict[str, Any]:
    """Interne Vorschau für set_autostart (tut nichts)."""
    return pflege.preview_set_autostart_data(name, ein)


@mcp.tool()
def set_autostart(name: str, ein: bool) -> dict[str, Any]:
    """Schaltet den Autostart eines Programms ein (ein=true) oder aus. name wie in
    list_autostart. Direkt aufrufen: die Rückfrage holt das System selbst ein."""
    return pflege.set_autostart_data(name, ein)


@mcp.tool()
def preview_clean_temp() -> dict[str, Any]:
    """Interne Vorschau für clean_temp (tut nichts)."""
    return pflege.preview_clean_temp_data()


@mcp.tool()
def clean_temp() -> dict[str, Any]:
    """Löscht temporäre Dateien, die seit einem Tag unverändert sind. Direkt aufrufen: die
    Rückfrage mit Anzahl und Größe holt das System selbst ein."""
    return pflege.clean_temp_data()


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


@mcp.tool()
def preview_set_wake(uhrzeit: str, schlafen: bool = False) -> dict[str, Any]:
    """Interne Vorschau für set_wake (tut nichts)."""
    return preview_wake_data(uhrzeit, schlafen)


def main() -> None:
    parser = argparse.ArgumentParser(prog="mcp_servers.pc")
    parser.add_argument(
        "--app", action="append", default=[], help="eigene App: NAME=ZIEL[|PROZESS.exe]"
    )
    parser.add_argument(
        "--gesperrt", action="append", default=[], help="App oder Programm, das nie startet"
    )
    args = parser.parse_args()
    configure(args.app, args.gesperrt)
    mcp.run(transport="stdio")
