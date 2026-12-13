"""Modi (M6.8, M9.4): Match, Gym, School, Focus, Erklären. Ändern nur Einstellungen im Core.

Nie Rechte und nie den PC: Rückfragen, Bestätigungen, Not-Aus und Warnungen laufen unverändert.
Ein Modus darf die Werkzeugauswahl nur einschränken, nie erweitern, die Antworten kürzer oder
sachlicher machen und Erinnerungen zurückhalten (sie werden danach nachgereicht, nie verworfen).
Aktiv ist ein Modus nur im Arbeitsspeicher; nach einem Neustart gilt wieder "normal".
"""

from dataclasses import dataclass
from typing import Final

from jarvis_core.agent.diagnose import normalized
from jarvis_core.config.settings import ModeConfig

NORMAL: Final = "normal"
MODES: Final = ("match", "gym", "school", "focus", "erklaeren")

# Vorbelegung; in jarvis.toml unter [modi.match] usw. änderbar.
DEFAULTS: Final[dict[str, ModeConfig]] = {
    "match": ModeConfig(
        antwort=(
            "Match-Modus: antworte in höchstens einem kurzen Satz. "
            "Warnungen und nötige Rückfragen nennst du trotzdem."
        ),
        erinnerungen="stumm",
    ),
    "gym": ModeConfig(
        antwort="Gym-Modus: knappe Antworten, höchstens zwei Sätze. Timer und Zählen sind wichtig.",
    ),
    "school": ModeConfig(
        antwort=(
            "Schul-Modus: sachlich, mit Bezug zu Kalender und Aufgaben, keine Unterhaltung "
            "und kein Smalltalk."
        ),
    ),
    "focus": ModeConfig(
        antwort="Fokus-Modus: nur Wichtiges, höchstens zwei Sätze, keine Abschweifungen.",
        erinnerungen="stumm",
    ),
    # Erklärmodus (M9.4): nur der Stil ändert sich, kein Werkzeug und kein Recht.
    "erklaeren": ModeConfig(
        antwort=(
            "Erklärmodus: erkläre immer nur einen kleinen Schritt mit einem Beispiel, stelle dann "
            "eine kurze Verständnisfrage und warte auf Masters Antwort. Nichts erfinden: Unklares "
            "offen sagen."
        ),
    ),
}

_NAMES: Final = {
    "match mode": "match",
    "match modus": "match",
    "matchmodus": "match",
    "gym mode": "gym",
    "gym modus": "gym",
    "gymmodus": "gym",
    "school mode": "school",
    "school modus": "school",
    "schulmodus": "school",
    "schul modus": "school",
    "focus mode": "focus",
    "fokus modus": "focus",
    "focus modus": "focus",
    "fokusmodus": "focus",
    "erklaermodus": "erklaeren",
    "erklaer modus": "erklaeren",
    "erklaer mode": "erklaeren",
    "erklärmodus": "erklaeren",
    "erklär modus": "erklaeren",
    "erklär mode": "erklaeren",
    "explain mode": "erklaeren",
}
_OFF: Final = frozenset(
    {
        "normalmodus",
        "normal modus",
        "normal mode",
        "modus aus",
        "modus beenden",
        "modus ende",
        "mode off",
        "beende den modus",
        "beende modus",
    }
)
LABELS: Final = {"erklaeren": "Erklär"}  # Anzeigename, wo er vom Schlüssel abweicht
SWITCH_TOOL: Final = "mode_switch"  # Name im Audit; nie der Modus-Inhalt


@dataclass(frozen=True)
class ModeRequest:
    name: str  # "match", "gym", "school", "focus" oder NORMAL


def parse_mode(message: str) -> ModeRequest | None:
    """Der gewünschte Modus, wenn die GANZE Nachricht einer ist: "Match Mode", "/modus gym",
    "Modus aus". "Wie gehe ich in den Gym Mode?" ist keiner."""
    text = normalized(message)
    if text == "/modus" or text == "/mode":
        parts = message.casefold().split()
        word = parts[1] if len(parts) > 1 else ""
        if word in MODES:
            return ModeRequest(word)
        return ModeRequest(NORMAL) if word in ("aus", "normal", "off") else None
    if text in _OFF:
        return ModeRequest(NORMAL)
    if text.endswith(" aus") and _NAMES.get(text.removesuffix(" aus").removeprefix("schalte ")):
        return ModeRequest(NORMAL)  # "Schalte Match Mode aus"
    for lead in ("schalte ", "wechsle in den ", "wechsle zum ", "aktiviere ", "starte "):
        if text.startswith(lead):
            text = text[len(lead) :]
    name = _NAMES.get(text)
    return ModeRequest(name) if name else None


def profile(name: str, overrides: dict[str, ModeConfig]) -> ModeConfig:
    """Das Profil eines Modus: Einstellung aus jarvis.toml, sonst die Vorbelegung. Normal hat
    keine Einschränkungen."""
    if name == NORMAL:
        return ModeConfig()
    return overrides.get(name) or DEFAULTS.get(name) or ModeConfig()


def announce(name: str) -> str:
    if name == NORMAL:
        return "Normalmodus."
    return f"{LABELS.get(name, name.capitalize())}-Modus ist aktiv."
