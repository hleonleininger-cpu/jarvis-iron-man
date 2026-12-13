"""MCP-Server `input`: Maus und Tastatur in einem benannten Fenster (M4.7), vorgemachte Abläufe
abspielen (M4.14; aufgenommen wird in `record.py`, nie über das Modell).

Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core. Kein Netz.
Regeln (docs/PLAN-M4.md, Block D):
- Ein Aufruf ist eine Folge von höchstens 10 Schritten in GENAU EINEM Fenster, das das Modell mit
  einem Teil seines Titels nennt. Die Rückfrage (IRREVERSIBLE) zeigt die Folge in Worten, ohne
  Koordinaten und ohne den Text, der getippt wird (nur seine Länge).
- Vor jedem Schritt: Not-Aus-Marke (`~/.jarvis/not-aus`, schreibt der Core beim Not-Aus), Maus in
  der linken oberen Ecke (Failsafe), dasselbe Fenster noch vorne, Titel nicht gesperrt. Vor jedem
  Tippen: kein Passwortfeld (nur klassische Win32-Felder erkennbar; die eigentliche Sicherung ist
  die Sperrliste).
- Nie: die Windows-Taste, Fenster von JARVIS selbst, Konsolen, Registrierung, Explorer
  (Adressleiste und "Ausführen" starten Befehle), Passwortmanager und Banking.
- Koordinaten sind relativ zur linken oberen Ecke des Fensters und müssen darin liegen.
- Ins Audit und ins Log kommen nie Titel, Texte oder Koordinaten.
"""

import argparse
import time
from pathlib import Path, PureWindowsPath
from typing import Any, Literal

from mcp.server.mcpserver import MCPServer
from pydantic import BaseModel, Field

from mcp_servers.input import flows
from mcp_servers.input.adapter import InputAdapter, InputError, Window, default_adapter
from mcp_servers.pc.server import BLOCKED_PROGRAMS
from mcp_servers.screen.server import BLOCKED_WORDS

MAX_STEPS = 10
MAX_TEXT = 500  # je Tippen
MAX_TEXT_TOTAL = 1000
MAX_KEYS = 4  # Tasten je Kombination
MAX_SCROLL = 20
STEP_PAUSE = 0.15  # Sekunden zwischen den Schritten (die App soll mitkommen)
ACTIVATE_TRIES = 10
FAILSAFE = 2  # Maus höchstens so viele Pixel von der linken oberen Ecke: Abbruch
DEFAULT_MARKER = Path.home() / ".jarvis" / "not-aus"
# Eigene Fenster und Fenster, in denen Tippen Befehle ausführt.
BLOCKED_TITLES = ("jarvis", "ausführen", "registrierungs-editor", "registry editor")
BLOCKED_EXES = BLOCKED_PROGRAMS | {"explorer", "openconsole", "windowsterminal", "taskmgr"}

VK: dict[str, int] = {
    "strg": 0x11, "ctrl": 0x11, "alt": 0x12, "altgr": 0xA5, "umschalt": 0x10, "shift": 0x10,
    "enter": 0x0D, "eingabe": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B,
    "entf": 0x2E, "delete": 0x2E, "rück": 0x08, "backspace": 0x08, "einfg": 0x2D, "insert": 0x2D,
    "pos1": 0x24, "home": 0x24, "ende": 0x23, "end": 0x23, "bildauf": 0x21, "pageup": 0x21,
    "bildab": 0x22, "pagedown": 0x22, "links": 0x25, "left": 0x25, "oben": 0x26, "up": 0x26,
    "rechts": 0x27, "right": 0x27, "unten": 0x28, "down": 0x28, "leertaste": 0x20, "space": 0x20,
    **{f"f{n}": 0x6F + n for n in range(1, 13)},
    **{chr(c).lower(): c for c in range(ord("A"), ord("Z") + 1)},  # Code = Großbuchstabe
    **{str(d): 0x30 + d for d in range(10)},
}  # fmt: skip
WIN_KEYS = frozenset({"win", "windows", "lwin", "rwin", "super", "meta"})
KEY_NAMES = {0x11: "Strg", 0x12: "Alt", 0xA5: "AltGr", 0x10: "Umschalt", 0x0D: "Enter"}

type Action = Literal["klick", "doppelklick", "rechtsklick", "scrollen", "tippen", "tasten"]

mcp = MCPServer("input", log_level="WARNING")

_blocked: list[str] = [*BLOCKED_WORDS, *BLOCKED_TITLES]
_marker = DEFAULT_MARKER
_flow_dir = flows.DEFAULT_FOLDER
_adapter: InputAdapter | None = None


class Schritt(BaseModel):
    """Ein Schritt. Koordinaten relativ zur linken oberen Ecke des Fensters (Pixel)."""

    aktion: Action
    x: int | None = Field(default=None, description="klick/scrollen: Abstand vom linken Rand")
    y: int | None = Field(default=None, description="klick/scrollen: Abstand vom oberen Rand")
    text: str | None = Field(default=None, description="tippen: der Text")
    tasten: str | None = Field(default=None, description="tasten: z. B. 'strg+s', 'enter'")
    menge: int | None = Field(default=None, description="scrollen: + nach oben, - nach unten")


def adapter() -> InputAdapter:
    """Wird in Tests ersetzt; im Betrieb beim ersten Aufruf gesetzt."""
    global _adapter
    if _adapter is None:
        _adapter = default_adapter()
    return _adapter


def configure(
    blocked: list[str] | None = None, marker: Path | None = None, flow_dir: Path | None = None
) -> None:
    global _marker, _flow_dir
    extra = [w.strip().casefold() for w in blocked or [] if w.strip()]
    _blocked[:] = [*BLOCKED_WORDS, *BLOCKED_TITLES, *extra]
    _marker = marker or DEFAULT_MARKER
    _flow_dir = flow_dir or flows.DEFAULT_FOLDER


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def is_blocked(window: Window) -> bool:
    title = window.title.casefold()
    exe = PureWindowsPath(window.exe).stem.casefold()
    return any(word in title for word in _blocked) or exe in BLOCKED_EXES


def parse_keys(combo: str) -> list[int] | str:
    """'Strg + Umschalt + S' -> Tastencodes, sonst eine Fehlermeldung."""
    names = [part.strip().casefold() for part in combo.split("+")]
    if not combo.strip() or any(not name for name in names):
        return "tasten wie 'strg+s' oder 'enter' angeben."
    if any(name in WIN_KEYS for name in names):
        return "Die Windows-Taste drücke ich nie."
    if len(names) > MAX_KEYS:
        return f"Höchstens {MAX_KEYS} Tasten auf einmal."
    unknown = [name for name in names if name not in VK]
    if unknown:
        return f"Unbekannte Taste: {unknown[0][:20]}."
    return [VK[name] for name in names]


def _key_words(codes: list[int]) -> str:
    named = {code: name for name, code in reversed(VK.items())}
    return "+".join(KEY_NAMES.get(code, named[code].capitalize()) for code in codes)


def check_steps(schritte: list[Schritt]) -> list[str] | dict[str, Any]:
    """Prüft die Folge und beschreibt jeden Schritt in Worten (ohne Koordinaten und Tipptext)."""
    if not schritte:
        return _fail("Keine Schritte angegeben.")
    if len(schritte) > MAX_STEPS:
        return _fail(f"Höchstens {MAX_STEPS} Schritte auf einmal.")
    words: list[str] = []
    total = 0
    for number, step in enumerate(schritte, 1):
        where = f"Schritt {number}: "
        if step.aktion in ("klick", "doppelklick", "rechtsklick"):
            if step.x is None or step.y is None:
                return _fail(where + "x und y fehlen.")
            words.append(
                {"klick": "Klick", "doppelklick": "Doppelklick"}.get(step.aktion, "Rechtsklick")
            )
        elif step.aktion == "scrollen":
            if not step.menge or abs(step.menge) > MAX_SCROLL:
                return _fail(where + f"menge zwischen 1 und {MAX_SCROLL} (minus: nach unten).")
            direction = "nach oben" if step.menge > 0 else "nach unten"
            words.append(f"{abs(step.menge)}-mal {direction} scrollen")
        elif step.aktion == "tippen":
            text = step.text or ""
            if not text:
                return _fail(where + "text fehlt.")
            if len(text) > MAX_TEXT:
                return _fail(where + f"höchstens {MAX_TEXT} Zeichen.")
            if any(ord(c) < 32 and c not in "\n\t" for c in text):
                return _fail(where + "Steuerzeichen tippe ich nicht.")
            total += len(text)
            words.append(f"Text tippen ({len(text)} Zeichen)")
        else:
            codes = parse_keys(step.tasten or "")
            if isinstance(codes, str):
                return _fail(where + codes)
            words.append(f"Tasten {_key_words(codes)}")
    if total > MAX_TEXT_TOTAL:
        return _fail(f"Höchstens {MAX_TEXT_TOTAL} Zeichen Text je Folge.")
    return words


def find_window(fenster: str) -> Window | dict[str, Any]:
    """Das vorderste Fenster, dessen Titel `fenster` enthält."""
    wanted = fenster.strip().casefold()
    if len(wanted) < 2:
        return _fail("fenster: einen Teil des Fenstertitels nennen, z. B. 'Editor'.")
    try:
        found = next((w for w in adapter().windows() if wanted in w.title.casefold()), None)
    except InputError as exc:
        return _fail(str(exc), "os_error")
    if found is None:
        return _fail(f"Kein offenes Fenster mit '{fenster[:40]}' im Titel.", "not_found")
    if is_blocked(found):
        return _fail(
            "In diesem Fenster bediene ich nichts (Sperrliste: JARVIS selbst, Konsolen, Explorer, "
            "Passwörter, Banking).",
            "not_allowed",
        )
    return found


def preview_steps_data(fenster: str, schritte: list[Schritt]) -> dict[str, Any]:
    words = check_steps(schritte)
    if isinstance(words, dict):
        return words
    window = find_window(fenster)
    if isinstance(window, dict):
        return window
    listed = ", ".join(f"{n}. {w}" for n, w in enumerate(words, 1))
    return {
        "ok": True,
        "vorschau": (
            f"Im Fenster „{window.title[:60]}“ (ich hole es nach vorne): {listed}. Abbrechen: "
            "Not-Aus oder Maus in die linke obere Bildschirmecke."
        ),
        "frage": f"Diese {len(words)} Schritte ausführen?",
    }


# Windows stempelt Dateien mit einer gröberen Uhr (rund 16 ms) als time.time(): ohne Spielraum
# ginge ein Not-Aus direkt nach dem Start verloren.
MARKER_SLACK_SECONDS = 0.05


def _stop_reason(window: Window, started: float) -> str | None:
    """Warum jetzt nicht weitergemacht wird, oder None."""
    try:
        if _marker.stat().st_mtime >= started - MARKER_SLACK_SECONDS:
            return "Not-Aus"
    except OSError:
        pass  # keine Marke: kein Not-Aus
    x, y = adapter().cursor()
    if 0 <= x <= FAILSAFE and 0 <= y <= FAILSAFE:
        return "Maus in der linken oberen Ecke"
    if adapter().foreground() != window.handle:
        return "ein anderes Fenster ist jetzt vorne"
    now = next((w for w in adapter().windows() if w.handle == window.handle), None)
    if now is None:
        return "das Fenster ist zu"
    if is_blocked(now):
        return "das Fenster steht jetzt auf der Sperrliste"
    return None


def _inside(step: Schritt, rect: tuple[int, int, int, int]) -> tuple[int, int] | None:
    left, top, right, bottom = rect
    if step.x is None or step.y is None:
        return (left + right) // 2, (top + bottom) // 2
    x, y = left + step.x, top + step.y
    return (x, y) if left <= x < right and top <= y < bottom else None


def _do(step: Schritt, rect: tuple[int, int, int, int]) -> str | None:
    """Führt einen geprüften Schritt aus; gibt einen Abbruchgrund zurück oder None."""
    if step.aktion == "tippen":
        if adapter().password_focused():
            return "das Eingabefeld ist ein Passwortfeld"
        adapter().type_text(step.text or "")
        return None
    if step.aktion == "tasten":
        codes = parse_keys(step.tasten or "")
        adapter().press(codes if isinstance(codes, list) else [])
        return None
    point = _inside(step, rect)
    if point is None:
        return "die Stelle liegt außerhalb des Fensters"
    if step.aktion == "scrollen":
        adapter().scroll(*point, step.menge or 0)
    else:
        button = "rechts" if step.aktion == "rechtsklick" else "links"
        adapter().click(*point, button, step.aktion == "doppelklick")
    return None


def run_steps_data(fenster: str, schritte: list[Schritt]) -> dict[str, Any]:
    words = check_steps(schritte)
    if isinstance(words, dict):
        return words
    window = find_window(fenster)
    if isinstance(window, dict):
        return window
    started = time.time()
    total = len(schritte)
    done = 0
    try:
        adapter().activate(window.handle)
        for _ in range(ACTIVATE_TRIES):
            if adapter().foreground() == window.handle:
                break
            time.sleep(0.05)
        else:
            return _fail("Das Fenster ließ sich nicht nach vorne holen. Nichts getan.", "os_error")
        rect = adapter().rect(window.handle)
        for number, step in enumerate(schritte, 1):
            reason = _stop_reason(window, started) or _do(step, rect)
            if reason is not None:
                return {
                    "ok": False,
                    "fehler": f"Abgebrochen vor Schritt {number} von {total}: {reason}.",
                    "grund": "aborted",
                    "erledigte_schritte": done,
                }
            done += 1
            time.sleep(STEP_PAUSE)
    except InputError as exc:
        return {**_fail(str(exc), "os_error"), "erledigte_schritte": done}
    return {"ok": True, "erledigt": f"{total} Schritte ausgeführt.", "erledigte_schritte": done}


# ------------------------------------------------------- vorgemachte Abläufe (M4.14)
def _flow(name: str, texte: list[str]) -> tuple[str, str, list[Schritt]] | dict[str, Any]:
    """(Name, Fenster, Schritte mit eingesetzten Texten) oder ein Fehler."""
    try:
        flow = flows.load(_flow_dir, name)
    except flows.FlowError as exc:
        return _fail(str(exc), "not_found")
    if len(texte) != flow.placeholders:
        return _fail(
            f"Der Ablauf '{flow.name}' braucht {flow.placeholders} Text(e), in der Reihenfolge "
            "der Platzhalter [Text]. Frag den Nutzer danach."
        )
    filled = iter(texte)
    steps: list[Schritt] = []
    for raw in flow.schritte:
        data = dict(raw)
        if data.get("aktion") == "tippen" and not data.get("text"):
            data["text"] = next(filled)
        try:
            steps.append(Schritt.model_validate(data))
        except ValueError:
            return _fail("Die Ablauf-Datei ist kaputt.", "not_found")
    # Gleiches Programm, anderes Dokument: dann reicht der Programmteil des Titels ("... - Editor").
    target = flow.fenster
    if isinstance(find_window(target), dict) and " - " in target:
        target = target.rsplit(" - ", 1)[1]
    return flow.name, target, steps


def list_flows_data() -> dict[str, Any]:
    shown = [
        {
            "name": f.name,
            "fenster": f.fenster[:60],
            "schritte": len(f.schritte),
            "texte": f.placeholders,
        }
        for f in flows.listing(_flow_dir)[:30]
    ]
    return {"ok": True, "ablaeufe": shown}


def preview_flow_data(name: str = "", texte: list[str] | None = None) -> dict[str, Any]:
    parsed = _flow(name, texte or [])
    if isinstance(parsed, dict):
        return parsed
    flow_name, target, steps = parsed
    preview = preview_steps_data(target, steps)
    if preview.get("ok"):
        preview["vorschau"] = f"Ablauf „{flow_name}“. {preview['vorschau']}"
    return preview


def play_flow_data(name: str = "", texte: list[str] | None = None) -> dict[str, Any]:
    parsed = _flow(name, texte or [])
    if isinstance(parsed, dict):
        return parsed
    _name, target, steps = parsed
    return run_steps_data(target, steps)


def rename_flow_data(alt: str, neu: str) -> dict[str, Any]:
    try:
        return {"ok": True, "erledigt": f"Heißt jetzt '{flows.rename(_flow_dir, alt, neu)}'."}
    except flows.FlowError as exc:
        return _fail(str(exc))


@mcp.tool()
def list_flows() -> dict[str, Any]:
    """Vorgemachte Abläufe (neueste zuerst): Name, Fenster, Schritte und wie viele Texte sie
    brauchen."""
    return list_flows_data()


@mcp.tool()
def play_flow(name: str = "", texte: list[str] | None = None) -> dict[str, Any]:
    """Spielt einen vorgemachten Ablauf ab (name leer: der neueste). texte füllt die Platzhalter
    [Text] in ihrer Reihenfolge; vorher den Nutzer fragen. Direkt aufrufen: die Bestätigung holt
    das System selbst."""
    return play_flow_data(name, texte)


@mcp.tool()
def rename_flow(alt: str, neu: str) -> dict[str, Any]:
    """Benennt einen vorgemachten Ablauf um ("Nenn den letzten Ablauf 'Bericht speichern'")."""
    return rename_flow_data(alt, neu)


@mcp.tool()
def preview_play_flow(name: str = "", texte: list[str] | None = None) -> dict[str, Any]:
    """Interne Vorschau für play_flow (tut nichts)."""
    return preview_flow_data(name, texte)


@mcp.tool()
def run_steps(fenster: str, schritte: list[Schritt]) -> dict[str, Any]:
    """Bedient Maus und Tastatur in einem Fenster: fenster ist ein Teil des Titels (z. B.
    'Editor'), schritte höchstens 10: klick/doppelklick/rechtsklick (x, y relativ zum Fenster),
    scrollen (menge), tippen (text), tasten (z. B. 'strg+s', 'enter'). Direkt aufrufen: die
    Bestätigung holt das System selbst."""
    return run_steps_data(fenster, schritte)


@mcp.tool()
def preview_run_steps(fenster: str, schritte: list[Schritt]) -> dict[str, Any]:
    """Interne Vorschau für run_steps (tut nichts)."""
    return preview_steps_data(fenster, schritte)


def main() -> None:
    parser = argparse.ArgumentParser(prog="mcp_servers.input")
    parser.add_argument(
        "--gesperrt", action="append", default=[], help="Wort im Fenstertitel: nie bedienen"
    )
    parser.add_argument("--not-aus", type=Path, default=None, help="Not-Aus-Marke des Core")
    parser.add_argument("--ablaeufe", type=Path, default=None, help="Ordner der Abläufe")
    args = parser.parse_args()
    configure(args.gesperrt, args.not_aus, args.ablaeufe)
    mcp.run(transport="stdio")
