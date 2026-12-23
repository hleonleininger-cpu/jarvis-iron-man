"""Serientermine (RFC 5545, RRULE) in einzelne Termine auflösen.

iCloud erledigt das selbst; eine .ics-Datei wie die von Google enthält nur die Regel. Abgedeckt ist,
was Kalender-Apps anbieten. Jede andere Regel wird nicht geraten: der Termin bleibt mit
`unexpanded` stehen, und die Antwort weist darauf hin.
"""

import calendar
import dataclasses
import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from mcp_servers.calendar.caldav import overlaps, sort_key
from mcp_servers.calendar.ics import Component, Event, parse_components, to_value
from mcp_servers.calendar.timeutil import TZ

DAYS = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
KNOWN = {"FREQ", "INTERVAL", "COUNT", "UNTIL", "BYDAY", "BYMONTHDAY", "BYMONTH", "BYSETPOS", "WKST"}
_BYDAY = re.compile(r"^([+-]?[1-5])?(MO|TU|WE|TH|FR|SA|SU)$")
MAX_PERIODS = 40_000  # täglich über 100 Jahre; schützt vor unsinnigen Regeln


@dataclass(frozen=True)
class _Rule:
    freq: str
    interval: int
    count: int | None
    until: datetime | date | None
    weekdays: tuple[tuple[int, int], ...]  # (der Wievielte oder 0 = jeder, Wochentag)
    month_days: tuple[int, ...]
    months: tuple[int, ...]
    positions: tuple[int, ...]
    week_start: int


def _numbers(parts: dict[str, str], key: str, limit: int) -> tuple[int, ...]:
    values = tuple(int(v) for v in parts.get(key, "").split(",") if v)
    if any(v == 0 or abs(v) > limit for v in values):
        raise ValueError(key)
    return values


def _parse(text: str, zone: ZoneInfo) -> _Rule:
    """Regel lesen; ValueError bei allem, was hier nicht sicher aufgelöst werden kann."""
    parts = dict(p.split("=", 1) for p in text.strip().upper().split(";") if p)
    freq, interval = parts.get("FREQ", ""), int(parts.get("INTERVAL", "1"))
    if set(parts) - KNOWN or freq not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY") or interval < 1:
        raise ValueError("unbekannte Regel")
    weekdays: list[tuple[int, int]] = []
    for item in (v for v in parts.get("BYDAY", "").split(",") if v):
        match = _BYDAY.match(item)
        if match is None:
            raise ValueError("BYDAY")
        weekdays.append((int(match.group(1) or 0), DAYS.index(match.group(2))))
    months = _numbers(parts, "BYMONTH", 12)
    ordinal = any(n for n, _ in weekdays)
    if (ordinal and freq in ("DAILY", "WEEKLY")) or any(m < 0 for m in months):
        raise ValueError("unzulässig")
    if weekdays and freq == "YEARLY" and not months:
        raise ValueError("Wochentage je Jahr")
    until = to_value(parts["UNTIL"], {"TZID": zone.key}) if "UNTIL" in parts else None
    count = int(parts["COUNT"]) if "COUNT" in parts else None
    if "UNTIL" in parts and until is None:
        raise ValueError("UNTIL")
    return _Rule(
        freq, interval, count, until, tuple(weekdays), _numbers(parts, "BYMONTHDAY", 31), months,
        _numbers(parts, "BYSETPOS", 366), DAYS.index(parts.get("WKST", "MO")),
    )  # fmt: skip


def _month(rule: _Rule, year: int, month: int, day: int) -> list[date]:
    """Tage eines Monats, die zur Regel passen; ohne Angabe der Tag des ersten Termins."""
    length = calendar.monthrange(year, month)[1]
    wanted = rule.month_days or (() if rule.weekdays else (day,))
    found: list[date] = []
    for number in range(1, length + 1):
        current = date(year, month, number)
        if wanted and not {number, number - length - 1} & set(wanted):
            continue
        # 0 = jeder, dann der Wievielte von vorn und von hinten
        places = (0, (number - 1) // 7 + 1, -((length - number) // 7 + 1))
        if rule.weekdays and not any(
            weekday == current.weekday() and n in places for n, weekday in rule.weekdays
        ):
            continue
        found.append(current)
    return found


def _periods(rule: _Rule, first: date) -> Iterator[tuple[date, list[date]]]:
    """Je Tag, Woche, Monat oder Jahr der Regel: Beginn und passende Tage, aufsteigend."""
    for step in range(MAX_PERIODS):
        jump = step * rule.interval
        if rule.freq == "DAILY":
            begin = first + timedelta(days=jump)
            matches = (
                (not rule.months or begin.month in rule.months)
                and (not rule.weekdays or begin.weekday() in {d for _, d in rule.weekdays})
                and (not rule.month_days or begin in _month(rule, begin.year, begin.month, 0))
            )
            days = [begin] if matches else []
        elif rule.freq == "WEEKLY":
            monday = first - timedelta(days=(first.weekday() - rule.week_start) % 7)
            begin = monday + timedelta(weeks=jump)
            wanted = {d for _, d in rule.weekdays} or {first.weekday()}
            week = [begin + timedelta(days=i) for i in range(7)]
            days = [d for d in week if d.weekday() in wanted]
            days = [d for d in days if not rule.months or d.month in rule.months]
        elif rule.freq == "MONTHLY":
            years, month = divmod(first.month - 1 + jump, 12)
            begin = date(first.year + years, month + 1, 1)
            fits = not rule.months or begin.month in rule.months
            days = _month(rule, begin.year, begin.month, first.day) if fits else []
        else:
            begin = date(first.year + jump, 1, 1)
            every = range(1, 13) if rule.month_days else (first.month,)
            days = [d for m in sorted(rule.months or every)
                    for d in _month(rule, begin.year, m, first.day)]  # fmt: skip
        if rule.positions:
            picked = {p - 1 if p > 0 else len(days) + p for p in rule.positions}
            days = [d for i, d in enumerate(days) if i in picked]
        yield begin, days
    raise ValueError("Regel ohne Ende")


def _starts(part: Component, first: datetime | date, last_day: date) -> Iterator[datetime | date]:
    """Alle Anfänge der Serie bis `last_day`, die Uhrzeit in der Zeitzone des Termins."""
    rule = _parse(part.rrule or "", part.zone)
    local = first.astimezone(part.zone) if isinstance(first, datetime) else first
    first_day = local.date() if isinstance(local, datetime) else local
    count = 0
    try:
        for begin, days in _periods(rule, first_day):
            if begin > last_day:
                return
            for day in days:
                if day < first_day:
                    continue
                if isinstance(local, datetime):
                    start = datetime.combine(day, local.time(), part.zone)
                    value = start.astimezone(UTC).astimezone(TZ)
                else:
                    start = value = day
                count += 1
                if _after(start, rule.until) or (rule.count is not None and count > rule.count):
                    return
                yield value
    except OverflowError:  # Jahr 9999
        return


def _after(start: datetime | date, until: datetime | date | None) -> bool:
    if until is None:
        return False
    if isinstance(start, datetime) and isinstance(until, datetime):
        return start > until
    day = start.date() if isinstance(start, datetime) else start
    return day > (until.date() if isinstance(until, datetime) else until)


def _single(event: Event, part: Component, start: datetime | date) -> Event:
    """Ein Termin der Serie mit derselben Dauer wie der erste."""
    end: datetime | date | None = None
    if isinstance(start, datetime):
        if isinstance(event.start, datetime) and isinstance(event.end, datetime):
            length = event.end.astimezone(part.zone) - event.start.astimezone(part.zone)
            end = (start.astimezone(part.zone) + length).astimezone(TZ)
    elif not isinstance(event.start, datetime) and not isinstance(event.end, datetime | None):
        end = start + (event.end - event.start)
    return dataclasses.replace(event, start=start, end=end, unexpanded=False, recurring=True)


def expand(ics_blocks: list[str], time_min: datetime, time_max: datetime) -> list[Event]:
    """Alle Termine im Fenster; Ausnahmen, verschobene und abgesagte Tage sind berücksichtigt."""
    parts = parse_components(ics_blocks)
    replaced = {(p.uid, p.recurrence_id) for p in parts if p.recurrence_id is not None}
    found: list[Event] = []
    for part in parts:
        event = part.event()
        if event is None:
            continue
        if part.rrule is None and not part.rdates:
            found.append(event)
            continue
        try:
            last_day = time_max.astimezone(TZ).date()
            own = [event.start] if part.rrule is None else _starts(part, event.start, last_day)
            series = {*part.rdates, *own}
        except ValueError:
            found.append(event)
            continue
        found += [
            _single(event, part, start)
            for start in series
            if start not in part.exdates and (part.uid, start) not in replaced
        ]
    return sorted((e for e in found if overlaps(e, time_min, time_max)), key=sort_key)
