"""Not-Aus und Energie (M4.11, M4.7): ein angekündigtes Herunterfahren abbrechen, Marke für den
Server `input` schreiben.

Der Server `pc` fährt nur mit Frist herunter (shutdown.exe /t). Der Not-Aus bricht eine solche
Ankündigung zusätzlich ab, ohne zu warten; gibt es keine, meldet Windows nur einen Fehlercode,
der hier keine Rolle spielt. Auf anderen Systemen tut die Funktion nichts.
"""

import subprocess
import sys
from pathlib import Path

NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: kein schwarzes Fenster
# Not-Aus-Marke für den Server `input` (M4.7): er prüft vor jedem Schritt, ob sie seit Beginn
# seiner Folge neu geschrieben wurde. Derselbe Pfad steht als Standard im Server.
STOP_MARKER = Path.home() / ".jarvis" / "not-aus"


def abort_pending_shutdown(platform: str = sys.platform) -> bool:
    """Startet `shutdown /a` im Hintergrund (Windows). True, wenn es gestartet wurde."""
    if platform != "win32":
        return False
    try:
        subprocess.Popen(  # noqa: S603 - fester Befehl ohne Eingaben
            ["shutdown.exe", "/a"],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=NO_WINDOW,
        )
    except OSError:
        return False
    return True


def write_stop_marker(path: Path | None = None) -> bool:
    """Schreibt die Not-Aus-Marke (Inhalt egal, es zählt die Änderungszeit). Wartet nie lange;
    True, wenn es geklappt hat."""
    marker = path or STOP_MARKER
    try:
        marker.parent.mkdir(parents=True, exist_ok=True)
        marker.write_text("not-aus\n", encoding="utf-8")
    except OSError:
        return False
    return True


def end_jarvis(platform: str = sys.platform) -> bool:
    """Beendet JARVIS an diesem PC über die Aufgabe "JARVIS Stop" (jarvis-stop-pc.ps1). Als Aufgabe,
    damit das Skript nicht mit dem Core endet, den es beendet. True, wenn sie gestartet wurde."""
    if platform != "win32":
        return False
    try:
        done = subprocess.run(  # noqa: S603 - fester Befehl ohne Eingaben
            ["schtasks", "/Run", "/TN", "JARVIS Stop"],  # noqa: S607
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10, check=False,
            creationflags=NO_WINDOW,
        )  # fmt: skip
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0
