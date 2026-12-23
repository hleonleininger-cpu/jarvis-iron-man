"""Das HUD auf diesem PC öffnen (Design 22.12.: der Mac fragt beim Start danach).

Fester Pfad, keine Parameter: von außen lässt sich nichts anderes starten.
"""

import subprocess
import sys
from pathlib import Path

HUD_EXE = Path(__file__).resolve().parents[4] / "hud/src-tauri/target/release/jarvis-hud.exe"


def _running() -> bool:
    if sys.platform != "win32":
        return False
    found = subprocess.run(  # noqa: S603
        ["tasklist", "/FI", f"IMAGENAME eq {HUD_EXE.name}", "/NH"],  # noqa: S607
        capture_output=True,
        timeout=10,
        check=False,
    )
    return HUD_EXE.name.encode() in found.stdout.lower()


def _launch(exe: Path) -> None:
    subprocess.Popen([str(exe)], cwd=exe.parent)  # noqa: S603


def start_hud() -> str:
    """ "gezeigt" (läuft schon), "gestartet" oder "fehlt" (noch nicht gebaut)."""
    if _running():
        return "gezeigt"
    if not HUD_EXE.is_file():
        return "fehlt"
    _launch(HUD_EXE)
    return "gestartet"
