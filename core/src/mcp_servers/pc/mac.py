"""macOS-Teil des Servers `pc`: Apps finden und öffnen. `open` holt die App nach vorne; läuft sie
schon, wird nur ihr Fenster aktiviert. Alles andere bleibt "nur unter Windows"."""

import subprocess
from collections.abc import Sequence
from pathlib import Path

from mcp_servers.pc.adapter import PcError, StartEntry, Unsupported

FOLDERS = (
    Path("/Applications"),
    Path("/Applications/Utilities"),
    Path.home() / "Applications",
    Path("/System/Applications"),
    Path("/System/Applications/Utilities"),
)
# Führen Befehle oder Skripte aus: nie anbieten.
HIDDEN = frozenset({"terminal", "iterm", "iterm2", "script editor", "warp", "ghostty"})
# Deutsche Namen der Apps, die macOS nur unter englischem Dateinamen führt.
GERMAN = {
    "Calculator": "Rechner",
    "Calendar": "Kalender",
    "Notes": "Notizen",
    "System Settings": "Einstellungen",
    "Maps": "Karten",
    "Photos": "Fotos",
    "Music": "Musik",
    "Reminders": "Erinnerungen",
    "Messages": "Nachrichten",
    "Preview": "Vorschau",
    "Weather": "Wetter",
    "Clock": "Uhr",
}


class MacAdapter(Unsupported):
    def __init__(self, folders: Sequence[Path] = FOLDERS) -> None:
        self._folders = folders

    def start_menu(self) -> list[StartEntry]:
        entries: list[StartEntry] = []
        for folder in self._folders:
            for app in sorted(folder.glob("*.app")):
                if app.stem.casefold() in HIDDEN:
                    continue
                names = [app.stem, *([GERMAN[app.stem]] if app.stem in GERMAN else [])]
                entries.extend(StartEntry(name, str(app), str(app)) for name in names)
        return entries

    def launch(self, target: str) -> None:
        try:  # ein Argument, keine Shell: Pfad einer .app oder Adresse aus der Liste
            subprocess.run(["/usr/bin/open", target], check=True, timeout=15, capture_output=True)  # noqa: S603
        except (OSError, subprocess.SubprocessError):
            raise PcError("Die App ließ sich nicht öffnen.") from None
