"""Feste Sprachbefehle. Sie werden ohne Modell erkannt und nur, wenn die GANZE Äußerung der
Phrase entspricht (optional mit "Jarvis" davor): ein Satz, der "Stopp" nur enthält, ist keiner."""

import re
import unicodedata
from enum import StrEnum


class Command(StrEnum):
    STOP = "stop"  # nur Sprechen und eigene Anfrage beenden
    EMERGENCY = "emergency"  # Not-Aus des Cores: stoppt alles, auch andere Geräte
    SLEEP = "sleep"
    WHISPER_ON = "whisper_on"
    WHISPER_OFF = "whisper_off"
    METAL_ON = "metal_on"  # tiefe, metallische Stimme wie Ultron (M17.12)
    METAL_OFF = "metal_off"
    DICTATION_ON = "dictation_on"
    DICTATION_OFF = "dictation_off"
    YES = "yes"  # nur die feste Phrase "ja, bestätigt"
    EXECUTE = "execute"  # "ja, ausführen": nötig für Unumkehrbares wie Herunterfahren (ADR-025)
    NO = "no"


_PHRASES: dict[Command, tuple[str, ...]] = {
    Command.STOP: ("stopp", "stop", "halt", "sei still", "pare", "रुको"),
    Command.EMERGENCY: ("not aus", "notaus", "emergency stop"),
    Command.SLEEP: (
        "gute nacht",
        "gute nacht jarvis",
        "guten nacht",
        "good night",
        "boa noite",
        "शुभ रात्रि",
        "geh schlafen",
        "schlaf jetzt",
    ),
    Command.WHISPER_ON: ("flüstere", "flüstern an", "flüstermodus an", "whisper mode on"),
    Command.WHISPER_OFF: (
        "flüstern aus",
        "flüstermodus aus",
        "normal sprechen",
        "whisper mode off",
    ),
    Command.METAL_ON: (
        "ultron stimme",
        "ultron stimme an",
        "ultronstimme",
        "ultronstimme an",
        "ultron stimme ein",
        "ultronstimme ein",
        "sprich wie ultron",
        "roboterstimme an",
        "roboter stimme an",
    ),
    Command.METAL_OFF: (
        "ultron stimme aus",
        "ultronstimme aus",
        "roboterstimme aus",
        "roboter stimme aus",
        "normale stimme",
    ),
    Command.DICTATION_ON: ("diktiermodus an", "diktat an", "dictation on"),
    Command.DICTATION_OFF: ("diktat ende", "diktiermodus aus", "diktat aus", "dictation off"),
    Command.YES: ("ja bestätigt", "yes confirmed"),
    Command.EXECUTE: ("ja ausführen", "yes execute"),
    Command.NO: ("nein", "no", "abbrechen", "nicht ausführen", "não", "नहीं"),
}


def normalize(text: str) -> str:
    """Klein, ohne Satzzeichen und ohne führendes "Jarvis"."""
    text = unicodedata.normalize("NFC", text).casefold()
    # Satzzeichen weg, aber Zeichen zum Buchstaben behalten (Hindi-Vokalzeichen sind kein \w).
    text = "".join(c if c.isalnum() or unicodedata.category(c)[0] == "M" else " " for c in text)
    text = re.sub(r"\s+", " ", text).strip()
    # Kein bloßes "ultron": "Ultron Stimme an" ist selbst ein Befehl.
    for lead in ("hey jarvis ", "jarvis ", "hey ultron ", "hey altron "):
        if text.startswith(lead):
            text = text[len(lead) :]
    return text


# Die Modi sagt man selten wortgleich ("Aktiviere den Diktiermodus", "Diktier Modus an"). Sonst
# landet der Satz beim Modell, und das erfindet eine Software, die man laden müsse.
# Stopp, Not-Aus, Ja und Nein bleiben wortgenau.
_MODE = re.compile(
    r"(?:(?P<verb>aktiviere|deaktiviere|starte|beende|schalte|mach) )?(?:(?:den|das) )?"
    r"(?P<mode>(?:flüster|flüste|flüchte) ?modus|flüstern|diktier ?modus|diktat)"
    r"(?: (?P<state>an|ein|aktivieren|starten|aus|beenden|ende|deaktivieren))?"
)
_OFF = frozenset({"deaktiviere", "beende", "aus", "beenden", "ende", "deaktivieren"})


def _mode_command(spoken: str) -> Command | None:
    match = _MODE.fullmatch(spoken)
    if match is None:
        return None
    verb, state = match["verb"], match["state"]
    if state is None and verb not in ("aktiviere", "deaktiviere", "starte", "beende"):
        return None  # "der Diktiermodus" allein ist kein Auftrag
    if verb in _OFF or state in _OFF:
        return Command.DICTATION_OFF if "dikt" in match["mode"] else Command.WHISPER_OFF
    return Command.DICTATION_ON if "dikt" in match["mode"] else Command.WHISPER_ON


def parse_command(text: str) -> Command | None:
    spoken = normalize(text)
    for command, phrases in _PHRASES.items():
        if spoken in phrases:
            return command
    return _mode_command(spoken)
