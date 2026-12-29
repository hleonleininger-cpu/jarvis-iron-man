"""Policy: Risikoklasse -> ALLOW | CONFIRM | DENY. Der MCP-Hub fragt sie vor jedem Aufruf."""

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any


class RiskClass(StrEnum):
    READ = "READ"
    # Schreibt nur lokal (eigene Datei auf diesem Rechner), umkehrbar, ohne Außenwirkung,
    # z. B. Notizen. Ohne Rückfrage erlaubt, aber wie alles im Audit-Log (ADR-012).
    WRITE_LOCAL = "WRITE_LOCAL"
    WRITE_REVERSIBLE = "WRITE_REVERSIBLE"
    IRREVERSIBLE = "IRREVERSIBLE"
    EXTERNAL_COMMUNICATION = "EXTERNAL_COMMUNICATION"
    FINANCIAL = "FINANCIAL"


class Decision(StrEnum):
    ALLOW = "ALLOW"
    CONFIRM = "CONFIRM"
    DENY = "DENY"


@dataclass(frozen=True)
class PolicyContext:
    """Kontext einer Entscheidung (Platzhalter für spätere Regeln je Kanal)."""

    channel: str = "cli"


_DEFAULTS: dict[RiskClass, Decision] = {
    RiskClass.READ: Decision.ALLOW,
    RiskClass.WRITE_LOCAL: Decision.ALLOW,
    RiskClass.WRITE_REVERSIBLE: Decision.CONFIRM,
    RiskClass.IRREVERSIBLE: Decision.CONFIRM,
    RiskClass.EXTERNAL_COMMUNICATION: Decision.CONFIRM,
    RiskClass.FINANCIAL: Decision.DENY,
}


def decide(risk: RiskClass, context: PolicyContext | None = None) -> Decision:
    """Standardentscheidung je Risikoklasse; unbekannte Klassen werden abgelehnt."""
    del context  # noch ohne Wirkung; Signatur ist Teil des Vertrags
    return _DEFAULTS.get(risk, Decision.DENY)


# Die einzige Ausnahme von der Rückfrage (ADR-026, Nachtrag 29.12.): das Startlied, genau so.
# Sie greift nur, wenn `[startmusik] ohne_rueckfrage` an ist und die eigene Route den Aufruf
# markiert hat; beides prüft der Hub.
START_SONG_TOOL = "spotify_play"
START_SONG_ARGS: Mapping[str, str] = {
    "suchbegriff": "Back in Black",
    "art": "track",
    "geraet": "mac",
    "von": "AC/DC",
}


def start_song_exempt(tool: str, risk: RiskClass, args: Mapping[str, Any]) -> bool:
    """Genau dieses Werkzeug mit genau diesen Argumenten; jede Abweichung fragt wie immer."""
    return (
        tool == START_SONG_TOOL
        and risk is RiskClass.WRITE_REVERSIBLE
        and dict(args) == dict(START_SONG_ARGS)
    )
