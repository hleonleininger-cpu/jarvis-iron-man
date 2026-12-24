"""Cloud-Stufe (M1.6, ADR-021) und Cloud-Modell als Hauptmodell (ADR-035).

Standard ist AUS und ohne Anbieter.

Als Hauptmodell (`main = true`, Masters Entscheidung vom 23.12.2026) bekommt der Anbieter Frage,
Verlauf, Gedächtnis und Werkzeugergebnisse. Mail bleibt lokal: Fragen zu Mails beantwortet das
lokale Modell, das Cloud-Modell sieht keine Mail-Werkzeuge und keine Mail-Runden im Verlauf.
Evals und Nachtschicht bleiben lokal. Fällt der Anbieter aus, antwortet das lokale Modell.

Ohne `main`, für `/cloud` allein, gilt:
- Nur ausdrücklich: `/cloud <Frage>`; nie automatisch, nie als Ausweichweg bei einem Fehler.
- Freigabe pro Aufgabe: Der Nutzer sieht den genauen Text, der das Gerät verlässt, und sagt Ja.
- Harte Sperre für private Daten: Die Cloud-Anfrage besteht aus der Nutzerfrage und einer festen
  allgemeinen Anweisung. Sie hat KEINE Werkzeuge, KEINEN Gesprächsverlauf, keinen Wohnort,
  keine Anrede und nichts aus Kalender, Notion, Notizen oder Gedächtnis. Das ist keine Prüfung
  von Inhalten (die ließe sich umgehen), sondern der Aufbau: Es gibt keinen Weg, private Daten
  in diese Anfrage zu legen.
- Der Schlüssel liegt im OS-Schlüsselbund (`jarvis secrets set cloud_api_key`), nie in der Datei.
- Audit: Ein Eintrag mit Anbieter, Modell und Ergebnis, ohne Inhalt.
"""

import re

from jarvis_core.config.settings import CloudConfig

CLOUD_TOOL = "cloud_model"  # Name des Audit-Eintrags (kein Werkzeug des Modells)
CLOUD_PREFIX = "/cloud"
# Kanäle ohne Cloud: Evals (beantworten Rückfragen selbst) und Sprache (fremdes Audio kann Befehle
# tragen, ADR-021).
NO_CLOUD_CHANNELS = frozenset({"eval", "voice", "nacht"})
CLOUD_SECRET = "cloud_api_key"  # Name im Schlüsselbund; Feld "token"

# Hauptmodell (ADR-035): diese Kanäle bleiben immer lokal.
LOCAL_CHANNELS = frozenset({"eval", "nacht"})
# Nach einer Mail-Frage antwortet so lange das lokale Modell (Folgefragen wie "antworte ihm").
MAIL_WINDOW_SECONDS = 300.0
FALLBACK_MESSAGE = "Das Cloud-Modell ist nicht erreichbar, ich antworte lokal."
# Dazu Fragen nach Bildschirm, Zwischenablage und Fenstern: dort kann eine Mail stehen.
_PRIVATE = re.compile(
    r"mail|postfach|posteingang|\bmir\b[\w ]*\bgeschrieben\b"
    r"|bildschirm|zwischenablage|\bfenster\b|\bsteht (?:da|hier|dort)\b"
    r"|apple[- ]?notiz|notiz(?:en)?[- ]?app"
    r"|apple[- ]?erinnerung|erinnerung(?:en)?[- ]?app|\bkontakt|adressbuch"
    r"|(?:telefon|handy)nummer"
    r"|(?:durch|in) die (?:kamera|webcam)|\bin (?:der|meiner) hand\b"
    r"|\bmache?\b[^.?!]{0,20}\bein foto\b"
    r"|\bgithub\b",
    re.IGNORECASE,
)


def stays_local(message: str) -> bool:
    return _PRIVATE.search(message) is not None


# Die einzige Anweisung, die eine Cloud-Anfrage trägt. Absichtlich ohne Datum, Ort, Anrede.
CLOUD_INSTRUCTIONS = "Beantworte die Frage sachlich und knapp auf Deutsch."

OFF_MESSAGE = (
    "Die Cloud-Stufe ist ausgeschaltet. Sie ist nur ein Gerüst und standardmäßig aus "
    "(jarvis.toml, Abschnitt [cloud])."
)
DECLINED_MESSAGE = "Abgelehnt: Die Frage wurde nicht an die Cloud geschickt."


def parse_cloud_request(message: str) -> str | None:
    """Die Frage hinter `/cloud` (leer, wenn sie fehlt), sonst None (normale Anfrage)."""
    text = message.strip()
    low = text.casefold()
    if low == CLOUD_PREFIX or low.startswith(CLOUD_PREFIX + " "):
        return text[len(CLOUD_PREFIX) :].strip()
    return None


def approval_preview(config: CloudConfig, question: str) -> tuple[str, str]:
    """Vorschau und Frage für die Freigabe: zeigt genau, was das Gerät verlässt."""
    where = f"{config.provider} ({config.model})"
    preview = f"Diese Frage geht ins Internet an {where}:\n«{question}»"
    return preview, "Wirklich senden? Der Anbieter sieht diesen Text."
