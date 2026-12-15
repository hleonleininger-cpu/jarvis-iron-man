"""Heartbeat (M7.4) mit Warnungen von sich aus (M7.9) und Anstupser (M7.11).

Alle paar Minuten schaut JARVIS nach, ob etwas ansteht: überschneidende Termine, fällige oder
überfällige Aufgaben, Unwetter am Wohnort. Gibt es nichts Neues, passiert nichts (kein "alles
ruhig"). Jede Meldung kommt je Anlass nur einmal (Schlüssel in `heartbeat.json`, ohne Inhalte).
In der Ruhezeit, im Modus "stumm" und ohne Zuhörer bleibt es still; die Prüfung läuft beim
nächsten Takt wieder. Alles ohne Modell, nur aus echten Werkzeugdaten.
"""

import asyncio
import contextlib
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, cast
from zoneinfo import ZoneInfo

import structlog

from jarvis_core.agent.routinen import guarded
from jarvis_core.config.settings import HeartbeatConfig

log = structlog.get_logger("jarvis.heartbeat")

TZ = ZoneInfo("Europe/Berlin")
KEEP_DAYS = (
    30  # so lange gilt eine Meldung als gesehen (überfällige Aufgaben nicht alle 3 Tage neu)
)
HORIZON = timedelta(hours=36)  # so weit voraus sucht die Kollisionsprüfung
MAX_PER_TICK = 3  # nie ein Schwall von Meldungen auf einmal
MAX_TITLE = 60
STORM_WORDS = ("gewitter", "starker regen", "heftige", "starker schneefall", "gefrierend", "hagel")
WIND_KMH = 60.0
COLD_C = -5.0
HOT_C = 32.0

type Span = tuple[str, datetime, datetime, bool]  # Titel, Beginn, Ende, ganztägig


@dataclass(frozen=True)
class Finding:
    key: str
    text: str


@dataclass
class Data:
    now: datetime
    spans: list[Span] = field(default_factory=lambda: [])
    tasks: dict[str, Any] | None = None  # Antwort von list_notes
    weather: dict[str, Any] | None = None  # Antwort von get_weather
    disziplin: dict[str, Any] | None = None  # Antwort von disziplin_heute (Hausaufgaben)
    home: str | None = None


def _clean(text: object) -> str:
    """Fremdtext (Titel, Wetter) für Meldungen: Steuerzeichen und Zeilenumbrüche raus, gekürzt."""
    return re.sub(r"[\x00-\x1f\x7f\s]+", " ", str(text)).strip()[:MAX_TITLE]


def in_quiet_hours(now: datetime, von: str, bis: str) -> bool:
    start, end = time.fromisoformat(von), time.fromisoformat(bis)
    current = now.timetz().replace(tzinfo=None)
    if start <= end:
        return start <= current < end
    return current >= start or current < end


def _hm(moment: datetime) -> str:
    return f"{moment:%H:%M}"


def collisions(data: Data) -> list[Finding]:
    """Zwei Termine mit Uhrzeit, die sich in den nächsten 36 Stunden überschneiden."""
    timed = sorted(
        (s for s in data.spans if not s[3] and s[2] > data.now and s[1] < data.now + HORIZON),
        key=lambda s: s[1],
    )
    found: list[Finding] = []
    for index, first in enumerate(timed):
        for second in timed[index + 1 :]:
            if second[1] >= first[2]:
                break
            when = "heute" if first[1].date() == data.now.date() else f"am {first[1]:%d.%m.}"
            found.append(
                Finding(
                    f"kollision:{first[1].isoformat()}|{second[1].isoformat()}",
                    f"Warnung: Zwei Termine überschneiden sich {when}: "
                    f"{_clean(first[0])} ({_hm(first[1])}) und "
                    f"{_clean(second[0])} ({_hm(second[1])}).",
                )
            )
    return found


def _open_tasks(data: Data) -> list[dict[str, Any]]:
    tasks = data.tasks
    if tasks is None or tasks.get("ok") is not True:
        return []
    entries: object = tasks.get("eintraege")
    items: list[object] = list(entries) if isinstance(entries, list) else []  # pyright: ignore[reportUnknownArgumentType]
    result: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, dict):
            entry: dict[str, Any] = item  # pyright: ignore[reportUnknownVariableType]
            if isinstance(entry.get("faellig"), str):
                result.append(entry)
    return result


def _due_today_or_late(data: Data) -> list[dict[str, Any]]:
    today = data.now.date().isoformat()
    return [e for e in _open_tasks(data) if str(e["faellig"])[:10] <= today]


def deadlines(data: Data) -> list[Finding]:
    """Aufgaben, die heute fällig oder überfällig sind (je Aufgabe und Fälligkeit einmal)."""
    found: list[Finding] = []
    today = data.now.date().isoformat()
    for entry in _due_today_or_late(data):
        due = str(entry["faellig"])[:10]
        title = _clean(entry.get("text", ""))
        ident = entry.get("id") if entry.get("id") is not None else title
        state = "ist heute fällig" if due == today else f"war am {due[8:10]}.{due[5:7]}. fällig"
        found.append(Finding(f"frist:{ident}:{due}", f"Warnung: Aufgabe „{title}“ {state}."))
    return found


def _open_homework(data: Data) -> list[dict[str, Any]]:
    answer = data.disziplin
    if answer is None or answer.get("ok") is not True:
        return []
    entries: object = answer.get("hausaufgaben")
    items: list[object] = list(entries) if isinstance(entries, list) else []  # pyright: ignore[reportUnknownArgumentType]
    result: list[dict[str, Any]] = []
    for item in items:
        if isinstance(item, dict):
            entry: dict[str, Any] = item  # pyright: ignore[reportUnknownVariableType]
            # Die App legt die Felder unter "v" ab (gemessen 15.12.: {"id", "v": {...}}); ältere
            # oder flache Einträge bleiben lesbar.
            inner: object = entry.get("v")
            if "v" in entry and inner is None:
                continue  # gelöscht (Tombstone der App)
            if isinstance(inner, dict):
                fields = cast("dict[str, Any]", inner)
                entry = {**fields, "id": entry.get("id", fields.get("id"))}
            done = entry.get("done") is True
            if entry.get("id") is not None and not done:
                result.append(entry)
    return result


def homework(data: Data) -> list[Finding]:
    """Disziplin-App (M16.5): neue offene Hausaufgaben (je Eintrag einmal) und fällige."""
    found: list[Finding] = []
    today = data.now.date().isoformat()
    for entry in _open_homework(data):
        title = _clean(f"{entry.get('subject', '')} {entry.get('title', '')}") or "Hausaufgabe"
        due = str(entry.get("due") or "")[:10]
        if due and due <= today:
            state = "ist heute fällig" if due == today else f"war am {due[8:10]}.{due[5:7]}. fällig"
            found.append(
                Finding(
                    f"hausaufgabe-frist:{entry['id']}:{due}",
                    f"Warnung: Hausaufgabe „{title}“ {state}.",
                )
            )
        else:
            found.append(
                Finding(f"hausaufgabe-neu:{entry['id']}", f"Neu in der Disziplin-App: {title}.")
            )
    return found


def _severe(weather: dict[str, Any]) -> str | None:
    condition = str(weather.get("zustand") or "").lower()
    if any(word in condition for word in STORM_WORDS):
        return _clean(weather.get("zustand"))
    wind = weather.get("wind_kmh")
    if isinstance(wind, int | float) and wind >= WIND_KMH:
        return f"Wind mit {wind:.0f} km/h"
    temp = weather.get("temperatur_c")
    if isinstance(temp, int | float) and (temp <= COLD_C or temp >= HOT_C):
        return f"{temp:.0f} Grad"
    return None


def weather_warnings(data: Data) -> list[Finding]:
    weather = data.weather
    if weather is None or weather.get("ok") is not True:
        return []
    reason = _severe(weather)
    if reason is None:
        return []
    place = f" in {data.home}" if data.home else ""
    return [
        Finding(
            f"wetter:{data.now.date().isoformat()}:{reason}",
            f"Warnung: Wetter{place}: {reason}.",
        )
    ]


def nudge(data: Data, idle_hours: int, last_activity: datetime | None) -> Finding | None:
    """Anstupser (M7.11): lange keine Anfrage und es liegt etwas Fälliges an. Einmal am Tag."""
    if idle_hours <= 0 or last_activity is None:
        return None
    if data.now - last_activity < timedelta(hours=idle_hours):
        return None
    pending = _due_today_or_late(data)
    if not pending:
        return None
    count = len(pending)
    return Finding(
        f"anstupser:{data.now.date().isoformat()}",
        f"Kurze Erinnerung: {count} fällige Aufgabe{'n' if count != 1 else ''} "
        f"wartet seit {idle_hours} Stunden ohne Anfrage.",
    )


class HeartbeatState:
    """Welche Meldungen schon gekommen sind: nur Schlüssel und Tag, keine Inhalte."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._seen: dict[str, datetime] = {}
        with contextlib.suppress(OSError, ValueError):
            raw: object = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, dict):
                for key, stamp in raw.items():  # pyright: ignore[reportUnknownVariableType]
                    if isinstance(key, str) and isinstance(stamp, str):
                        self._seen[key] = datetime.fromisoformat(stamp)

    def seen(self, key: str) -> bool:
        return key in self._seen

    def add(self, key: str, now: datetime) -> None:
        self._seen[key] = now
        cutoff = now - timedelta(days=KEEP_DAYS)
        self._seen = {k: v for k, v in self._seen.items() if v >= cutoff}
        data = {k: v.isoformat(timespec="seconds") for k, v in self._seen.items()}
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            temp = self._path.with_suffix(".tmp")
            temp.write_text(json.dumps(data), encoding="utf-8")
            temp.replace(self._path)
        except OSError as exc:
            log.warning("heartbeat_state_failed", error=type(exc).__name__)


class Heartbeat:
    def __init__(
        self,
        config: HeartbeatConfig,
        state: HeartbeatState,
        collect: Callable[[], Awaitable[Data | None]],
        deliver: Callable[[str], None],
        listening: Callable[[], bool],
        quiet: Callable[[], bool] = lambda: False,
        last_activity: Callable[[], datetime | None] = lambda: None,
        patterns: Callable[[datetime], list[Finding]] | None = None,
        now: Callable[[], datetime] = lambda: datetime.now(TZ),
        push: Callable[[str], None] | None = None,
    ) -> None:
        self._config = config
        self._state = state
        self._collect = collect
        self._deliver = deliver
        self._listening = listening
        self._quiet = quiet
        self._last_activity = last_activity
        self._patterns = patterns
        self._patterns_day: date | None = None
        self._now = now
        self._push = push  # Meldung aufs Handy (ADR-030); geht auch ohne Zuhörer hinaus

    @property
    def enabled(self) -> bool:
        return self._config.aktiv

    async def run(self) -> None:
        while True:
            try:
                await guarded(self.tick())
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.warning("heartbeat_failed", error=type(exc).__name__)
            await asyncio.sleep(self._config.minuten * 60)

    async def tick(self) -> int:
        """Eine Prüfung; Anzahl der gemeldeten Warnungen."""
        cfg = self._config
        listening = self._listening()
        if self._quiet() or not (listening or self._push is not None):
            return 0
        if in_quiet_hours(self._now(), cfg.ruhe_von, cfg.ruhe_bis):
            return 0
        data = await self._collect()
        if data is None:  # Quellen gerade belegt
            return 0
        findings: list[Finding] = []
        if cfg.termine:
            findings += collisions(data)
        if cfg.fristen:
            findings += deadlines(data)
        if cfg.wetter:
            findings += weather_warnings(data)
        findings += homework(data)
        pushed = nudge(data, cfg.anstupsen_stunden, self._last_activity())
        if pushed is not None:
            findings.append(pushed)
        if cfg.muster and self._patterns is not None and self._patterns_day != data.now.date():
            self._patterns_day = data.now.date()  # einmal am Tag genügt
            findings += self._patterns(data.now)
        sent = 0
        for finding in findings:
            if self._state.seen(finding.key):
                continue
            if sent >= MAX_PER_TICK:
                break  # der Rest kommt beim nächsten Takt
            if listening:
                self._deliver(finding.text)
            if self._push is not None:
                self._push(finding.text)
            self._state.add(finding.key, data.now)
            sent += 1
            log.info("heartbeat_warned", art=finding.key.split(":", 1)[0])
        return sent
