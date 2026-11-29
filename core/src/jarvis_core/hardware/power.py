"""Not-Aus und Energie (M4.11): ein angekündigtes Herunterfahren abbrechen.

Der Server `pc` fährt nur mit Frist herunter (shutdown.exe /t). Der Not-Aus bricht eine solche
Ankündigung zusätzlich ab, ohne zu warten; gibt es keine, meldet Windows nur einen Fehlercode,
der hier keine Rolle spielt. Auf anderen Systemen tut die Funktion nichts.
"""

import subprocess
import sys

NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW: kein schwarzes Fenster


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
