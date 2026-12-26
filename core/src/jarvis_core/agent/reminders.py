"""Erinnerungen zustellen (ADR-013): fragt die MCP-Server mit `reminders` regelmäßig nach fälligen
Erinnerungen und verteilt sie an alle, die gerade zuhören (Web-Oberfläche, CLI-Dialog).

Abgeholt wird nur, wenn mindestens jemand zuhört: das Abholen markiert eine Erinnerung als
zugestellt, ohne Zuhörer ginge sie verloren. Die Verbindung zu den Servern bleibt offen, solange
der Wächter läuft (eigener Hub, unabhängig von den Chat-Anfragen).
"""

import asyncio
import contextlib
import time
from collections import deque
from collections.abc import Callable, Generator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import structlog

from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.mcp_hub import McpHub
from jarvis_core.policy import RiskClass

log = structlog.get_logger("jarvis.reminders")

POLL_SECONDS = 5.0  # Timer (M4.13) sollen höchstens wenige Sekunden zu spät klingeln
RETRY_SECONDS = 60.0  # nach einem Fehler (Server abgestürzt, Datei gesperrt)
MAX_TEXT_LENGTH = 300
RECENT_MAX = 50  # Meldungen, die ein Kurzbefehl (M8.4) noch nachträglich abholen kann
REMOTE_SECONDS = 600.0  # so lange gilt ein Handy als Zuhörer, nachdem es zuletzt nachgefragt hat


@dataclass(frozen=True)
class Reminder:
    id: int
    text: str
    when: str  # JJJJ-MM-TTTHH:MM, Europe/Berlin


def _as_dict(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    mapping: dict[str, Any] = value  # pyright: ignore[reportUnknownVariableType]
    return mapping


def parse_reminders(data: object) -> list[Reminder]:
    """Antwort des Abhol-Werkzeugs -> Erinnerungen; Unlesbares wird übersprungen."""
    raw_entries = _as_dict(data).get("erinnerungen")
    entries: list[object] = (
        list(raw_entries)  # pyright: ignore[reportUnknownArgumentType]
        if isinstance(raw_entries, list)
        else []
    )
    result: list[Reminder] = []
    for raw in entries:
        entry = _as_dict(raw)
        note_id, text, when = entry.get("id"), entry.get("text"), entry.get("zeitpunkt")
        if isinstance(note_id, int) and isinstance(text, str) and isinstance(when, str):
            result.append(Reminder(note_id, text[:MAX_TEXT_LENGTH], when))
    return result


def _delivered(data: object) -> bool:
    return bool(parse_reminders(data))


class ReminderWatcher:
    def __init__(
        self,
        servers: dict[str, McpServerConfig],
        audit: AuditLog,
        log_dir: Path | None = None,
        poll_seconds: float = POLL_SECONDS,
        quiet: Callable[[], bool] | None = None,
    ) -> None:
        self._servers = {name: cfg for name, cfg in servers.items() if cfg.reminders}
        self._audit = audit
        self._log_dir = log_dir
        self._poll = poll_seconds
        self._listeners: set[asyncio.Queue[Reminder]] = set()
        # Modus (M6.8): solange `quiet` wahr ist, holt der Wächter nur Timer ab. Die übrigen
        # Erinnerungen bleiben unzugestellt beim Server (nichts geht verloren, auch nicht bei
        # einem Neustart) und kommen nach dem Modus.
        self._quiet = quiet
        # Meldungsprotokoll für Geräte ohne offene Verbindung (M8.4): das iPhone fragt per
        # Kurzbefehl nach `nach=<id>`. Kein Push über fremde Server (ADR-003), nur lokal.
        self._recent: deque[tuple[int, Reminder]] = deque(maxlen=RECENT_MAX)
        self._counter = 0
        self._remote_seen = float("-inf")

    @property
    def enabled(self) -> bool:
        return bool(self._servers)

    @property
    def listening(self) -> bool:
        return bool(self._listeners) or time.monotonic() - self._remote_seen < REMOTE_SECONDS

    def touch_remote(self) -> None:
        """Ein Handy hat nachgefragt: Erinnerungen und Routinen laufen weiter, auch ohne HUD."""
        self._remote_seen = time.monotonic()

    def recent(self, after: int) -> tuple[int, list[tuple[int, Reminder]]]:
        """Meldungen mit größerer Nummer als `after`; dazu die höchste vergebene Nummer."""
        return self._counter, [(n, r) for n, r in self._recent if n > after]

    def _deliver(self, reminder: Reminder) -> None:
        self._counter += 1
        self._recent.append((self._counter, reminder))
        for queue in list(self._listeners):
            queue.put_nowait(reminder)

    def announce(self, text: str) -> None:
        """Eine Meldung ohne Erinnerung dahinter (Routinen, Warnungen) an alle Zuhörer."""
        self._deliver(Reminder(0, text[:MAX_TEXT_LENGTH], ""))

    @contextlib.contextmanager
    def listen(self) -> Generator[asyncio.Queue[Reminder]]:
        """Zuhören, solange der with-Block läuft; liefert eine Queue mit Erinnerungen."""
        queue: asyncio.Queue[Reminder] = asyncio.Queue()
        self._listeners.add(queue)
        try:
            yield queue
        finally:
            self._listeners.discard(queue)

    async def run(self) -> None:
        """Läuft bis zum Abbruch; Fehler führen zu einem neuen Versuch, nie zum Ende."""
        while self.enabled:
            try:
                async with McpHub(self._servers, self._audit, "-", log_dir=self._log_dir) as hub:
                    while True:
                        if self.listening:
                            await self._poll_once(hub)
                        await asyncio.sleep(self._poll)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("reminders_failed", error=type(exc).__name__)
                await asyncio.sleep(RETRY_SECONDS)

    async def _poll_once(self, hub: McpHub) -> None:
        for server, cfg in self._servers.items():
            if cfg.reminders is None:
                continue
            data = await hub.call_internal(
                server,
                cfg.reminders,
                RiskClass.WRITE_LOCAL,
                worth_recording=_delivered,
                args={"nur_timer": True} if self._quiet is not None and self._quiet() else None,
            )
            reminders = parse_reminders(data)
            for reminder in reminders:
                log.info("reminder_delivered", server=server, listeners=len(self._listeners))
                self._deliver(reminder)
            if reminders:
                await self._confirm(hub, server, cfg.reminders, [r.id for r in reminders])

    async def _confirm(self, hub: McpHub, server: str, tool: str, ids: list[int]) -> None:
        """Erst nach der Zustellung an die Zuhörer sagt der Server "angesagt" (J-020). Gelingt das
        nicht, kommt die Erinnerung nach kurzer Zeit noch einmal: lieber doppelt als verloren."""
        try:
            await hub.call_internal(
                server, tool, RiskClass.WRITE_LOCAL, worth_recording=lambda _: False,
                args={"bestaetigt": ids},
            )  # fmt: skip
        except Exception as exc:
            log.warning("reminder_confirm_failed", error=type(exc).__name__)
