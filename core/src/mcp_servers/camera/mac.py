"""Ein Foto mit Bordmitteln: ein kleines Swift-Programm (capture.swift) mit Apples Frameworks,
beim ersten Mal mit den vorhandenen Command Line Tools übersetzt, ohne Zusatzpaket. Ebenso das
Programm für den Handstopp des Sprachclients (hand.swift, siehe jarvis_voice/hand.py).

Das Foto kommt nur über die Ausgabe des Programms in den Arbeitsspeicher, nie in eine Datei.
Fehlertexte enthalten nie Ausgaben eines Befehls."""

import hashlib
import subprocess
import threading
from pathlib import Path

SOURCE = Path(__file__).with_name("capture.swift")
HAND_SOURCE = Path(__file__).with_name("hand.swift")
BIN_DIR = Path.home() / ".jarvis" / "bin"
BUILD_SECONDS = 180.0
PHOTO_SECONDS = 60.0  # beim ersten Mal wartet macOS auf die Antwort zur Kamerafreigabe

DENIED = (
    "macOS erlaubt den Zugriff auf die Kamera nicht. Erlauben unter Systemeinstellungen, "
    "Datenschutz & Sicherheit, Kamera."
)
FAILED = "Die Kamera hat kein Foto geliefert."


class CameraError(Exception):
    pass


def compile_command(args: list[str]) -> None:
    try:
        subprocess.run(args, capture_output=True, timeout=BUILD_SECONDS, check=True)  # noqa: S603
    except (OSError, subprocess.SubprocessError):
        raise CameraError(
            "Das Kamera-Programm ließ sich nicht übersetzen (Command Line Tools nötig)."
        ) from None


def helper_program(source: Path = SOURCE, name: str = "kamera") -> Path:
    """Das übersetzte Programm; neu nur, wenn sich die Quelle geändert hat."""
    stamp = hashlib.sha256(source.read_bytes()).hexdigest()[:12]
    program = BIN_DIR / f"{name}-{stamp}"
    if not program.exists():
        BIN_DIR.mkdir(parents=True, exist_ok=True)
        compile_command(["/usr/bin/xcrun", "swiftc", "-O", str(source), "-o", str(program)])
    return program


def take_photo(sheet: bool = False) -> bytes:
    """Liest bis zum Ende der Ausgabe; das Vorschaufenster läuft danach allein weiter. Für ein
    Blatt (`sheet`) zeigt es vorher ein paar Sekunden, was die Kamera sieht."""
    args = [str(helper_program()), *(["--blatt"] if sheet else [])]
    try:
        process = subprocess.Popen(  # noqa: S603
            args, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL
        )
    except OSError:
        raise CameraError(FAILED) from None
    assert process.stdout is not None
    watchdog = threading.Timer(PHOTO_SECONDS, process.kill)
    watchdog.start()
    try:
        photo = process.stdout.read()
    finally:
        watchdog.cancel()
        process.stdout.close()
    if not photo:
        raise CameraError(DENIED if process.wait() == 3 else FAILED)
    threading.Thread(target=process.wait, daemon=True).start()  # später einsammeln
    return photo
