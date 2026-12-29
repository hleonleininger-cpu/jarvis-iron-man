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
from dataclasses import dataclass, replace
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
# Das Abhol-Werkzeug der Notizen: nur was von dort kommt, hat Master selbst gestellt (Wecker,
# Timer, Erinnerungen). Alles andere meldet sich von selbst.
OWN_TOOL = "take_due_reminders"
MAX_RESTING = 16
REMOTE_SECONDS = 600.0  # so lange gilt ein Handy als Zuhörer, nachdem es zuletzt nachgefragt hat


@dataclass(frozen=True)
class Reminder:
    id: int
    text: str
    when: str  # JJJJ-MM-TTTHH:MM, Europe/Berlin
    own: bool = False  # selbst gestellt: klingelt auch in der Ruhe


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
        self._voices: set[asyncio.Queue[Reminder]] = set()  # davon Sprachclients (ADR-059)
        # Sprachclients in der Ruhe nach "Gute Nacht" (ADR-023): Kennung ihres Stroms
        self._kennungen: dict[asyncio.Queue[Reminder], str] = {}
        self._resting: dict[str, None] = {}
        # Modus (M6.8): solange `quiet` wahr ist, holt der Wächter nur Timer ab. Die übrigen
        # Erinnerungen bleiben unzugestellt beim Server (nichts geht verloren, auch nicht bei
        # einem Neustart) und kommen nach dem Modus.
        self._quiet = quiet
        # Meldungsprotokoll für Geräte ohne offene Verbindung (M8.4): das iPhone fragt per
        # Kurzbefehl nach `nach=<id>`. Kein Push über fremde Server (ADR-003), nur lokal.
        self._recent: deque[tuple[int, Reminder]] = deque(maxlen=RECENT_MAX)
        self._counter = 0
        self._remote_seen = float("-inf")
        # J-020: Bestätigt wird erst, was ein Zuhörer wirklich genommen hat (`taken`), und nur bei
        # Servern, die das verlangen. Ohne das holt sie nach kurzer Zeit noch einmal ab.
        self._unconfirmed: dict[Reminder, str] = {}  # -> Server
        self._to_confirm: dict[str, set[int]] = {}  # Server -> Nummern
        self._taken = asyncio.Event()

    @property
    def enabled(self) -> bool:
        return bool(self._servers)

    @property
    def listening(self) -> bool:
        return bool(self._listeners) or time.monotonic() - self._remote_seen < REMOTE_SECONDS

    @property
    def voice_listening(self) -> bool:
        """Hört gerade ein Sprachclient zu? HUD und Handy zählen hier nicht, ruhende auch nicht."""
        return any(self._awake(queue) for queue in self._voices)

    @property
    def attentive(self) -> bool:
        """Darf etwas, das von selbst kommt, jetzt als zugestellt gelten?"""
        awake = any(self._awake(queue) for queue in self._listeners)
        return awake or time.monotonic() - self._remote_seen < REMOTE_SECONDS

    def _awake(self, queue: asyncio.Queue[Reminder]) -> bool:
        return self._kennungen.get(queue) not in self._resting

    def set_resting(self, kennung: str, on: bool) -> None:
        self._resting.pop(kennung, None)
        if on:
            self._resting[kennung] = None
            while len(self._resting) > MAX_RESTING:  # abgestürzte Clients sammeln sich nicht
                del self._resting[next(iter(self._resting))]

    def speak(self, text: str) -> None:
        """Nur an Sprachclients (ADR-059): kein Eintrag im Meldungsprotokoll fürs Handy, und wer
        gerade nicht zuhört, bekommt es auch später nicht."""
        for queue in list(self._voices):
            if self._awake(queue):
                queue.put_nowait(Reminder(0, text[:MAX_TEXT_LENGTH], ""))

    def touch_remote(self) -> None:
        """Ein Handy hat nachgefragt: Erinnerungen und Routinen laufen weiter, auch ohne HUD."""
        self._remote_seen = time.monotonic()

    def recent(self, after: int) -> tuple[int, list[tuple[int, Reminder]]]:
        """Meldungen mit größerer Nummer als `after`; dazu die höchste vergebene Nummer."""
        return self._counter, [(n, r) for n, r in self._recent if n > after]

    def _deliver(self, reminder: Reminder) -> None:
        # Noch einmal abgeholt (niemand hatte sie genommen): fürs Handy nicht doppelt führen.
        if reminder not in self._unconfirmed or all(r != reminder for _, r in self._recent):
            self._counter += 1
            self._recent.append((self._counter, reminder))
        for queue in list(self._listeners):
            if reminder.own or self._awake(queue):
                queue.put_nowait(reminder)

    def taken(self, reminder: Reminder) -> None:
        """Ein Zuhörer hat die Meldung wirklich weitergegeben (gesendet, ausgegeben, abgeholt)."""
        server = self._unconfirmed.pop(reminder, None)
        if server is not None:
            self._to_confirm.setdefault(server, set()).add(reminder.id)
            self._taken.set()

    def announce(self, text: str) -> None:
        """Eine Meldung ohne Erinnerung dahinter (Routinen, Warnungen) an alle Zuhörer."""
        self._deliver(Reminder(0, text[:MAX_TEXT_LENGTH], ""))

    @contextlib.contextmanager
    def listen(self, spoken: bool = False, kennung: str = "") -> Generator[asyncio.Queue[Reminder]]:
        """Zuhören, solange der with-Block läuft; liefert eine Queue mit Erinnerungen."""
        queue: asyncio.Queue[Reminder] = asyncio.Queue()
        self._listeners.add(queue)
        if kennung:
            self._kennungen[queue] = kennung
        if spoken:
            self._voices.add(queue)
        try:
            yield queue
        finally:
            self._listeners.discard(queue)
            self._voices.discard(queue)
            self._kennungen.pop(queue, None)

    async def run(self) -> None:
        """Läuft bis zum Abbruch; Fehler führen zu einem neuen Versuch, nie zum Ende."""
        while self.enabled:
            try:
                async with McpHub(self._servers, self._audit, "-", log_dir=self._log_dir) as hub:
                    while True:
                        await self._confirm_taken(hub)
                        if self.listening:
                            await self._poll_once(hub)
                        with contextlib.suppress(TimeoutError):
                            await asyncio.wait_for(self._taken.wait(), self._poll)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("reminders_failed", error=type(exc).__name__)
                await asyncio.sleep(RETRY_SECONDS)

    async def _poll_once(self, hub: McpHub) -> None:
        for server, cfg in self._servers.items():
            if cfg.reminders is None:
                continue
            if cfg.reminders != OWN_TOOL and not self.attentive:
                continue  # bleibt beim Server, nicht zugestellt
            data = await hub.call_internal(
                server,
                cfg.reminders,
                RiskClass.WRITE_LOCAL,
                worth_recording=_delivered,
                args={"nur_timer": True} if self._quiet is not None and self._quiet() else None,
            )
            confirmable = _as_dict(data).get("bestaetigen") is True
            for reminder in parse_reminders(data):
                reminder = replace(reminder, own=cfg.reminders == OWN_TOOL)
                log.info("reminder_delivered", server=server, listeners=len(self._listeners))
                if confirmable:
                    self._unconfirmed[reminder] = server
                self._deliver(reminder)

    async def _confirm_taken(self, hub: McpHub) -> None:
        """Erst nach der Übergabe an einen Zuhörer sagt der Server "angesagt" (J-020). Gelingt das
        nicht, kommt die Erinnerung nach kurzer Zeit noch einmal: lieber doppelt als verloren."""
        self._taken.clear()
        pending, self._to_confirm = self._to_confirm, {}
        for server, ids in pending.items():
            tool = self._servers[server].reminders
            assert tool is not None
            try:
                await hub.call_internal(
                    server, tool, RiskClass.WRITE_LOCAL, worth_recording=lambda _: False,
                    args={"bestaetigt": sorted(ids)},
                )  # fmt: skip
            except Exception as exc:
                log.warning("reminder_confirm_failed", error=type(exc).__name__)
