"""Agenten-Team (M14.2): fünf Rollen mit eigenem Auftrag und eigener Werkzeug-Teilmenge.

"Astra, was ist gerade im Trend?" beantwortet dasselbe Modell als Astra. Eine Rolle schränkt die
Werkzeuge nur ein und erweitert nie Rechte: Policy, Rückfragen, Audit und Not-Aus gelten wie immer.
Das Board (M14.3) sind die Notizen: Der Name des Agenten steht als Kategorie an der Aufgabe.
"""

import re
from contextvars import ContextVar
from typing import Final

from jarvis_core.config.settings import RoleConfig

JARVIS: Final = "Jarvis"
AGENTS: Final = (JARVIS, "Astra", "Neon", "Qwen", "Athena")

_NOTES = ["list_notes", "add_note", "complete_note"]
_LOOK = ["web_search", "news_briefing", "open_site", "open_tabs"]
# Von Master am 12.12.2026 bestätigt (docs/PLAN-M14.md); in jarvis.toml unter [team.astra] änderbar.
DEFAULTS: Final[dict[str, RoleConfig]] = {
    JARVIS: RoleConfig(auftrag="Du bist der Chef des Teams.", farbe="rot"),
    "Astra": RoleConfig(
        auftrag=(
            "Du kümmerst dich um Masters GTA-6-Clip-Kanal: Trends, Quellen, Schnittideen, Titel "
            "und ob ein Clip die Regeln einhält. Du veröffentlichst nie etwas."
        ),
        werkzeuge=[*_LOOK, *_NOTES, "open_images", "youtube_open", "add_idea", "list_ideas"],
        farbe="violett",
    ),
    "Neon": RoleConfig(
        auftrag=(
            "Du kümmerst dich um Kunden, Webseiten für Läden, Geld und den Vinted-Verkauf. Du "
            "bereitest vor; anschreiben, verkaufen und bezahlen macht Master."
        ),
        werkzeuge=[
            *_LOOK, *_NOTES, "add_lead", "list_leads", "find_prospects", "add_prospect",
            "list_prospects", "update_prospect", "prospect_auftrag", "save_draft",
            "save_message_draft",
            "vinted_add", "vinted_list", "vinted_update", "vinted_aufgaben", "vinted_inserat",
            "vinted_antwort",
        ],
        farbe="gruen",
    ),
    "Qwen": RoleConfig(
        auftrag="Du kümmerst dich um Schule, Lernplan, Hausaufgaben und die Disziplin-App.",
        werkzeuge=[
            *_NOTES, "list_events", "list_material", "read_material", "list_lernzettel",
            "get_lernzettel", "next_card", "grade_card", "card_stats", "list_exams", "plan_exam",
            "lern_status", "disziplin_heute", "disziplin_lesen", "disziplin_hausaufgabe",
            "disziplin_hausaufgabe_erledigt",
        ],
        farbe="blau",
    ),
    "Athena": RoleConfig(
        auftrag=(
            "Du kümmerst dich um Planung und Ziele: Tagesplan, Termine, Erinnerungen, "
            "Gewohnheiten und Masters Jahresziele."
        ),
        werkzeuge=[
            *_NOTES, "list_events", "create_event", "update_event", "set_timer", "set_alarm",
            "list_timers", "cancel_timer", "add_habit", "check_habit", "list_habits",
            "save_quote", "list_quote_books", "find_quotes", "remember", "recall",
            "disziplin_heute", "disziplin_lesen",
        ],
        farbe="gold",
    ),
}  # fmt: skip

# So schreibt die Spracherkennung die Namen.
_HEARD: Final = {
    "quen": "Qwen",
    "kwen": "Qwen",
    "queen": "Qwen",
    "quenn": "Qwen",
    "estra": "Astra",
    "athene": "Athena",
    "atena": "Athena",
}
NAME: Final = r"(?:jarvis|astra|estra|neon|qwen|quenn?|kwen|queen|athena|athene|atena)"
_OTHERS: Final = NAME.replace("jarvis|", "")
_ASKS: Final = (
    r"(?:was|wie|wer|wo|wann|warum|welche\w*|such\w*|zeig\w*|find\w*|öffne\w*|schreib\w*|mach\w*"
    r"|bau\w*|gib|sag\w*|hilf|erklär\w*|prüf\w*|kannst|hast|bist|nenn\w*)\b"
)
_ADDRESSED = re.compile(
    r"^\s*(?:(?:hey|hallo|ok|okay)[\s,]+)?(?:jarvis[\s,.!]+)?"
    rf"(?:(?:frag|frage)(?: mal)? (?P<asked>{_OTHERS})\b\s*[,:]?\s+"
    rf"|(?P<named>{_OTHERS})(?:\s*[,:!.]\s*|\s+(?={_ASKS})))(?P<rest>\S.*)$",
    re.IGNORECASE | re.DOTALL,
)

current_role: ContextVar[str] = ContextVar("current_role", default="")


def agent_name(word: str) -> str:
    """'quen' -> 'Qwen'. Leer, wenn es keiner aus dem Team ist."""
    word = word.strip().casefold()
    return _HEARD.get(word) or next((name for name in AGENTS if name.casefold() == word), "")


def addressed(message: str) -> tuple[str, str]:
    """(Rolle, Nachricht ohne Anrede) für "Astra, such mir ...", sonst ("", Nachricht)."""
    found = _ADDRESSED.match(message)
    if found is None:
        return "", message
    return agent_name(found["asked"] or found["named"]), found["rest"].strip()


def profile(name: str, overrides: dict[str, RoleConfig]) -> RoleConfig:
    """Vorbelegung, überschrieben mit den gesetzten Feldern aus jarvis.toml."""
    base = DEFAULTS.get(name) or RoleConfig()
    own = overrides.get(name.casefold())
    return base if own is None else base.model_copy(update=own.model_dump(exclude_unset=True))


def instructions(name: str, role: RoleConfig) -> str:
    return (
        f"Master spricht gerade mit {name} aus seinem Team, und du antwortest als {name}. "
        f"{role.auftrag} Brauchst du etwas von jemandem im Team ({', '.join(AGENTS)}), leg ihm "
        "mit add_note eine Aufgabe an: kategorie = sein Name. Behaupte nie, er hätte sie erledigt."
    )
