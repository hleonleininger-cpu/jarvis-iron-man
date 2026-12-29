"""Heartbeat (M7.4) mit Warnungen von sich aus (M7.9) und Anstupser (M7.11).

Alle paar Minuten schaut JARVIS nach, ob etwas ansteht: überschneidende Termine, fällige oder
überfällige Aufgaben, Unwetter am Wohnort. Gibt es nichts Neues, passiert nichts (kein "alles
ruhig"). Jede Meldung kommt je Anlass nur einmal (Schlüssel in `heartbeat.json`, ohne Inhalte).
In der Ruhezeit, im Modus "stumm" und ohne Zuhörer bleibt es still; die Prüfung läuft beim
nächsten Takt wieder. Alles ohne Modell, nur aus echten Werkzeugdaten.

Disziplin-App (ADR-059): alle `disziplin_stunden` gesprochen, was dort noch offen ist. Nur an
Sprachclients, nie aufs Handy; verpasste Erinnerungen werden nicht nachgeholt.
"""

import asyncio
import contextlib
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import structlog

from jarvis_core.agent import befehle
from jarvis_core.agent.routinen import guarded
from jarvis_core.config.settings import HeartbeatConfig

log = structlog.get_logger("jarvis.heartbeat")

TZ = ZoneInfo("Europe/Berlin")
KEEP_DAYS = (
    30  # so lange gilt eine Meldung als gesehen (überfällige Aufgaben nicht alle 3 Tage neu)
)
HORIZON = timedelta(hours=36)  # so weit voraus sucht die Kollisionsprüfung
SITE_GAP = timedelta(minutes=20)  # so lange gilt die Seite der Disziplin-App noch als offen
MAX_PER_TICK = 3  # nie ein Schwall von Meldungen auf einmal
MAX_TITLE = 60
DISCIPLINE_KEY = "disziplin"
SLACK = timedelta(minutes=1)  # ein Takt, der knapp zu früh kommt, zählt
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
    ziele: dict[str, Any] | None = None  # Antwort von disziplin_lesen "ziele" (ADR-059)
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
            if second[:3] == first[:3]:  # derselbe Termin in zwei Kalendern
                continue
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


def homework(data: Data) -> list[Finding]:
    """Disziplin-App (M16.5): neue offene Hausaufgaben (je Eintrag einmal) und fällige."""
    found: list[Finding] = []
    today = data.now.date().isoformat()
    for entry in befehle.open_homework(data.disziplin) or []:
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


def _severe(weather: dict[str, Any]) -> tuple[str, str] | None:
    """(Art, Text). Die Art bleibt gleich, wenn sich nur Grad oder km/h ändern: sonst käme
    dieselbe Warnung den ganzen Tag neu."""
    condition = str(weather.get("zustand") or "").lower()
    if any(word in condition for word in STORM_WORDS):
        return condition, _clean(weather.get("zustand"))
    wind = weather.get("wind_kmh")
    if isinstance(wind, int | float) and wind >= WIND_KMH:
        return "wind", f"Wind mit {wind:.0f} km/h"
    temp = weather.get("temperatur_c")
    if isinstance(temp, int | float) and (temp <= COLD_C or temp >= HOT_C):
        return "kälte" if temp <= COLD_C else "hitze", f"{temp:.0f} Grad"
    return None


def weather_warnings(data: Data) -> list[Finding]:
    weather = data.weather
    if weather is None or weather.get("ok") is not True:
        return []
    severe = _severe(weather)
    if severe is None:
        return []
    kind, reason = severe
    place = f" in {data.home}" if data.home else ""
    return [
        Finding(
            f"wetter:{data.now.date().isoformat()}:{kind}",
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
        f"Kurze Erinnerung: {count} fällige "
        f"{'Aufgaben warten' if count != 1 else 'Aufgabe wartet'} seit {idle_hours} Stunden "
        "ohne Anfrage.",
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

    def last(self, key: str) -> datetime | None:
        return self._seen.get(key)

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


class DisciplineSite:
    """Wann die Seite der Disziplin-App im Browser aufgehen darf, damit sich keine Tabs stapeln: auf
    "Status" höchstens alle 20 Minuten, mit der Erinnerung einmal am Tag, nie in der Ruhezeit."""

    def __init__(
        self, config: HeartbeatConfig, now: Callable[[], datetime] = lambda: datetime.now(TZ)
    ) -> None:
        self.name = config.disziplin_seite.strip()
        self._config = config
        self._now = now
        self._opened: datetime | None = None
        self._reminded: date | None = None

    def claim(self, reminder: bool = False) -> bool:
        """Jetzt öffnen? Ein Ja zählt als geöffnet."""
        now = self._now()
        if not self.name or in_quiet_hours(now, self._config.ruhe_von, self._config.ruhe_bis):
            return False
        if self._opened is not None and now - self._opened < SITE_GAP:
            return False
        if reminder:
            if self._reminded == now.date():
                return False
            self._reminded = now.date()
        self._opened = now
        return True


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
        speak: Callable[[str], None] | None = None,
        voice: Callable[[], bool] = lambda: False,
        address: str = "Master",
        show: Callable[[], Awaitable[None]] | None = None,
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
        self._show = show  # Seite der Disziplin-App öffnen, wenn erinnert wurde
        self._speak = speak  # nur an Sprachclients (ADR-059)
        self._voice = voice
        self._address = address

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
        if not cfg.disziplin_stunden:  # sonst nennt die Erinnerung sie schon (ADR-059)
            findings += homework(data)
        pushed = nudge(data, cfg.anstupsen_stunden, self._last_activity())
        if pushed is not None:
            findings.append(pushed)
        patterns: list[Finding] | None = None
        if cfg.muster and self._patterns is not None and self._patterns_day != data.now.date():
            patterns = self._patterns(data.now)
            findings += patterns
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
        if patterns is not None and all(self._state.seen(p.key) for p in patterns):
            self._patterns_day = data.now.date()  # einmal am Tag genügt
        reminded = self._remind_discipline(data)
        if reminded and self._show is not None:
            await self._show()
        return sent + reminded

    def _remind_discipline(self, data: Data) -> int:
        """Gemerkt wird nur, wann zuletzt gesprochen wurde, nie was offen war."""
        hours = self._config.disziplin_stunden
        if hours <= 0 or self._speak is None or not self._voice():
            return 0
        last = self._state.last(DISCIPLINE_KEY)
        if last is not None and data.now - last < timedelta(hours=hours) - SLACK:
            return 0
        text = befehle.discipline_reminder(data.ziele, data.disziplin, data.now, self._address)
        if text is None:
            return 0
        self._speak(text)
        self._state.add(DISCIPLINE_KEY, data.now)
        log.info("heartbeat_warned", art=DISCIPLINE_KEY)
        return 1
