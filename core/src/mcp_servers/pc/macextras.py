"""Safari-Seiten, Kurzbefehle und Mitteilungen am Mac (M15.4).

Alles läuft ohne Shell als Argumentliste (`open`, `shortcuts`, `osascript`). Seiten öffnen und
Kurzbefehle starten fragt der Core vorher ab (Vorschau unten). Ein Kurzbefehl kann alles, was
Master darin eingebaut hat: Er läuft nur, wenn er genau so in `shortcuts list` steht, und nie,
wenn sein Name nach Kaufen, Bezahlen oder Passwörtern klingt.

Ins Audit gehört nur der Werkzeugname; Adresse, Name und Text stehen dort nie."""

import sys
import urllib.parse
from typing import Any

from mcp_servers.pc import freecmd
from mcp_servers.pc.adapter import PcError
from mcp_servers.pc.mac import Runner, run_command

MAX_URL_CHARS = 2000
MAX_NOTICE_CHARS = 200
MAX_SHORTCUTS = 60


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _unavailable(runner: Runner) -> dict[str, Any] | None:
    if runner is run_command and sys.platform != "darwin":
        return _fail("Das geht nur am Mac.", "not_supported")
    return None


def check_address(adresse: str) -> str | dict[str, Any]:
    """Die Adresse, wenn sie eine normale Webadresse ist, sonst der Fehler."""
    url = adresse.strip()
    if len(url) > MAX_URL_CHARS or any(c.isspace() or not c.isprintable() for c in url):
        return _fail("Die Adresse ist ungültig.")
    try:
        parts = urllib.parse.urlsplit(url)
    except ValueError:
        return _fail("Die Adresse ist ungültig.")
    if parts.scheme.lower() not in ("http", "https") or not parts.hostname:
        return _fail("Nur Adressen mit http:// oder https:// werden geöffnet.")
    if parts.username or parts.password:
        return _fail("Adressen mit Zugangsdaten öffne ich nicht.", "blocked")
    return url


def preview_page(adresse: str) -> dict[str, Any]:
    url = check_address(adresse)
    if isinstance(url, dict):
        return url
    return {"ok": True, "vorschau": f"In Safari öffnen: {url}", "frage": "Seite öffnen?"}


def open_page(adresse: str, runner: Runner = run_command) -> dict[str, Any]:
    url = check_address(adresse)
    if isinstance(url, dict):
        return url
    if (problem := _unavailable(runner)) is not None:
        return problem
    try:
        runner(["/usr/bin/open", "-a", "Safari", url], None)
    except PcError as exc:
        return _fail(str(exc), "os_error")
    return {"ok": True, "erledigt": "Seite in Safari geöffnet."}


def _names(runner: Runner) -> list[str]:
    return [n for line in runner(["/usr/bin/shortcuts", "list"], None).splitlines() if (n := line)]


def list_shortcuts(runner: Runner = run_command) -> dict[str, Any]:
    if (problem := _unavailable(runner)) is not None:
        return problem
    try:
        names = _names(runner)
    except PcError as exc:
        return _fail(str(exc), "os_error")
    return {"ok": True, "kurzbefehle": names[:MAX_SHORTCUTS], "anzahl": len(names)}


def _shortcut(name: str, runner: Runner) -> str | dict[str, Any]:
    """Der genaue Name aus der Kurzbefehle-App (Groß/Klein egal), sonst der Fehler."""
    if (problem := _unavailable(runner)) is not None:
        return problem
    wanted = name.strip().casefold()
    if not wanted:
        return _fail("Kein Kurzbefehl genannt.")
    try:
        found = [n for n in _names(runner) if n.strip().casefold() == wanted]
    except PcError as exc:
        return _fail(str(exc), "os_error")
    if not found:
        return _fail(f"Einen Kurzbefehl '{name.strip()}' gibt es nicht.", "not_found")
    if found[0].startswith("-") or freecmd.check(found[0]) is not None:
        return _fail("Diesen Kurzbefehl startet JARVIS nicht; bitte selbst.", "blocked")
    return found[0]


def preview_shortcut(name: str, runner: Runner = run_command) -> dict[str, Any]:
    found = _shortcut(name, runner)
    if isinstance(found, dict):
        return found
    return {
        "ok": True,
        "vorschau": (
            f"Kurzbefehl '{found}' ausführen. Er tut alles, was in der Kurzbefehle-App darin "
            "eingebaut ist."
        ),
        "frage": "Ausführen?",
    }


def run_shortcut(name: str, runner: Runner = run_command) -> dict[str, Any]:
    found = _shortcut(name, runner)
    if isinstance(found, dict):
        return found
    try:
        runner(["/usr/bin/shortcuts", "run", found], None)
    except PcError as exc:
        return _fail(str(exc), "os_error")
    return {"ok": True, "erledigt": f"Kurzbefehl '{found}' ausgeführt."}


def notify(text: str, runner: Runner = run_command) -> dict[str, Any]:
    message = " ".join(text.split())
    if not message:
        return _fail("Der Text ist leer.")
    if (problem := _unavailable(runner)) is not None:
        return problem
    script = 'display notification (item 1 of argv) with title "JARVIS"'
    command = ["/usr/bin/osascript", "-e", "on run argv", "-e", script, "-e", "end run", "--"]
    try:
        runner([*command, message[:MAX_NOTICE_CHARS]], None)
    except PcError as exc:
        return _fail(str(exc), "os_error")
    return {"ok": True, "erledigt": "Mitteilung angezeigt."}
