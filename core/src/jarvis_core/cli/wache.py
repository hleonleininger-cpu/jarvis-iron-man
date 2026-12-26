"""Neustart nach einem Absturz (J-023): startet `jarvis serve` oder `jarvis voice run` als Kind
und nach einem unerwarteten Ende neu, höchstens fünfmal und mit wachsender Pause.

Aus bleibt JARVIS, wenn er ordentlich endet (Strg+C, Abmelden), nach einem Not-Aus oder dem
Stopp-Skript (Not-Aus-Marke, siehe hardware/power.py) und außerhalb des Zeitfensters.
"""

import signal
import sqlite3
import subprocess
import sys
import time as time_module
from collections.abc import Callable
from datetime import datetime, time

import typer

from jarvis_core.audit import AuditLog
from jarvis_core.hardware import power

PARTS: dict[tuple[str, ...], str] = {("serve",): "core", ("voice", "run"): "stimme"}
LABELS = {"core": "Der Core", "stimme": "Die Sprachsteuerung"}
LOGS = {"core": "serve.err.log", "stimme": "voice.err.log"}  # schreibt jarvis-start-pc.ps1

# Pausen vor den Neustarts in Sekunden. Der Zähler beginnt nie neu, solange die Wache läuft:
# mehr Neustarts gibt es bis zum nächsten Start von JARVIS nicht.
WAITS = (10, 30, 60, 120, 300)
# Ende auf Wunsch: normal, Strg+C, SIGINT/SIGTERM; unter Windows Strg+C, Fenster zu oder Abmelden
# (STATUS_CONTROL_C_EXIT) und Beenden durch das System (DBG_TERMINATE_PROCESS).
DELIBERATE = frozenset({0, 130, -signal.SIGINT, -signal.SIGTERM, 0xC000013A, 0x40010004})
# Startfehler, an denen ein Neustart nichts ändert: ungültige jarvis.toml, fehlendes Token, belegter
# Port, Sprache aus, Modell oder Paket fehlt.
CANNOT_START = 2
# So lange vor dem Ende darf die Not-Aus-Marke geschrieben sein (`jarvis stop` und das
# Stopp-Skript schreiben sie direkt vor dem Beenden).
MARKER_SECONDS = 10.0


def command_for(part: list[str]) -> list[str]:
    return [sys.executable, "-c", "from jarvis_core.cli.main import app; app()", *part]


def parse_window(text: str) -> tuple[time, time]:
    """ "14:00-22:30" als zwei Uhrzeiten; ValueError, wenn es so nicht aussieht."""
    start, end = (time.fromisoformat(part.strip()) for part in text.split("-"))
    if start >= end:
        raise ValueError("Der Anfang muss vor dem Ende liegen.")
    return start, end


def _stopped_since(moment: float) -> bool:
    try:
        return power.STOP_MARKER.stat().st_mtime >= moment
    except OSError:
        return False


def _tell(text: str) -> None:
    """Sichtbares Fenster unter Windows: das Protokoll der versteckten Wache liest niemand. Als
    eigener Prozess, damit die Wache trotzdem endet und JARVIS neu gestartet werden kann."""
    if sys.platform != "win32":
        return
    script = f"(New-Object -ComObject WScript.Shell).Popup('{text}', 0, 'JARVIS', 48)"
    try:
        subprocess.Popen(  # noqa: S603 - nur feste Texte von hier
            ["powershell.exe", "-NoProfile", "-Command", script],  # noqa: S607
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=power.NO_WINDOW,
        )  # fmt: skip
    except OSError:
        return


def supervise(
    command: list[str],
    name: str,
    audit: AuditLog,
    window: tuple[time, time] | None = None,
    *,
    sleep: Callable[[float], None] = time_module.sleep,
    clock: Callable[[], datetime] = datetime.now,
    tell: Callable[[str], None] = _tell,
) -> bool:
    """Läuft, bis das Programm endgültig aus ist. True: gewollt aus, False: aufgegeben."""
    label = LABELS[name]

    def say(text: str) -> None:
        typer.echo(f"{clock():%H:%M} {text}", err=True)

    def note(decision: str, status: str) -> None:
        audit.record_tool_call(
            channel="system", model="-", tool=f"{name}_neustart", risk="WRITE_LOCAL",
            decision=decision, status=status,
        )  # fmt: skip

    def give_up(text: str) -> bool:
        say(text)
        tell(text)
        return False

    def stays_off(died: float) -> bool:
        if _stopped_since(died - MARKER_SECONDS):
            note("STAY_OFF", "beendet")
            say(f"{label} wurde beendet und bleibt aus.")
            return True
        if window is not None and not window[0] <= clock().time() < window[1]:
            note("STAY_OFF", "zeitfenster")
            say(f"{label} bleibt aus, das Zeitfenster ist zu Ende.")
            return True
        return False

    restarts = 0
    while True:
        child = subprocess.Popen(command)  # noqa: S603 - Befehl aus command_for
        try:
            code = child.wait()
        except KeyboardInterrupt:  # Strg+C erreicht auch das Kind, es räumt noch auf
            child.wait()
            code = 0
        died = time_module.time()
        try:
            if code in DELIBERATE:
                note("STAY_OFF", "beendet")
                say(f"{label} ist beendet.")
                return True
            if stays_off(died):
                return True
            if code == CANNOT_START:
                note("GIVE_UP", "error")
                return give_up(
                    f"{label} startet nicht, und ein neuer Versuch hilft nicht. Der Grund steht "
                    f"am Ende von .jarvis/logs/{LOGS[name]}."
                )
            if restarts == len(WAITS):
                note("GIVE_UP", "error")
                return give_up(
                    f"{label} ist zu oft abgestürzt oder nicht gestartet und bleibt aus. Der Grund "
                    f"steht in .jarvis/logs/{LOGS[name]}. Danach JARVIS von Hand neu starten."
                )
            wait = WAITS[restarts]
            restarts += 1
            note(f"RESTART_{restarts}", "error")
            say(
                f"{label} ist unerwartet zu Ende (Code {code}). Neustart {restarts} "
                f"von {len(WAITS)} in {wait} Sekunden."
            )
            for _ in range(wait):  # in kleinen Schritten: ein Not-Aus gilt auch in der Pause
                sleep(1)
                if stays_off(died):
                    return True
        except KeyboardInterrupt:
            return True
        except (sqlite3.Error, OSError):  # ohne Audit kein Betrieb
            return give_up(
                f"{label} ist abgestürzt und bleibt aus: Das Audit-Log ist nicht beschreibbar."
            )
