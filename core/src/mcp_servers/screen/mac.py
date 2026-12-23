"""macOS-Teil des Servers `screen` (M17.3): Fensterliste und Bildschirmfoto mit Bordmitteln
(`osascript`, `screencapture`, `sips`), ohne Zusatzpaket. Braucht die Freigabe "Bildschirmaufnahme"
für das Programm, das JARVIS startet; ohne sie wird nichts aufgenommen, auch weil sich sonst die
Sperrliste nicht prüfen ließe (Fenstertitel fehlen dann).

Das Foto liegt nur kurz in einem eigenen Ordner, den nur der Benutzer lesen darf, und wird sofort
gelöscht."""

import json
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp_servers.screen.adapter import Area, Image, ScreenError

MAX_PIXELS = "1600"  # längste Kante: genug zum Lesen, klein genug für das Bildmodell
# Nur normale Fenster (Ebene 0), vorderstes zuerst. 1|16 = nur sichtbare, ohne Schreibtisch.
_WINDOWS_SCRIPT = """
ObjC.import('CoreGraphics');
ObjC.import('Foundation');
ObjC.bindFunction('CGPreflightScreenCaptureAccess', ['bool', []]);
ObjC.bindFunction('CGWindowListCopyWindowInfo', ['id', ['unsigned int', 'unsigned int']]);
const all = ObjC.deepUnwrap($.CGWindowListCopyWindowInfo(1 | 16, 0));
JSON.stringify({
  freigabe: $.CGPreflightScreenCaptureAccess(),
  fenster: all.filter(w => w.kCGWindowLayer === 0).map(w => (
    { id: w.kCGWindowNumber, app: w.kCGWindowOwnerName || '', titel: w.kCGWindowName || '' }))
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
            allowed, windows = bool(found["freigabe"]), list(found["fenster"])
        except (ValueError, KeyError, TypeError):
            raise ScreenError("Die Fensterliste ließ sich nicht lesen.") from None
        if not allowed:
            raise ScreenError(
                "Es fehlt die Freigabe Bildschirmaufnahme (Systemeinstellungen, Datenschutz und "
                "Sicherheit) für das Programm, das JARVIS startet. Danach JARVIS neu starten."
            )
        return windows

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
        if area == "fenster":
            if not windows:
                raise ScreenError("Es ist kein Fenster offen.")
            what = ["-o", "-l", str(int(windows[0]["id"]))]
        else:
            what = ["-m"]
        with tempfile.TemporaryDirectory(prefix="jarvis-bild-") as folder:
            path = Path(folder) / "bild.png"
            self._run(["screencapture", "-x", "-t", "png", *what, str(path)])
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
