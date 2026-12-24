"""Geplante Routinen (M7.1, M7.2): Morgenbriefing, Abendrückblick, Wochen-, Monats- und
Jahresrückblick zu festen Uhrzeiten.

Der Planer prüft alle 30 Sekunden, ob eine Routine fällig ist. Verpasste Läufe (Rechner aus,
Modus "stumm", niemand hört zu) werden innerhalb eines Zeitfensters nachgeholt; danach gilt der
Termin als ausgefallen. Den Zeitpunkt des letzten Laufs merkt sich eine kleine JSON-Datei im
Datenordner (ohne Inhalte). Die Texte entstehen ohne Modell aus den echten Werkzeugdaten.
"""

import asyncio
import contextlib
import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import structlog

log = structlog.get_logger("jarvis.routinen")

TZ = ZoneInfo("Europe/Berlin")
POLL_SECONDS = 30.0
DAY_NAMES = ("mo", "di", "mi", "do", "fr", "sa", "so")
ARTS = ("morgen", "abend", "woche", "monat", "jahr", "meeting")
# Wann ein verpasster Lauf noch nachgeholt wird.
CATCH_UP = {
    "morgen": timedelta(hours=12),
    "abend": timedelta(hours=6),
    "woche": timedelta(hours=48),
    "monat": timedelta(hours=48),
    "jahr": timedelta(hours=48),
    "meeting": timedelta(hours=4),
}
DEFAULT_DAYS = {"woche": ("so",)}
WAKE_KEY = "_wecken"  # im Zustand: die zuletzt gesetzte Weckzeit
WAKE_AHEAD = timedelta(hours=36)  # höchstens so weit im Voraus wecken planen
WAKE_MIN_LEAD = timedelta(minutes=3)  # der pc-Server verlangt mindestens 2 Minuten
WAKE_RETRY = timedelta(minutes=10)


async def guarded(work: Awaitable[object]) -> bool:
    """Arbeit ohne Modell (`idle_turn`) weicht einer echten Anfrage und dem Not-Aus: Sie bricht
    nur die Arbeit ab. Das gilt als "belegt" (False), die Schleife läuft weiter. Wird die
    Schleife selbst abgebrochen, geht die Unterbrechung weiter."""
    task = asyncio.ensure_future(work)
    try:
        await task
    except asyncio.CancelledError:
        current = asyncio.current_task()
        if current is not None and current.cancelling() > 0:
            raise
        return False
    return True


@dataclass(frozen=True)
class Routine:
    name: str
    art: str
    zeit: str  # HH:MM, Europe/Berlin
    tage: tuple[str, ...] = ()  # leer = Vorgabe der Art (täglich; Woche: Sonntag)
    wecken: bool = False  # PC vorher aus dem Energiesparmodus wecken (M7.3)
    vorher: int = 10  # so viele Minuten vor der Routine


def _at(day: date, zeit: str) -> datetime:
    hour, minute = zeit.split(":")
    return datetime.combine(day, time(int(hour), int(minute)), TZ)


def _matches(routine: Routine, day: date) -> bool:
    if routine.art == "monat":
        return day.day == 1
    if routine.art == "jahr":
        return (day.month, day.day) == (1, 1)
    days = routine.tage or DEFAULT_DAYS.get(routine.art, DAY_NAMES)
    return DAY_NAMES[day.weekday()] in days


def due_at(routine: Routine, now: datetime, last_run: datetime | None) -> datetime | None:
    """Der planmäßige Zeitpunkt, der jetzt noch zu bedienen ist, sonst None: der letzte
    Termin bis jetzt, wenn danach noch nicht gelaufen wurde und er im Nachholfenster liegt."""
    for back in range(0, 367):
        day = now.date() - timedelta(days=back)
        if not _matches(routine, day):
            continue
        occurrence = _at(day, routine.zeit)
        if occurrence > now:
            continue
        if now - occurrence > CATCH_UP.get(routine.art, timedelta(hours=12)):
            return None
        if last_run is not None and last_run >= occurrence:
            return None
        return occurrence
    return None


def next_at(routine: Routine, now: datetime) -> datetime | None:
    """Der nächste planmäßige Zeitpunkt nach `now` (höchstens zwei Tage voraus gesucht)."""
    for ahead in range(0, 3):
        day = now.date() + timedelta(days=ahead)
        if _matches(routine, day) and _at(day, routine.zeit) > now:
            return _at(day, routine.zeit)
    return None


class RoutineState:
    """Wann welche Routine zuletzt gelaufen ist (nur Name und Zeitpunkt)."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._runs: dict[str, datetime] = {}
        with contextlib.suppress(OSError, ValueError):
            raw: object = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for name, stamp in raw.items():  # pyright: ignore[reportUnknownVariableType]
                    if isinstance(name, str) and isinstance(stamp, str):
                        self._runs[name] = datetime.fromisoformat(stamp)

    def last(self, name: str) -> datetime | None:
        return self._runs.get(name)

    def mark(self, name: str, at: datetime) -> None:
        self._runs[name] = at
        data = {key: value.isoformat(timespec="seconds") for key, value in self._runs.items()}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            temp.replace(self._path)
        except OSError as exc:
            log.warning("routinen_state_failed", error=type(exc).__name__)


class RoutineScheduler:
    def __init__(
        self,
        routines: list[Routine],
        state: RoutineState,
        produce: Callable[[Routine], Awaitable[str | None]],
        deliver: Callable[[Routine, str], None],
        listening: Callable[[], bool],
        quiet: Callable[[], bool] = lambda: False,
        now: Callable[[], datetime] = lambda: datetime.now(TZ),
        poll_seconds: float = POLL_SECONDS,
        arm: Callable[[datetime], Awaitable[bool]] | None = None,
    ) -> None:
        self._routines = routines
        self._state = state
        self._produce = produce
        self._deliver = deliver
        self._listening = listening
        self._quiet = quiet
        self._now = now
        self._poll = poll_seconds
        self._arm = arm
        self._arm_retry: datetime | None = None

    @property
    def enabled(self) -> bool:
        return bool(self._routines)

    async def run(self) -> None:
        while True:
            try:
                await guarded(self.tick())
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("routinen_failed", error=type(exc).__name__)
            await asyncio.sleep(self._poll)

    async def tick(self) -> None:
        """Fällige Routinen ausführen. Ohne Zuhörer oder im Modus "stumm" nichts tun: der Lauf
        bleibt offen und wird im Nachholfenster später erledigt."""
        await self._arm_wake()
        if self._quiet() or not self._listening():
            return
        now = self._now()
        for routine in self._routines:
            if due_at(routine, now, self._state.last(routine.name)) is None:
                continue
            try:
                text = await self._produce(routine)
            except Exception as exc:  # eine kaputte Quelle hält die übrigen Routinen nicht auf
                log.warning("routine_failed", name=routine.name, error=type(exc).__name__)
                continue
            if text is None:  # Quelle gerade belegt: nächster Versuch beim nächsten Takt
                return
            self._deliver(routine, text)
            self._state.mark(routine.name, now)
            log.info("routine_delivered", name=routine.name, art=routine.art)

    def wake_target(self, now: datetime) -> datetime | None:
        """Wann der PC als Nächstes geweckt werden soll: vor der frühesten Routine mit
        `wecken`, die in den nächsten 36 Stunden ansteht und noch genug Vorlauf hat."""
        targets: list[datetime] = []
        for routine in self._routines:
            at = next_at(routine, now) if routine.wecken else None
            if at is None:
                continue
            wake = at - timedelta(minutes=routine.vorher)
            if now + WAKE_MIN_LEAD <= wake <= now + WAKE_AHEAD:
                targets.append(wake)
        return min(targets, default=None)

    async def _arm_wake(self) -> None:
        """Weckzeit setzen (M7.3), einmal je Zeitpunkt; bei Misserfolg frühestens in 10 Minuten
        wieder. Ersetzt der pc-Server eine ältere Weckzeit, gilt immer die nächste."""
        if self._arm is None:
            return
        now = self._now()
        target = self.wake_target(now)
        if target is None or self._state.last(WAKE_KEY) == target:
            return
        if self._arm_retry is not None and now < self._arm_retry:
            return
        try:
            armed = await self._arm(target)
        except Exception as exc:  # Server startet nicht, Zeitüberschreitung: Routinen laufen weiter
            log.warning("wake_failed", error=type(exc).__name__)
            armed = False
        if armed:
            self._state.mark(WAKE_KEY, target)
            log.info("wake_armed")
        else:
            self._arm_retry = now + WAKE_RETRY
