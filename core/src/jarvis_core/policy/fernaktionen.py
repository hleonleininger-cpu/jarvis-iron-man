"""Die feste Liste der Aktionen, die der PC auf einem eigenen Gerät auslösen darf (ADR-047
Abschnitt 3, ADR-053). PC und Mac prüfen beide dagegen. Jede Erweiterung ist eine neue
Entscheidung Masters: keine freien Befehle, keine Pfade, keine Adressen."""

from collections.abc import Mapping
from typing import Any

MEDIA = ("start_pause", "weiter", "zurueck", "stopp")
DIRECTIONS = ("lauter", "leiser")  # ein Schritt, von Master am 29.12.2026 freigegeben
ACTIONS = ("app", "lautstaerke", "medien", "mitteilung")
MAX_NAME = 64
MAX_TEXT = 200


def check(action: str, args: Mapping[str, Any]) -> dict[str, Any]:
    """Die geprüften Argumente; ValueError bei unbekannter Aktion, fremdem Feld oder Wert."""
    fields = {"app": "name", "lautstaerke": "prozent", "medien": "befehl", "mitteilung": "text"}
    field = fields.get(action)
    if action == "lautstaerke" and "richtung" in args:
        field = "richtung"
    if field is None or set(args) != {field}:
        raise ValueError("Unbekannte Aktion oder unbekanntes Feld.")
    value = args[field]
    if field == "richtung":
        ok = value in DIRECTIONS
    elif action == "lautstaerke":
        ok = type(value) is int and 0 <= value <= 100
    elif action == "medien":
        ok = value in MEDIA
    else:
        limit = MAX_NAME if action == "app" else MAX_TEXT
        ok = isinstance(value, str) and 0 < len(value) <= limit and value.isprintable()
    if not ok:
        raise ValueError("Ungültiger Wert.")
    return {field: value}
