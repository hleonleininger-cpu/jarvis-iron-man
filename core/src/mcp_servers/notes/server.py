"""MCP-Server `notes`: Notizen und Aufgaben, lokal in einer SQLite-Datei (ADR-012).

Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core. Kein Netz. Inhalte
bleiben in der Datei; ins Audit-Log kommt wie immer nur der Werkzeugname.
add_note und complete_note schreiben sofort; die Bestätigung erzwingt der Core (Policy).
"""

import argparse
import re
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

from mcp_servers.calendar.timeutil import TZ, normalize_when
from mcp_servers.notes.store import NORMAL_PRIORITY, TIMER, Habit, Note, NoteStore, quote_key

DEFAULT_FILE = Path.home() / ".jarvis" / "notizen.sqlite3"
MAX_TEXT_LENGTH = 1000
MAX_LISTED = 50
FIRST_YEAR, LAST_YEAR = 1970, 2200
MAX_TIMER = timedelta(days=7)
MAX_TIMERS = 20
MAX_CATEGORY = 60
MAX_HABITS = 30
MAX_HABIT_NAME = 80
MAX_BOOK = 120
MAX_PAGE = 99_999
WEEKDAYS = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
PRIORITIES = {"niedrig": 1, "normal": NORMAL_PRIORITY, "hoch": 3}
PRIORITY_NAMES = {number: name for name, number in PRIORITIES.items()}
REPEATS = {"taeglich": "daily", "woechentlich": "weekly"}
REPEAT_NAMES = {key: name for name, key in REPEATS.items()}
VIEWS = ("heute", "woche", "ueberfaellig")

mcp = MCPServer("notes", log_level="WARNING")
_store: NoteStore | None = None


def store() -> NoteStore:
    """Wird in Tests ersetzt; im Betrieb von main() gesetzt."""
    global _store
    if _store is None:
        _store = NoteStore(DEFAULT_FILE)
    return _store


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _parse_text(text: str) -> str:
    cleaned = text.strip()
    if not cleaned:
        raise ValueError("Der Eintrag braucht einen Text.")
    if len(cleaned) > MAX_TEXT_LENGTH:
        raise ValueError(f"Der Text darf höchstens {MAX_TEXT_LENGTH} Zeichen lang sein.")
    return cleaned


WEEKDAY_NAMES = {
    "montag": 0, "dienstag": 1, "mittwoch": 2, "donnerstag": 3,
    "freitag": 4, "samstag": 5, "sonnabend": 5, "sonntag": 6,
}  # fmt: skip
MAX_DAYS_AHEAD = 366


def _relative_due(text: str, today: date) -> date | None:
    """'heute', 'morgen', 'übermorgen', ein Wochentag (der nächste danach) oder 'in N Tagen':
    der Code rechnet, damit ein kleines Modell keine Wochentage ausrechnen muss."""
    word = text.casefold().strip().replace("ü", "ue")
    for prefix in ("am ", "naechsten ", "nächsten ", "kommenden "):
        word = word.removeprefix(prefix)
    if word == "heute":
        return today
    if word in ("morgen", "uebermorgen"):
        return today + timedelta(days=1 if word == "morgen" else 2)
    if word in ("gestern", "vorgestern"):  # Gewohnheit nachtragen
        return today - timedelta(days=1 if word == "gestern" else 2)
    if word in WEEKDAY_NAMES:
        return today + timedelta(days=(WEEKDAY_NAMES[word] - today.weekday() - 1) % 7 + 1)
    match = re.fullmatch(r"in (\d{1,3}) tag(?:en?)?", word)
    if match and 0 < int(match.group(1)) <= MAX_DAYS_AHEAD:
        return today + timedelta(days=int(match.group(1)))
    return None


def _parse_due(faellig: str | None, today: date | None = None) -> date | None:
    if faellig is None or not faellig.strip():
        return None
    try:
        due = date.fromisoformat(faellig.strip()[:10])
    except ValueError:
        relative = _relative_due(faellig, today or datetime.now(TZ).date())
        if relative is None:
            raise ValueError(
                f"Ungültiges Datum '{faellig}'. Erwartet JJJJ-MM-TT, 'morgen' oder einen Wochentag."
            ) from None
        due = relative
    if not FIRST_YEAR <= due.year <= LAST_YEAR:
        raise ValueError(f"Das Datum {due:%Y-%m-%d} ist nicht plausibel.")
    return due


def _parse_reminder(erinnern_um: str | None, now: datetime) -> datetime | None:
    """'2026-12-21T15:00' (Europe/Berlin) -> Zeitpunkt; muss in der Zukunft liegen."""
    if erinnern_um is None or not erinnern_um.strip():
        return None
    text = normalize_when(erinnern_um.strip())
    try:
        if len(text) == 10:
            raise ValueError
        when = datetime.fromisoformat(text)
    except ValueError:
        raise ValueError(
            f"Ungültiger Erinnerungszeitpunkt '{erinnern_um}'. Erwartet 2026-12-21T15:00 "
            "(mit Uhrzeit)."
        ) from None
    when = when.replace(tzinfo=TZ) if when.tzinfo is None else when.astimezone(TZ)
    if not FIRST_YEAR <= when.year <= LAST_YEAR:
        raise ValueError(f"Der Zeitpunkt {when:%Y-%m-%d} ist nicht plausibel.")
    if when <= now:
        raise ValueError(f"Der Zeitpunkt {when:%d.%m.%Y %H:%M} liegt in der Vergangenheit.")
    return when


def _local(value: datetime) -> str:
    return f"{value.astimezone(TZ):%Y-%m-%dT%H:%M}"


def _note_dict(note: Note, today: date) -> dict[str, Any]:
    entry: dict[str, Any] = {"id": note.id, "text": note.text}
    if note.remind_at is not None:
        entry["erinnern_um"] = _local(note.remind_at)
        if note.reminded_at is not None:
            entry["erinnert"] = True
    if note.due is not None:
        entry["faellig"] = note.due.isoformat()
        if not note.done and note.due < today:
            entry["ueberfaellig"] = True
    if note.done_at is not None:
        entry["erledigt_am"] = note.done_at.astimezone(TZ).date().isoformat()
    if note.priority != NORMAL_PRIORITY:
        entry["prioritaet"] = PRIORITY_NAMES[note.priority]
    if note.category:
        entry["kategorie"] = note.category
    if note.repeat:
        entry["wiederholung"] = REPEAT_NAMES[note.repeat]
    return entry


def _parse_priority(prioritaet: str | None) -> int | None:
    if prioritaet is None or not prioritaet.strip():
        return None
    try:
        return PRIORITIES[prioritaet.strip().casefold()]
    except KeyError:
        raise ValueError("Die Priorität heißt 'niedrig', 'normal' oder 'hoch'.") from None


def _parse_category(kategorie: str | None) -> str | None:
    cleaned = (kategorie or "").strip()
    if len(cleaned) > MAX_CATEGORY:
        raise ValueError(f"Die Kategorie darf höchstens {MAX_CATEGORY} Zeichen lang sein.")
    return cleaned or None


def _parse_repeat(wiederholung: str | None) -> str | None:
    if wiederholung is None or not wiederholung.strip():
        return None
    try:
        return REPEATS[wiederholung.strip().casefold()]
    except KeyError:
        raise ValueError("Die Wiederholung heißt 'taeglich' oder 'woechentlich'.") from None


def _describe(
    text: str,
    due: date | None,
    remind_at: datetime | None = None,
    priority: int = NORMAL_PRIORITY,
    category: str | None = None,
    repeat: str | None = None,
) -> str:
    shown = text if len(text) <= 300 else f"{text[:300]}… (gekürzt, {len(text)} Zeichen)"
    extras: list[str] = []
    if due:
        extras.append(f"fällig {due:%d.%m.%Y}")
    if remind_at:
        extras.append(f"Erinnerung {remind_at.astimezone(TZ):%d.%m.%Y %H:%M}")
    if priority != NORMAL_PRIORITY:
        extras.append(f"Priorität {PRIORITY_NAMES[priority]}")
    if category:
        extras.append(f"Kategorie {category}")
    if repeat:
        extras.append(f"wiederholt {REPEAT_NAMES[repeat]}")
    return f"Merken: {shown}" + (f" ({', '.join(extras)})" if extras else "")


@dataclass(frozen=True)
class _Fields:
    text: str
    due: date | None
    remind: datetime | None
    priority: int
    category: str | None
    repeat: str | None


def _parse_all(
    text: str,
    faellig: str | None,
    erinnern_um: str | None,
    now: datetime | None,
    prioritaet: str | None = None,
    kategorie: str | None = None,
    wiederholung: str | None = None,
) -> _Fields:
    current = now or datetime.now(TZ)
    return _Fields(
        _parse_text(text),
        _parse_due(faellig, current.astimezone(TZ).date()),
        _parse_reminder(erinnern_um, current),
        _parse_priority(prioritaet) or NORMAL_PRIORITY,
        _parse_category(kategorie),
        _parse_repeat(wiederholung),
    )


def preview_add_data(
    text: str,
    faellig: str | None,
    erinnern_um: str | None = None,
    now: datetime | None = None,
    prioritaet: str | None = None,
    kategorie: str | None = None,
    wiederholung: str | None = None,
) -> dict[str, Any]:
    try:
        f = _parse_all(text, faellig, erinnern_um, now, prioritaet, kategorie, wiederholung)
    except ValueError as exc:
        return _fail(str(exc))
    vorschau = _describe(f.text, f.due, f.remind, f.priority, f.category, f.repeat)
    return {"ok": True, "vorschau": vorschau, "frage": "Speichern?"}


def add_data(
    text: str,
    faellig: str | None,
    erinnern_um: str | None = None,
    now: datetime | None = None,
    prioritaet: str | None = None,
    kategorie: str | None = None,
    wiederholung: str | None = None,
) -> dict[str, Any]:
    try:
        f = _parse_all(text, faellig, erinnern_um, now, prioritaet, kategorie, wiederholung)
    except ValueError as exc:
        return _fail(str(exc))
    note = store().add(
        f.text, f.due, remind_at=f.remind, priority=f.priority, category=f.category, repeat=f.repeat
    )
    return {
        "ok": True,
        "gespeichert": _describe(
            note.text, note.due, note.remind_at, note.priority, note.category, note.repeat
        ),
        "id": note.id,
    }


def take_due_data(
    now: datetime | None = None, nur_timer: bool = False, bestaetigt: list[int] | None = None
) -> dict[str, Any]:
    """Abholen. Erst mit `bestaetigt` (die Nummern, die angesagt wurden) gilt eine Erinnerung als
    zugestellt; fehlt das, kommt sie nach einer Weile wieder (J-020)."""
    if bestaetigt:
        store().confirm_reminders(bestaetigt, now)
        return {"ok": True, "erinnerungen": []}
    due = store().take_due_reminders(now, only_timers=nur_timer)
    return {
        "ok": True,
        "bestaetigen": True,  # der Core meldet mit `bestaetigt`, was angekommen ist
        "erinnerungen": [
            {"id": n.id, "text": n.text, "zeitpunkt": _local(n.remind_at)}
            for n in due
            if n.remind_at is not None
        ],
    }


def list_data(
    filter: str | None = None,
    erledigte_einbeziehen: bool = False,
    now: datetime | None = None,
    ansicht: str | None = None,
    kategorie: str | None = None,
) -> dict[str, Any]:
    today = (now or datetime.now(TZ)).astimezone(TZ).date()
    notes = store().entries(include_done=erledigte_einbeziehen)
    if filter and filter.strip():
        needle = filter.strip().casefold()
        notes = [n for n in notes if needle in n.text.casefold()]
    if kategorie and kategorie.strip():
        wanted = kategorie.strip().casefold()
        notes = [n for n in notes if (n.category or "").casefold() == wanted]
    if ansicht and ansicht.strip():
        # Umlaute und "diese Woche" gelten auch: ein kleines Modell schreibt sie so.
        view = ansicht.strip().casefold().replace("ü", "ue").replace("ä", "ae")
        view = view.removeprefix("diese ")
        if view not in VIEWS:
            return _fail(f"Die Ansicht heißt {', '.join(repr(v) for v in VIEWS)}.")
        limit = today if view != "woche" else today + timedelta(days=6)
        below = view == "ueberfaellig"
        notes = [
            n
            for n in notes
            if n.due is not None and (n.due < today if below else n.due <= limit) and not n.done
        ]
    result: dict[str, Any] = {
        "ok": True,
        "anzahl": len(notes),
        "eintraege": [_note_dict(n, today) for n in notes[:MAX_LISTED]],
    }
    if len(notes) > MAX_LISTED:
        result["hinweis"] = f"Nur die ersten {MAX_LISTED} von {len(notes)} Einträgen gezeigt."
    return result


def _find(note_id: int) -> Note | dict[str, Any]:
    note = store().get(note_id)
    if note is None:
        return _fail(f"Es gibt keinen Eintrag mit der Nummer {note_id}.", "not_found")
    if note.done:
        return _fail(f"Eintrag {note_id} ist schon erledigt.", "already_done")
    return note


def preview_complete_data(id: int) -> dict[str, Any]:
    found = _find(id)
    if isinstance(found, dict):
        return found
    return {"ok": True, "vorschau": f"Als erledigt markieren: {found.text}", "frage": "Abhaken?"}


def complete_data(id: int, now: datetime | None = None) -> dict[str, Any]:
    found = _find(id)
    if isinstance(found, dict):
        return found
    if not store().complete(id):  # ein zweiter Aufruf war schneller
        return _fail(f"Eintrag {id} ist schon erledigt.", "already_done")
    result: dict[str, Any] = {"ok": True, "erledigt": found.text, "id": id}
    today = (now or datetime.now(TZ)).astimezone(TZ).date()
    following = store().next_instance(found, today)
    if following is not None and following.due is not None:
        result["naechste"] = {"id": following.id, "faellig": following.due.isoformat()}
    return result


def _resolve(id: int | None, suche: str | None) -> Note | dict[str, Any]:
    """Die Aufgabe über ihre Nummer oder, einfacher für ein Modell, über ihren Text finden."""
    if id is not None:
        return _find(id)
    needle = (suche or "").strip().casefold()
    if not needle:
        return _fail("Gib die Nummer (id) oder einen Suchtext (suche) der Aufgabe an.")
    hits = [n for n in store().entries(include_done=False) if needle in n.text.casefold()]
    if not hits:
        return _fail(f"Keine offene Aufgabe mit '{suche}'.", "not_found")
    if len(hits) > 1:
        listed = "; ".join(f"{n.id}: {n.text}" for n in hits[:5])
        return _fail(f"Mehrere Treffer, nimm die Nummer: {listed}", "ambiguous")
    return hits[0]


def _parse_update(
    id: int | None,
    faellig: str | None,
    prioritaet: str | None,
    kategorie: str | None,
    suche: str | None = None,
    now: datetime | None = None,
) -> tuple[Note, date | None, int | None, str | None] | dict[str, Any]:
    found = _resolve(id, suche)
    if isinstance(found, dict):
        return found
    try:
        due = _parse_due(faellig, (now or datetime.now(TZ)).astimezone(TZ).date())
        priority = _parse_priority(prioritaet)
        category = (_parse_category(kategorie) or "") if kategorie is not None else None
    except ValueError as exc:
        return _fail(str(exc))
    if due is None and priority is None and kategorie is None:
        return _fail("Nichts zu ändern: faellig, prioritaet oder kategorie angeben.")
    return found, due, priority, category


def _moved_reminder(note: Note, due: date | None, now: datetime) -> datetime | None:
    """Wird eine Aufgabe verschoben, wandert ihre offene Erinnerung um dieselbe Zahl Tage mit. None,
    wenn es nichts zu verschieben gibt oder sie dann in der Vergangenheit läge."""
    if due is None or note.due is None or note.remind_at is None or note.reminded_at is not None:
        return None
    moved = note.remind_at.astimezone(TZ) + (due - note.due)
    return moved if due != note.due and moved > now else None


def preview_update_data(
    id: int | None = None,
    faellig: str | None = None,
    prioritaet: str | None = None,
    kategorie: str | None = None,
    suche: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    parsed = _parse_update(id, faellig, prioritaet, kategorie, suche, now)
    if isinstance(parsed, dict):
        return parsed
    found, due, priority, _category = parsed
    parts: list[str] = []
    if due:
        parts.append(f"fällig {due:%d.%m.%Y}")
    if remind := _moved_reminder(found, due, now or datetime.now(TZ)):
        parts.append(f"Erinnerung {remind:%d.%m.%Y %H:%M}")
    if priority:
        parts.append(f"Priorität {PRIORITY_NAMES[priority]}")
    if kategorie is not None:
        parts.append(f"Kategorie {kategorie.strip() or 'keine'}")
    return {
        "ok": True,
        "vorschau": f"Ändern: {found.text} → {', '.join(parts)}",
        "frage": "Ändern?",
    }


def update_data(
    id: int | None = None,
    faellig: str | None = None,
    prioritaet: str | None = None,
    kategorie: str | None = None,
    suche: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    parsed = _parse_update(id, faellig, prioritaet, kategorie, suche, now)
    if isinstance(parsed, dict):
        return parsed
    found, due, priority, category = parsed
    remind = _moved_reminder(found, due, now or datetime.now(TZ))
    changed = store().update(found.id, due, priority, category, remind)
    assert changed is not None
    return {
        "ok": True,
        "geaendert": found.text,
        "id": found.id,
        **_note_dict(changed, datetime.now(TZ).date()),
    }


# ------------------------------------------------------------------ Gewohnheiten (M6.6)
def _habit_dict(habit: Habit, today: date) -> dict[str, Any]:
    week = [today - timedelta(days=offset) for offset in range(6, -1, -1)]
    return {
        "id": habit.id,
        "name": habit.name,
        "heute_erledigt": today in habit.days,
        "serie": habit.streak(today),
        "woche": "".join(
            f"{WEEKDAYS[d.weekday()]}{'✓' if d in habit.days else '·'} " for d in week
        ).strip(),
        "tage_gesamt": len(habit.days),
    }


def add_habit_data(name: str) -> dict[str, Any]:
    cleaned = name.strip()
    if not cleaned:
        return _fail("Die Gewohnheit braucht einen Namen.")
    if len(cleaned) > MAX_HABIT_NAME:
        return _fail(f"Der Name darf höchstens {MAX_HABIT_NAME} Zeichen lang sein.")
    habits = store().habits()
    if len(habits) >= MAX_HABITS:
        return _fail(f"Es gibt schon {MAX_HABITS} Gewohnheiten.", "too_many")
    known = any(h.name.casefold() == cleaned.casefold() for h in habits)
    habit = None if known else store().add_habit(cleaned)
    if habit is None:
        return _fail(f"Die Gewohnheit '{cleaned}' gibt es schon.", "duplicate")
    return {"ok": True, "angelegt": habit.name, "id": habit.id}


def check_habit_data(
    id: int, datum: str | None = None, now: datetime | None = None
) -> dict[str, Any]:
    today = (now or datetime.now(TZ)).astimezone(TZ).date()
    habit = store().get_habit(id)
    if habit is None:
        return _fail(f"Es gibt keine Gewohnheit mit der Nummer {id}.", "not_found")
    try:
        day = _parse_due(datum, today) or today
    except ValueError as exc:
        return _fail(str(exc))
    if day > today:
        return _fail("Zukünftige Tage lassen sich nicht abhaken.")
    if day < today - timedelta(days=30):
        return _fail("Nachtragen geht höchstens 30 Tage zurück.")
    earlier = [d for d in habit.days if d < day]
    gap = (day - max(earlier)).days - 1 if earlier else 0
    if not store().check_habit(id, day):
        return _fail(f"{day:%d.%m.%Y} ist für '{habit.name}' schon abgehakt.", "already_done")
    updated = store().get_habit(id)
    assert updated is not None
    result: dict[str, Any] = {"ok": True, "abgehakt": habit.name, **_habit_dict(updated, today)}
    if gap >= 2:  # Pause von mindestens zwei Tagen: freundlich als Neustart melden
        result["wieder_angefangen"] = True
        result["pause_tage"] = gap
    return result


def list_habits_data(now: datetime | None = None) -> dict[str, Any]:
    today = (now or datetime.now(TZ)).astimezone(TZ).date()
    habits = store().habits()
    return {
        "ok": True,
        "anzahl": len(habits),
        "offen_heute": [h.name for h in habits if today not in h.days],
        "gewohnheiten": [_habit_dict(h, today) for h in habits],
    }


def archive_habit_data(id: int) -> dict[str, Any]:
    habit = store().get_habit(id)
    if habit is None:
        return _fail(f"Es gibt keine Gewohnheit mit der Nummer {id}.", "not_found")
    store().archive_habit(id)
    return {"ok": True, "beendet": habit.name, "id": id}


# ------------------------------------------------------------------ Buchsätze (J-027)
def save_quote_data(text: str, buch: str, seite: int | None) -> dict[str, Any]:
    text, book = text.strip(), buch.strip()
    if not quote_key(text):
        return _fail("Der Satz fehlt.")
    if len(text) > MAX_TEXT_LENGTH:
        return _fail(f"Der Satz darf höchstens {MAX_TEXT_LENGTH} Zeichen lang sein.")
    if not quote_key(book):
        return _fail("Der Buchtitel fehlt.")
    if len(book) > MAX_BOOK:
        return _fail(f"Der Buchtitel darf höchstens {MAX_BOOK} Zeichen lang sein.")
    if seite is not None and not 1 <= seite <= MAX_PAGE:
        return _fail(f"Die Seite muss zwischen 1 und {MAX_PAGE} liegen.")
    quote, new = store().add_quote(text, book, seite)
    return {"ok": True, "neu": new, "buch": quote.book, "seite": quote.page}


def list_quote_books_data() -> dict[str, Any]:
    quotes = store().quotes()
    counts: dict[str, int] = {}
    for quote in quotes:
        counts[quote.book] = counts.get(quote.book, 0) + 1
    last = max(quotes, key=lambda q: q.id, default=None)
    return {
        "ok": True,
        "buecher": [{"buch": book, "anzahl": count} for book, count in counts.items()],
        "zuletzt": last.book if last else None,
    }


def find_quotes_data(buch: str) -> dict[str, Any]:
    """Das Buch mit genau diesem Titel, sonst alle, deren Titel ihn enthält."""
    wanted = quote_key(buch)
    quotes = store().quotes() if wanted else []
    exact = [q for q in quotes if quote_key(q.book) == wanted]
    hits = exact or [q for q in quotes if wanted in quote_key(q.book)]
    return {
        "ok": True,
        "genau": bool(exact),
        "saetze": [{"buch": q.book, "seite": q.page, "text": q.text} for q in hits],
    }


# ------------------------------------------------------------------ Timer und Wecker (M4.13)
def _timer_dict(note: Note, now: datetime) -> dict[str, Any]:
    assert note.remind_at is not None
    left = max(0, int((note.remind_at - now).total_seconds()))
    return {
        "id": note.id,
        "text": note.text,
        "klingelt_um": f"{note.remind_at.astimezone(TZ):%d.%m.%Y %H:%M:%S}",
        "restzeit": _duration(left),
    }


def _duration(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    parts = [f"{hours} Std." if hours else "", f"{minutes} Min." if minutes else ""]
    parts.append(f"{secs} Sek." if secs or not (hours or minutes) else "")
    return " ".join(p for p in parts if p)


def _start_timer(text: str, when: datetime, now: datetime) -> dict[str, Any]:
    if len(store().timers()) >= MAX_TIMERS:
        return _fail(f"Es laufen schon {MAX_TIMERS} Timer. Bitte erst einen löschen.", "too_many")
    note = store().add(text, None, now=now, remind_at=when, kind=TIMER)
    return {"ok": True, "gestellt": _timer_dict(note, now)}


def timer_data(
    stunden: int = 0,
    minuten: int = 0,
    sekunden: int = 0,
    text: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    current = now or datetime.now(TZ)
    if min(stunden, minuten, sekunden) < 0:
        return _fail("Die Dauer darf nicht negativ sein.")
    length = timedelta(hours=stunden, minutes=minuten, seconds=sekunden)
    if length < timedelta(seconds=5):
        return _fail("Ein Timer braucht mindestens 5 Sekunden.")
    if length > MAX_TIMER:
        return _fail("Ein Timer darf höchstens 7 Tage laufen. Für später: Erinnerung anlegen.")
    label = (text or "").strip()[
        :MAX_TEXT_LENGTH
    ] or f"Timer ({_duration(int(length.total_seconds()))})"
    return _start_timer(label, (current.astimezone(UTC) + length).astimezone(TZ), current)


def alarm_data(
    uhrzeit: str, datum: str | None = None, text: str | None = None, now: datetime | None = None
) -> dict[str, Any]:
    current = (now or datetime.now(TZ)).astimezone(TZ)
    try:
        said = uhrzeit.strip().replace(".", ":")
        clock = time.fromisoformat(f"0{said}" if said[1:2] == ":" else said)  # "7:30"
    except ValueError:
        return _fail(f"Ungültige Uhrzeit '{uhrzeit}'. Erwartet HH:MM.")
    if datum and datum.strip():
        try:
            day = _parse_due(datum)
        except ValueError as exc:
            return _fail(str(exc))
        assert day is not None
        when = datetime.combine(day, clock, TZ)
        if when <= current:
            return _fail(f"{when:%d.%m.%Y %H:%M} liegt in der Vergangenheit.")
    else:  # ohne Datum: das nächste Mal, dass es so spät ist (heute oder morgen)
        when = datetime.combine(current.date(), clock, TZ)
        if when <= current:
            when += timedelta(days=1)
    if when - current > MAX_TIMER:
        return _fail("Ein Wecker darf höchstens 7 Tage im Voraus stehen.")
    label = (text or "").strip()[:MAX_TEXT_LENGTH] or f"Wecker {when:%H:%M}"
    return _start_timer(label, when, current)


def list_timers_data(now: datetime | None = None) -> dict[str, Any]:
    current = now or datetime.now(TZ)
    timers = store().timers()
    return {"ok": True, "anzahl": len(timers), "timer": [_timer_dict(t, current) for t in timers]}


def cancel_timer_data(id: int) -> dict[str, Any]:
    note = store().get(id)
    if note is None or note.kind != TIMER:
        return _fail(f"Es gibt keinen Timer mit der Nummer {id}.", "not_found")
    if note.done:
        return _fail(f"Timer {id} ist schon abgelaufen oder gelöscht.", "already_done")
    store().complete(id)
    return {"ok": True, "geloescht": note.text, "id": id}


@mcp.tool()
def set_timer(
    stunden: int = 0, minuten: int = 0, sekunden: int = 0, text: str | None = None
) -> dict[str, Any]:
    """Stellt einen Timer (Countdown), z. B. "Timer 5 Minuten" -> minuten=5. text optional
    ("Nudeln"). JARVIS meldet sich, wenn er abläuft (nur solange JARVIS läuft)."""
    return timer_data(stunden, minuten, sekunden, text)


@mcp.tool()
def set_alarm(uhrzeit: str, datum: str | None = None, text: str | None = None) -> dict[str, Any]:
    """NUR für "Wecker" und "Weck mich ...". "Erinnere mich ... daran, etwas zu tun" ist KEIN
    Wecker, sondern add_note mit erinnern_um (bleibt auch nach einem Neustart erhalten).
    Stellt einen Wecker auf eine Uhrzeit 'HH:MM' (Europe/Berlin), z. B. "Weck mich um 7" ->
    uhrzeit='07:00'. Ohne datum das nächste Mal (heute oder morgen), sonst datum 'JJJJ-MM-TT'.
    Klingelt nur, solange JARVIS läuft."""
    return alarm_data(uhrzeit, datum, text)


@mcp.tool()
def list_timers() -> dict[str, Any]:
    """Laufende Timer und Wecker mit Restzeit und id ("Wie lange läuft der Timer noch?")."""
    return list_timers_data()


@mcp.tool()
def cancel_timer(id: int) -> dict[str, Any]:
    """Löscht einen laufenden Timer oder Wecker (id aus list_timers)."""
    return cancel_timer_data(id)


@mcp.tool()
def add_habit(name: str) -> dict[str, Any]:
    """Legt eine tägliche Gewohnheit an ("Wasser trinken", "Lesen"), die der Nutzer abhaken will."""
    return add_habit_data(name)


@mcp.tool()
def check_habit(id: int, datum: str | None = None) -> dict[str, Any]:
    """Hakt eine Gewohnheit für heute ab (id aus list_habits); datum 'gestern' oder 'JJJJ-MM-TT'
    trägt einen früheren Tag nach (höchstens 30 Tage). Meldet Serie und ob der
    Nutzer wieder angefangen hat."""
    return check_habit_data(id, datum)


@mcp.tool()
def list_habits() -> dict[str, Any]:
    """Zeigt alle Gewohnheiten mit Serie (Tage in Folge), Wochenübersicht und was heute noch offen
    ist."""
    return list_habits_data()


@mcp.tool()
def end_habit(id: int) -> dict[str, Any]:
    """Beendet eine Gewohnheit (sie verschwindet aus der Liste; die Tage bleiben gespeichert)."""
    return archive_habit_data(id)


@mcp.tool()
def add_note(
    text: str,
    faellig: str | None = None,
    erinnern_um: str | None = None,
    prioritaet: str | None = None,
    kategorie: str | None = None,
    wiederholung: str | None = None,
) -> dict[str, Any]:
    """Legt eine Notiz, Aufgabe oder Einkaufsposten an ("Milch kaufen", "Oma anrufen", "notier
    dir ..."): alles, was der Nutzer noch tun oder besorgen will. Fakten über den Nutzer ("mein
    Lieblingsverein ist ...") gehören nicht hierher, sondern zu remember. Kein Termin mit
    Uhrzeit im Kalender: dafür create_event. Lokal gespeichert. Nennt der Nutzer einen
    Zeitpunkt ("morgen", "Freitag"), setze faellig IMMER ('JJJJ-MM-TT', 'morgen' oder ein
    Wochentag), sonst wird keine Fälligkeit gespeichert. erinnern_um optional als
    '2026-12-21T15:00' (mit T, Europe/Berlin): dann meldet JARVIS sich zu diesem Zeitpunkt
    ("Erinnere mich um 18 Uhr an ..."). prioritaet optional 'niedrig', 'normal' oder 'hoch'.
    kategorie optional (Projekt oder Ziel). wiederholung optional
    'taeglich' oder 'woechentlich': beim Abhaken entsteht die nächste Aufgabe."""
    return add_data(text, faellig, erinnern_um, None, prioritaet, kategorie, wiederholung)


@mcp.tool()
def list_notes(
    filter: str | None = None,
    erledigte_einbeziehen: bool = False,
    ansicht: str | None = None,
    kategorie: str | None = None,
) -> dict[str, Any]:
    """Liest die gemerkten Notizen und Aufgaben (offene zuerst nach Fälligkeit und Priorität).
    filter engt per Text ein, kategorie per Kategorie; erledigte nur mit erledigte_einbeziehen=true.
    ansicht: 'heute' (fällig bis heute, auch überfällige), 'woche' (fällig in den nächsten 7 Tagen
    und überfällige) oder 'ueberfaellig'. Jeder Eintrag hat eine id."""
    return list_data(filter, erledigte_einbeziehen, None, ansicht, kategorie)


@mcp.tool()
def update_note(
    id: int | None = None,
    faellig: str | None = None,
    prioritaet: str | None = None,
    kategorie: str | None = None,
    suche: str | None = None,
) -> dict[str, Any]:
    """Verschiebt eine Aufgabe samt offener Erinnerung (neues faellig: 'JJJJ-MM-TT', 'morgen' oder
    ein Wochentag wie 'Freitag') oder ändert Priorität ('niedrig', 'normal', 'hoch') bzw. Kategorie
    (leer = keine). Die Aufgabe nennst du entweder mit suche (Text der Aufgabe, z. B. 'Zahnarzt')
    oder mit id aus list_notes. Direkt aufrufen: die Bestätigung holt das System selbst beim Nutzer
    ein."""
    return update_data(id, faellig, prioritaet, kategorie, suche)


@mcp.tool()
def complete_note(id: int) -> dict[str, Any]:
    """Hakt einen Eintrag als erledigt ab (id aus list_notes). Direkt aufrufen: die Bestätigung
    holt das System selbst beim Nutzer ein."""
    return complete_data(id)


@mcp.tool()
def preview_add_note(
    text: str,
    faellig: str | None = None,
    erinnern_um: str | None = None,
    prioritaet: str | None = None,
    kategorie: str | None = None,
    wiederholung: str | None = None,
) -> dict[str, Any]:
    """Interne Vorschau für add_note (schreibt nichts)."""
    return preview_add_data(text, faellig, erinnern_um, None, prioritaet, kategorie, wiederholung)


@mcp.tool()
def preview_update_note(
    id: int | None = None,
    faellig: str | None = None,
    prioritaet: str | None = None,
    kategorie: str | None = None,
    suche: str | None = None,
) -> dict[str, Any]:
    """Interne Vorschau für update_note (schreibt nichts)."""
    return preview_update_data(id, faellig, prioritaet, kategorie, suche)


@mcp.tool()
def take_due_reminders(
    nur_timer: bool = False, bestaetigt: list[int] | None = None
) -> dict[str, Any]:
    """Intern für den Core: fällige Erinnerungen abholen; als zugestellt gelten sie erst, wenn der
    Core sie mit `bestaetigt` meldet. Mit nur_timer nur Timer und Wecker (ein Modus hält die
    übrigen zurück). Wird dem Modell nie angeboten."""
    return take_due_data(None, nur_timer, bestaetigt)


@mcp.tool()
def preview_complete_note(id: int) -> dict[str, Any]:
    """Interne Vorschau für complete_note (schreibt nichts)."""
    return preview_complete_data(id)


@mcp.tool()
def save_quote(text: str, buch: str, seite: int | None = None) -> dict[str, Any]:
    """Intern für den Core: Buchsatz speichern. Wird dem Modell nie angeboten."""
    return save_quote_data(text, buch, seite)


@mcp.tool()
def list_quote_books() -> dict[str, Any]:
    """Intern für den Core: Bücher mit gespeicherten Sätzen. Wird dem Modell nie angeboten."""
    return list_quote_books_data()


@mcp.tool()
def find_quotes(buch: str) -> dict[str, Any]:
    """Intern für den Core: Sätze aus einem Buch. Wird dem Modell nie angeboten."""
    return find_quotes_data(buch)


def main() -> None:
    global _store
    parser = argparse.ArgumentParser(prog="mcp_servers.notes")
    parser.add_argument("--datei", type=Path, default=DEFAULT_FILE, help="SQLite-Datei")
    _store = NoteStore(parser.parse_args().datei.expanduser())
    mcp.run(transport="stdio")
