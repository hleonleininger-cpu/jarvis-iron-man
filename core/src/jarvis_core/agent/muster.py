"""Mustererkennung (M7.10): schlägt eine Routine vor, wenn Master dieselbe Übersicht regelmäßig
selbst abruft.

Grundlage ist das Audit-Log, und dort stehen nur Zeitpunkt und Werkzeugname, nie Inhalte. Ein
Muster ist: dasselbe Übersichtswerkzeug an mindestens vier der letzten 14 Tage in derselben
Stunde. JARVIS schlägt nur vor; eintragen muss Master die Routine selbst in jarvis.toml.
"""

from collections import defaultdict
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from jarvis_core.agent.routinen import Routine

TZ = ZoneInfo("Europe/Berlin")
WINDOW_DAYS = 14
MIN_DAYS = 4
# Übersichtswerkzeuge und wie sie sich anhören.
OVERVIEW = {
    "list_events": "deine Termine",
    "list_notes": "deine Aufgaben",
    "list_habits": "deine Gewohnheiten",
    "get_weather": "das Wetter",
}


def art_for_hour(hour: int) -> str | None:
    if hour < 12:
        return "morgen"
    if hour >= 17:
        return "abend"
    return None  # tagsüber ist ein fester Rückblick selten das, was gemeint ist


def find_patterns(
    calls: list[tuple[datetime, str]], now: datetime, routines: list[Routine]
) -> list[tuple[str, str, int, int]]:
    """(Schlüssel, Beschreibung, Stunde, Zahl der Tage) je erkanntem Muster, noch ohne passende
    Routine (gleiche Art innerhalb von zwei Stunden)."""
    since = now - timedelta(days=WINDOW_DAYS)
    days: dict[tuple[str, int], set[date]] = defaultdict(set)
    for when, tool in calls:
        local = when.astimezone(TZ)
        if tool in OVERVIEW and local >= since:
            days[(tool, local.hour)].add(local.date())
    found: list[tuple[str, str, int, int]] = []
    for (tool, hour), seen in sorted(days.items()):
        art = art_for_hour(hour)
        if art is None or len(seen) < MIN_DAYS:
            continue
        covered = any(r.art == art and abs(int(r.zeit[:2]) - hour) <= 2 for r in routines)
        if not covered:
            found.append((f"muster:{tool}:{hour}", OVERVIEW[tool], hour, len(seen)))
    return found


def suggestion(description: str, hour: int, count: int) -> str:
    art = art_for_hour(hour) or "morgen"
    name = "Morgenbriefing" if art == "morgen" else "Abendrückblick"
    return (
        f"Mir fällt auf: Du rufst {description} an {count} der letzten {WINDOW_DAYS} Tage gegen "
        f"{hour:02d}:00 Uhr ab. Das ginge von selbst: ein {name} in jarvis.toml mit "
        f'[[routinen]], art = "{art}", zeit = "{hour:02d}:00".'
    )
