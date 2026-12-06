"""Vormachen (M4.14): startet und beendet die Aufnahme eines Ablaufs als eigenen Prozess.

Die Aufnahme (`python -m mcp_servers.input.record`) setzt systemweite Hooks für Maus und
Tastatur. Deshalb gilt (PLAN-M4, Block D): Start nur über die API vom PC selbst (Tray oder
Strg+Alt+R), nie über das Modell; höchstens 2 Minuten; Ereignis `recording` fürs HUD; Not-Aus
beendet den Prozess sofort und verwirft die Aufnahme. Ins Audit kommt nur, dass aufgenommen
wurde und wie es endete, nie Name, Fenster oder Schritte.
"""

import asyncio
import json
import sys
from collections.abc import Callable
from contextlib import suppress
from typing import Any, cast

from jarvis_core.status import StatusBus

RECORD_COMMAND = [sys.executable, "-m", "mcp_servers.input.record"]
RECORD_SECONDS = 120
STOP_WAIT_SECONDS = 5.0


class RecordingError(Exception):
    """Aufnahme geht gerade nicht (deutsche Meldung)."""


class FlowRecording:
    def __init__(self, status: StatusBus, audit: Callable[[str, str], None]) -> None:
        self._status = status
        self._audit = audit  # (Kanal, Ergebnis) -> Audit-Zeile ohne Inhalt
        self._proc: asyncio.subprocess.Process | None = None
        self._watch: asyncio.Task[None] | None = None
        self._killed = False
        self.last: dict[str, Any] | None = None  # Zusammenfassung der letzten Aufnahme

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def start(self, channel: str, extra_args: list[str]) -> None:
        if self.running:
            raise RecordingError("Es läuft schon eine Aufnahme.")
        try:
            proc = await asyncio.create_subprocess_exec(
                *RECORD_COMMAND, "--sekunden", str(RECORD_SECONDS), *extra_args,
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )  # fmt: skip
        except OSError:
            self._audit(channel, "error")
            raise RecordingError("Die Aufnahme ließ sich nicht starten.") from None
        self._proc, self._killed = proc, False
        self._audit(channel, "on")
        self._status.publish("recording", on=True)
        self._watch = asyncio.create_task(self._until_end(proc, channel))

    async def _until_end(self, proc: asyncio.subprocess.Process, channel: str) -> None:
        output = b""
        try:
            if proc.stdout is not None:
                output = await proc.stdout.read()
            await proc.wait()
        finally:
            self.last = _summary(output)
            if self._killed:
                result = "aborted"
            elif self.last.get("ok"):
                result = "saved"
            else:
                result = "empty" if proc.returncode == 0 else "error"
            self._audit(channel, result)
            self._status.publish("recording", on=False)

    async def stop(self) -> dict[str, Any] | None:
        """Beendet die Aufnahme sauber (stdin zu) und wartet auf das Speichern."""
        proc, watch = self._proc, self._watch
        if proc is None or watch is None or not self.running:
            return self.last
        if proc.stdin is not None:
            proc.stdin.close()
        try:
            await asyncio.wait_for(asyncio.shield(watch), STOP_WAIT_SECONDS)
        except TimeoutError:
            self.kill()
            with suppress(Exception):
                await watch
        return self.last

    def kill(self) -> bool:
        """Not-Aus: Prozess sofort beenden, nichts wird gespeichert. Wartet nie."""
        if not self.running or self._proc is None:
            return False
        self._killed = True
        with suppress(ProcessLookupError):
            self._proc.kill()
        return True


def _summary(output: bytes) -> dict[str, Any]:
    """Letzte Zeile der Aufnahme (JSON); Kaputtes zählt als Fehler."""
    lines = output.decode("utf-8", "replace").strip().splitlines()
    try:
        data: object = json.loads(lines[-1]) if lines else None
    except ValueError:
        data = None
    if not isinstance(data, dict):
        return {"ok": False}
    return cast(dict[str, Any], data)
