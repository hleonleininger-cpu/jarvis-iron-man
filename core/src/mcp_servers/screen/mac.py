"""macOS-Teil des Servers `screen` (M17.3): Fensterliste und Bildschirmfoto mit Bordmitteln
(`osascript`, `screencapture`, `sips`), ohne Zusatzpaket. Braucht die Freigabe "Bildschirmaufnahme"
für das Programm, das JARVIS startet; ohne sie wird nichts aufgenommen, auch weil sich sonst die
Sperrliste nicht prüfen ließe (Fenstertitel fehlen dann).

Das Foto liegt nur kurz in einem eigenen Ordner, den nur der Benutzer lesen darf, und wird sofort
gelöscht."""

import json
import re
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp_servers.screen.adapter import Area, Image, ScreenError

MAX_PIXELS = "1600"  # längste Kante: genug zum Lesen, klein genug für das Bildmodell
HUD = "JARVIS HUD"
MIN_BEHIND = 200  # Punkte je Kante: kleiner sind nur Leisten und Hilfsfenster
# Nur normale Fenster (Ebene 0). 1|16 = nur sichtbare, ohne Schreibtisch, vorderstes zuerst; danach
# die übrigen (16), etwa auf dem Schreibtisch hinter dem HUD.
_WINDOWS_SCRIPT = """
ObjC.import('CoreGraphics');
ObjC.import('Foundation');
ObjC.bindFunction('CGPreflightScreenCaptureAccess', ['bool', []]);
ObjC.bindFunction('CGWindowListCopyWindowInfo', ['id', ['unsigned int', 'unsigned int']]);
ObjC.bindFunction('CGSessionCopyCurrentDictionary', ['id', []]);
const session = ObjC.deepUnwrap($.CGSessionCopyCurrentDictionary()) || {};
const windows = (which, there) => ObjC.deepUnwrap($.CGWindowListCopyWindowInfo(which, 0))
  .filter(w => w.kCGWindowLayer === 0 && (there || !w.kCGWindowIsOnscreen)).map(w => (
    { id: w.kCGWindowNumber, pid: w.kCGWindowOwnerPID, app: w.kCGWindowOwnerName || '',
      titel: w.kCGWindowName || '', breite: w.kCGWindowBounds.Width,
      hoehe: w.kCGWindowBounds.Height, da: there }));
JSON.stringify({
  freigabe: $.CGPreflightScreenCaptureAccess(),
  gesperrt: !!session.CGSSessionScreenIsLocked,
  fenster: [...windows(1 | 16, true), ...windows(16, false)]
});
"""

type Runner = Callable[[list[str]], str]


def run_command(args: list[str]) -> str:
    """Ohne Shell; Fehler werden zu ScreenError ohne Ausgabeinhalte."""
    try:
        done = subprocess.run(  # noqa: S603
            args, capture_output=True, text=True, timeout=20, check=True
        )
    except (OSError, subprocess.SubprocessError):
        raise ScreenError("Der Mac ließ den Blick auf den Bildschirm nicht zu.") from None
    return done.stdout.strip()


class MacScreen:
    def __init__(self, run: Runner = run_command) -> None:
        self._run = run

    def _windows(self) -> list[dict[str, Any]]:
        try:
            found = json.loads(self._run(["osascript", "-l", "JavaScript", "-e", _WINDOWS_SCRIPT]))
            allowed, locked = bool(found["freigabe"]), bool(found["gesperrt"])
            windows: list[dict[str, Any]] = list(found["fenster"])
        except (ValueError, KeyError, TypeError):
            raise ScreenError("Die Fensterliste ließ sich nicht lesen.") from None
        if not allowed:
            raise ScreenError(
                "Es fehlt die Freigabe Bildschirmaufnahme (Systemeinstellungen, Datenschutz und "
                "Sicherheit) für das Programm, das JARVIS startet. Danach JARVIS neu starten."
            )
        if locked:
            raise ScreenError("Der Mac ist gesperrt. Entsperr ihn, dann sehe ich nach.")
        shown = [w for w in windows if w["da"]]
        if shown and all(w["app"] == HUD for w in shown):
            return self._behind_hud([w for w in windows if not w["da"]]) or shown
        return shown

    def _behind_hud(self, hidden: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """ "Hey Jarvis" holt das HUD als Vollbild nach vorn. Gemeint ist die App davor: die zuletzt
        benutzte mit einem Fenster. Fenster ohne Titel zählen nicht, die Sperrliste griffe nicht."""
        order = self._run(["lsappinfo", "visibleProcessList"])  # vorderste App zuerst
        for app in re.findall(r"ASN:0x[0-9a-f]+-0x[0-9a-f]+", order):
            pid = re.search(r"\bpid = (\d+)", self._run(["lsappinfo", "info", app]))
            found = [
                w
                for w in hidden
                if pid
                and w["pid"] == int(pid[1])
                and w["app"] != HUD
                and w["titel"]
                and min(w["breite"], w["hoehe"]) >= MIN_BEHIND
            ]
            if found:
                return found
        return []

    @staticmethod
    def _title(window: dict[str, Any]) -> str:
        return f"{window.get('app', '')} {window.get('titel', '')}".strip()

    def foreground_title(self) -> str:
        windows = self._windows()
        return self._title(windows[0]) if windows else ""

    def window_titles(self) -> list[str]:
        return [title for w in self._windows() if (title := self._title(w))]

    def picture(self, area: Area) -> bytes:
        windows = self._windows()
        behind = bool(windows) and not windows[0]["da"]
        if area == "fenster" or behind:
            if not windows:
                raise ScreenError("Es ist kein Fenster offen.")
            what = ["-o", "-l", str(int(windows[0]["id"]))]
        else:
            what = ["-m"]
        with tempfile.TemporaryDirectory(prefix="jarvis-bild-") as folder:
            path = Path(folder) / "bild.png"
            try:
                self._run(["screencapture", "-x", "-t", "png", *what, str(path)])
            except ScreenError:
                if not behind:
                    raise
                raise ScreenError(
                    "Vorne ist gerade nur mein eigenes Fenster. Sag zum Beispiel: Öffne "
                    f"{windows[0]['app']} am Mac. Dann stehen wir nebeneinander."
                ) from None
            self._run(["sips", "-Z", MAX_PIXELS, str(path)])
            try:
                return path.read_bytes()
            except OSError:
                raise ScreenError("Das Bildschirmfoto ist nicht entstanden.") from None

    def capture(self, area: Area) -> Image:
        raise ScreenError("Am Mac gibt es keine Texterkennung und keine Screenshot-Dateien.")

    async def ocr(self, image: Image) -> str:
        raise ScreenError("Am Mac gibt es keine Texterkennung.")

    def clipboard_text(self) -> str:
        raise ScreenError("Die Zwischenablage liest am Mac das Werkzeug des Rechners.")
