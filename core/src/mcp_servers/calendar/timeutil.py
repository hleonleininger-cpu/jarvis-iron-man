"""Zeitfenster und Termin-Zeiten (Europe/Berlin, sommerzeitsicher über zoneinfo)."""

import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Berlin")
WEEKDAYS = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
MAX_RANGE_DAYS = 92  # ein Quartal; größere Abfragen sind für iCloud teuer und fürs Modell nutzlos


def start_of_day(day: date) -> datetime:
    return datetime.combine(day, time(), tzinfo=TZ)


def resolve_window(zeitraum: str, now: datetime) -> tuple[datetime, datetime, str]:
    """Löst heute/morgen/übermorgen/woche/nächste woche, ein Datum oder 'von/bis' (inklusive)
    in [timeMin, timeMax) auf.

    'woche' = ab heute 00:00 bis zum Ende der laufenden Kalenderwoche (Sonntag 24 Uhr);
    'nächste woche' = Montag bis Sonntag der folgenden Kalenderwoche.
    """
    today = now.astimezone(TZ).date()
    key = zeitraum.strip().lower()
    if key in ("heute", "today"):
        return start_of_day(today), start_of_day(today + timedelta(days=1)), "heute"
    if key in ("morgen", "tomorrow"):
        d = today + timedelta(days=1)
        return start_of_day(d), start_of_day(d + timedelta(days=1)), "morgen"
    if key in ("übermorgen", "uebermorgen"):
        d = today + timedelta(days=2)
        return start_of_day(d), start_of_day(d + timedelta(days=1)), "übermorgen"
    monday = today + timedelta(days=7 - today.weekday())
    if key in ("woche", "week", "diese woche"):
        return start_of_day(today), start_of_day(monday), "woche"
    if key in ("nächste woche", "naechste woche", "next week"):
        return start_of_day(monday), start_of_day(monday + timedelta(days=7)), "nächste woche"
    try:
        if "/" in key:
            first, last = (date.fromisoformat(part.strip()) for part in key.split("/", 1))
        else:
            first = last = date.fromisoformat(key)
    except ValueError:
        raise ValueError(
            "Unbekannter Zeitraum. Erlaubt: heute, morgen, übermorgen, woche, nächste woche, "
            "JJJJ-MM-TT oder JJJJ-MM-TT/JJJJ-MM-TT."
        ) from None
    if last < first:
        raise ValueError("Das Enddatum liegt vor dem Startdatum.")
    if (last - first).days >= MAX_RANGE_DAYS:
        raise ValueError(f"Der Zeitraum darf höchstens {MAX_RANGE_DAYS} Tage umfassen.")
    return start_of_day(first), start_of_day(last + timedelta(days=1)), key


_RELATIVE = re.compile(
    r"^(heute|morgen|übermorgen|uebermorgen)[ ,T]+(\d{1,2})(?::(\d{2}))?(?: ?uhr)?$", re.IGNORECASE
)
_DAY_OFFSET = {"heute": 0, "morgen": 1, "übermorgen": 2, "uebermorgen": 2}


def _relative(text: str) -> str:
    """'morgen 15:00' oder 'morgen um 15 Uhr' als ISO-Zeit. Das kleine Modell lieferte das
    statt des geforderten Datums (Eval calendar-create-yes: 3 von 6). Nur mit Tageswort und
    Uhrzeit; alles andere bleibt unverändert und wird wie bisher geprüft."""
    match = _RELATIVE.match(re.sub(r"\bum\b", " ", text).strip())
    if match is None:
        return text
    day = datetime.now(TZ).date() + timedelta(days=_DAY_OFFSET[match.group(1).casefold()])
    hour, minute = int(match.group(2)), int(match.group(3) or 0)
    if hour > 23 or minute > 59:
        return text
    return f"{day.isoformat()}T{hour:02d}:{minute:02d}"


_GLUED = re.compile(r"^(\d{4}-\d{2}-\d{2})[ T]?(\d{1,2}:\d{2}(?::\d{2})?)$")


def normalize_when(text: str) -> str:
    """Zeitangabe des Modells in ISO bringen ('morgen 15:00', '2026-12-2115:00'); sonst
    unverändert."""
    return _glued(_relative(text))


def _glued(text: str) -> str:
    """'2026-12-2115:00' (ohne T) und '2026-12-21 15:00': das Modell las 'JJJJ-MM-TTTHH:MM' aus der
    Werkzeugbeschreibung wörtlich und ließ das T weg (Eval calendar-create-yes, Ursache der
    Fehlschläge). Sonst unverändert."""
    match = _GLUED.match(text)
    if match is None:
        return text
    clock = match.group(2)
    return f"{match.group(1)}T{clock.zfill(len(clock) + (1 if clock.index(':') == 1 else 0))}"


def parse_when(value: str) -> datetime | date:
    """ISO-Datum (ganztägig) oder ISO-Zeit; ohne Zone gilt Europe/Berlin."""
    text = normalize_when(value.strip())
    try:
        if len(text) == 10:
            return date.fromisoformat(text)
        parsed = datetime.fromisoformat(text)
        result = parsed.replace(tzinfo=TZ) if parsed.tzinfo is None else parsed.astimezone(TZ)
    except (ValueError, OverflowError):  # OverflowError: z. B. Jahr 1 mit Zeitzonenversatz
        raise ValueError(
            f"Ungültige Zeitangabe '{value}'. Erwartet JJJJ-MM-TT oder JJJJ-MM-TTTHH:MM."
        ) from None
    return result


def format_day(value: datetime | date) -> str:
    """Wochentag und Datum MIT Jahr: ein vom Modell falsch geratenes Jahr muss auffallen."""
    day = value.astimezone(TZ).date() if isinstance(value, datetime) else value
    return f"{WEEKDAYS[day.weekday()]} {day:%d.%m.%Y}"


def format_clock(value: datetime) -> str:
    return f"{value.astimezone(TZ):%H:%M}"
