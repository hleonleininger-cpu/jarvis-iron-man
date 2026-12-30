"""Marke der Klatsch-Geste: das HUD auf diesem Rechner zeigt dann die Kern-Ansicht und lässt den
Anflug sehen, auch wenn es erst gerade startet. Nur eine leere Datei; ihr Alter zählt."""

from pathlib import Path

MARKER = Path.home() / ".jarvis" / "geste"


def mark_gesture() -> None:
    try:
        MARKER.parent.mkdir(parents=True, exist_ok=True)
        MARKER.write_bytes(b"")
    except OSError:  # dann ohne Anflug
        pass
