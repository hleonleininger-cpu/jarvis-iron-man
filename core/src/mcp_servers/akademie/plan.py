"""Klausurplan (M9.3): rechnet Lernphasen rückwärts vom Termin. Reine Rechnung, ohne Ablage."""

from dataclasses import dataclass
from datetime import date, timedelta

MIN_MINUTES, MAX_MINUTES = 10, 480
MAX_DAYS = 120  # weiter als vier Monate im Voraus planen wir nicht
TIPS = {
    "Einlesen": "Material lesen, daraus Lernzettel machen und Karteikarten anlegen.",
    "Üben": "Karteikarten abfragen lassen, Aufgaben rechnen, Schwaches markieren.",
    "Wiederholen": "Nur noch fällige Karten und Schwaches, Lernzettel überfliegen.",
    "Puffer": "Leicht wiederholen, Sachen für die Klausur bereitlegen, früh schlafen.",
}


@dataclass(frozen=True)
class Phase:
    name: str
    days: list[date]


def study_days(today: date, exam: date, busy: set[date]) -> list[date]:
    """Lerntage ab heute bis zum Tag vor der Klausur, ohne belegte Tage."""
    last = min(exam - timedelta(days=1), today + timedelta(days=MAX_DAYS))
    days: list[date] = []
    day = today
    while day <= last:
        if day not in busy:
            days.append(day)
        day += timedelta(days=1)
    return days


def split(days: list[date]) -> list[Phase]:
    """Teilt die Lerntage: Einlesen (~30 %), Üben (Rest), Wiederholen (~20 %), ab vier Tagen ein
    Puffertag zuletzt. Bei ein oder zwei Tagen entfallen die ersten Phasen."""
    if not days:
        return []
    if len(days) == 1:
        return [Phase("Wiederholen", days)]
    if len(days) == 2:
        return [Phase("Üben", days[:1]), Phase("Wiederholen", days[1:])]
    buffer = days[-1:] if len(days) >= 4 else []
    rest = days[: len(days) - len(buffer)]
    reading = max(1, round(len(rest) * 0.3))
    repeat = max(1, round(len(rest) * 0.2))
    practice = len(rest) - reading - repeat
    if practice < 1:  # drei Tage: je einer
        reading, practice, repeat = 1, 1, 1
    phases = [
        Phase("Einlesen", rest[:reading]),
        Phase("Üben", rest[reading : reading + practice]),
        Phase("Wiederholen", rest[reading + practice :]),
    ]
    if buffer:
        phases.append(Phase("Puffer", buffer))
    return phases
