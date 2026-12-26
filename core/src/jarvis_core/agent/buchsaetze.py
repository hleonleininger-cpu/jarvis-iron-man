"""Buchsätze merken (J-027): feste Befehle und Fragerunde (Satz, Buch, Seite), ohne Modell.

Dieses Modul formt nur Text und den nächsten Schritt; gespeichert wird vom Notizen-Server, der
Zustand der Runde liegt in der Sitzung (nur im Arbeitsspeicher). Der Satz kommt nie in den
Verlauf und damit an kein Modell.
"""

import re
from dataclasses import dataclass, replace
from typing import Any, cast

from jarvis_core.agent import befehle

MAX_TEXT = 1000  # wie im Notizen-Server
MAX_BOOK = 120
ROUND_SECONDS = 120.0  # danach gilt der nächste Satz wieder als gewöhnliche Frage
MAX_SHOWN = 20
MAX_SPOKEN = 5

# Offene Fragen beginnen mit "Satz merken:", "Satz verstanden:" oder "Satz aus „": daran erkennt
# der Sprachclient die Runde (jarvis_voice.session.QUOTE_QUESTIONS).
ASK_TEXT = "Satz merken: Lies ihn mir jetzt vor."
AGAIN = "Satz merken: Gut, lies ihn noch einmal vor."
NO_TEXT = "Satz merken: Ich habe keinen Satz verstanden. Lies ihn bitte noch einmal vor."
TOO_LONG = f"Satz merken: Das sind mehr als {MAX_TEXT} Zeichen. Lies bitte einen kürzeren Teil vor."
NO_BOOK = "Satz merken: Der Buchtitel fehlt noch. Aus welchem Buch ist der Satz?"
NO_PAGE = "Satz merken: Das war keine Seitenzahl. Sag zum Beispiel: Seite 12, oder: ohne Seite."
NOT_SAVED = (
    "Satz merken: Der Satz ist noch nicht gespeichert, die Notizen antworten gerade nicht. "
    "Sag die Seite noch einmal oder: Abbrechen."
)
LEFT = "Der angefangene Buchsatz wurde nicht gespeichert."
CANCELLED = "Gut, ich habe keinen Satz gespeichert."
UNAVAILABLE = (
    "Buchsätze gehen gerade nicht: Die Notizen sind nicht eingerichtet oder antworten nicht."
)
ONLY_HERE = "Buchsätze gibt es nur direkt an deinem Gerät."
NONE_YET = "Du hast noch keine Buchsätze gespeichert. Sag: Satz merken."


@dataclass(frozen=True)
class Draft:
    """Stand der Runde: erst fehlt der Satz, dann das Buch, dann die Seite."""

    text: str = ""
    book: str = ""
    last_book: str = ""  # zuletzt benutztes Buch, als Vorschlag


_LEAD = re.compile(
    r"^\s*(?:(?:hey|hei|ok|okay)[\s,.!]+)?(?:jarvis|ultron|altron)[\s,.:!]+", re.IGNORECASE
)
_ONE = r"(?:buch)?(?:satz|zitat)"
_MANY = r"(?:buch)?sätze"
_START = re.compile(
    r"^\s*(?:bitte )?(?:"
    rf"(?:kannst|könntest) du dir(?: bitte)?(?: mal)? (?:den|diesen|einen|ein|das) {_ONE} merken"
    rf"|ich (?:möchte|will|würde gern|würde gerne)(?: mir)? (?:den|diesen|einen|ein|das) {_ONE}"
    r" (?:merken|speichern)"
    rf"|speichere?(?: mir)?(?: bitte)?(?: mal)? (?:den|diesen|einen|ein|das) {_ONE}|"
    rf"merke? dir(?: bitte)?(?: mal)? (?:den|diesen|einen|das|dieses|ein)(?: neuen)? {_ONE}"
    rf"|(?:(?:den|diesen|einen|neuen|das|ein|neues) )*{_ONE} (?:merken|speichern|aufnehmen)"
    r")(?: bitte)?(?:\s*:\s*(?P<text>\S.*?)|[\s.!?]*)\s*$",
    re.IGNORECASE | re.DOTALL,
)
_BOOKS = re.compile(
    rf"^\s*(?:(?:zeig|zeige|lies|nenn)(?: mir)?(?: bitte)?(?: mal)? (?:alle )?)?"
    rf"meine {_MANY}[\s.!?]*$"
    rf"|^\s*(?:aus|zu|von) welchen büchern habe ich {_MANY}(?: gespeichert| gemerkt)?[\s.!?]*$",
    re.IGNORECASE,
)
_FROM = re.compile(
    r"^\s*(?:(?:zeig|zeige|lies|nenn)(?: mir)?(?: bitte)?(?: mal)? |welche )?"
    rf"(?:(?:alle|die|meine) )*{_MANY}(?: habe ich| hab ich)? (?:aus|von)"
    r"(?: dem buch| meinem buch)? "
    r"(?P<book>\S.{0,119}?)(?: vor)?(?: gespeichert| gemerkt)?[\s.!?]*$",
    re.IGNORECASE,
)
_OWN_QUOTES = re.compile(
    r"\bmeine\b|\bbuchsätze\b|\b(?:aus|von) (?:dem|meinem) buch \w"
    r"|\b(?:gespeichert|gemerkt)[\s.!?]*$",
    re.IGNORECASE,
)
# Damit beginnt in der Runde etwas Neues. Alles andere ("Öffne das Fenster") kann im Buch stehen.
_CLEAR = frozenset(
    {
        befehle.Befehl.TIME, befehle.Befehl.DATE, befehle.Befehl.WEATHER, befehle.Befehl.RATE,
        befehle.Befehl.TIMER, befehle.Befehl.TIMER_LIST, befehle.Befehl.ALARM,
        befehle.Befehl.REMIND, befehle.Befehl.NEXT_EVENT, befehle.Befehl.CALENDAR_LIST,
    }
)  # fmt: skip
# "Not-Aus" getippt: Der eigentliche Not-Aus ist ein Knopf oder gesprochen, hier endet die Runde.
_CANCEL = befehle.SITE_CANCEL | {
    "brich ab", "doch nicht", "abbruch bitte", "bitte abbrechen", "not-aus", "notaus", "not aus",
}  # fmt: skip
_REPEAT = frozenset({"nochmal", "noch mal", "noch einmal", "falsch", "falsch verstanden"})
_SAME = re.compile(
    r"(?:ja|genau|(?:wieder |aus )?(?:dasselbe|das ?selbe|das gleiche|demselben|dem gleichen))"
    r"(?: buch)?(?: wie (?:zuletzt|eben|vorhin))?",
    re.IGNORECASE,
)
_NO_PAGE = re.compile(
    r"(?:ohne|keine)(?: seite| seitenzahl| seitenangabe)|weiß ich nicht|weiss ich nicht",
    re.IGNORECASE,
)
_PAGE = re.compile(
    r"(?:(?:das )?(?:ist|steht) )?(?:auf )?(?:der )?(?:seite|s\.)?\s*(?P<number>\w+)",
    re.IGNORECASE,
)
# Nur eindeutige Einleitungen fallen weg: "Das Buch Hiob" und "Aus aller Welt" sind selbst Titel.
_BOOK_LEAD = re.compile(
    r"^(?:(?:aus|in|von) (?:dem|meinem) buch[ :]+|(?:das )?buch (?:heißt|heisst|ist)[ :]+"
    r"|(?:das )?buch\s*:\s*)(?=\S)",
    re.IGNORECASE,
)
_AT_PAGE = r"(?:auf )?(?:der )?seite (?P<page>\w+)"
_ONLY_PAGE = re.compile(rf"^{_AT_PAGE}$", re.IGNORECASE)
_WITH_PAGE = re.compile(rf"^(?P<book>\S.*?),? {_AT_PAGE}$", re.IGNORECASE)
_EDGE = " \t\r\n.,;:!?\"'„“”‚‘’«»"


def _bare(said: str) -> str:
    return _LEAD.sub("", said).strip(_EDGE)


def parse(message: str) -> tuple[str, str] | None:
    """("merken", Satz oder ""), ("buecher", "") oder ("zeigen", Buch), sonst None. "vielleicht"
    statt "zeigen": gilt nur, wenn es das Buch in der Ablage gibt ("Nenn mir Sätze von Goethe" ist
    sonst eine Frage ans Modell)."""
    said = _LEAD.sub("", message)
    start = _START.match(said)
    if start is not None:
        return "merken", (start["text"] or "").strip()
    if _BOOKS.match(said):
        return "buecher", ""
    wanted = _FROM.match(said)
    if wanted is None:
        return None
    kind = "zeigen" if _OWN_QUOTES.search(said) else "vielleicht"
    return kind, wanted["book"].strip(_EDGE)


def page_number(said: str) -> int | None:
    """ "12", "Seite 12", "auf Seite zwölf"; None, wenn das keine einzelne Seitenzahl ist."""
    found = _PAGE.fullmatch(_bare(said))
    if found is None:
        return None
    raw = found["number"]
    if raw.isascii() and raw.isdigit():
        return int(raw) if 0 < int(raw[:6]) < 100_000 and len(raw) < 6 else None
    return befehle.spoken_number(raw)


def book_title(said: str) -> tuple[str, int | None]:
    """Der Titel ohne "aus dem Buch" und Anführungszeichen, dazu eine gleich genannte Seite."""
    title = said.strip(_EDGE)
    page = None
    both = _ONLY_PAGE.match(title) or _WITH_PAGE.match(title)
    if both is not None and (page := page_number(both["page"])) is not None:
        title = both.groupdict().get("book", "")  # nur die Seite gesagt: der Titel fehlt noch
    return _BOOK_LEAD.sub("", title).strip(_EDGE), page


def ask_book(draft: Draft) -> str:
    hint = f" Wenn wieder „{draft.last_book}“, sag: dasselbe Buch." if draft.last_book else ""
    return f"Satz verstanden: „{draft.text}“ Aus welchem Buch?{hint}"


def ask_page(draft: Draft) -> str:
    return f"Satz aus „{draft.book}“: Auf welcher Seite steht er?"


@dataclass(frozen=True)
class Step:
    """Was nach einer Äußerung gilt. `draft` None: die Runde ist zu Ende. `save`: jetzt speichern
    (mit `page`); sonst wird `reply` gesagt."""

    draft: Draft | None
    reply: str = ""
    save: bool = False
    page: int | None = None


def leaves_round(draft: Draft, message: str) -> bool:
    """Ist das klar ein anderer Befehl und keine Antwort? Nach der Seite gefragt gilt jeder feste
    Befehl, sonst nur die aus _CLEAR ab drei Wörtern: "Das Wetter" kann ein Titel sein."""
    if message.lstrip().startswith("/"):
        return True
    word = _bare(message).casefold()
    if word in _CANCEL or word in _REPEAT:
        return False
    quotes = parse(message)
    if quotes is not None:
        return bool(draft.text) and quotes[0] in ("buecher", "zeigen")
    command = befehle.parse_befehl(message)
    if command is None:
        return False
    if draft.text and draft.book:
        return page_number(message) is None and _NO_PAGE.fullmatch(word) is None
    return command.befehl in _CLEAR and len(word.split()) >= 3


def advance(draft: Draft, message: str) -> Step:
    word = _bare(message).casefold()
    if draft.text and not draft.book and draft.last_book and word == "nein":
        return Step(replace(draft, last_book=""), NO_BOOK)  # nur der Vorschlag passt nicht
    if word in _CANCEL:
        return Step(None, CANCELLED)
    if word in _REPEAT:
        return Step(Draft(), AGAIN)
    command = parse(message)
    if command is not None and command[0] == "merken":  # noch einmal von vorn
        if not command[1]:
            return Step(Draft(), ASK_TEXT)
        draft, message = Draft(), command[1]
    if not draft.text:
        text = " ".join(message.split()).strip('"„“”«»')
        if not any(c.isalnum() for c in text):
            return Step(draft, NO_TEXT)
        if len(text) > MAX_TEXT:
            return Step(draft, TOO_LONG)
        return Step(replace(draft, text=text))
    if not draft.book:
        if _SAME.fullmatch(word):
            title, page = draft.last_book, None
        else:
            title, page = book_title(message)
        if not any(c.isalnum() for c in title):
            return Step(draft, NO_BOOK)
        draft = replace(draft, book=title[:MAX_BOOK])
        return Step(draft, ask_page(draft), save=page is not None, page=page)
    if _NO_PAGE.fullmatch(word):
        return Step(draft, save=True)
    page = page_number(message)
    return Step(draft, NO_PAGE) if page is None else Step(draft, save=True, page=page)


def _place(book: str, page: object) -> str:
    return f"{book}, Seite {page}." if page else f"{book}, ohne Seite."


def saved_text(result: dict[str, Any]) -> str:
    place = _place(str(result.get("buch", "")), result.get("seite"))
    return f"Gespeichert: {place}" if result.get("neu") else f"Den Satz hast du schon: {place}"


def _rows(result: dict[str, Any], key: str) -> list[dict[str, Any]]:
    return cast("list[dict[str, Any]]", result.get(key) or [])


def books_text(result: dict[str, Any]) -> str:
    books = _rows(result, "buecher")
    if not books:
        return NONE_YET
    lines = [f"{b['buch']}: {b['anzahl']} {'Satz' if b['anzahl'] == 1 else 'Sätze'}" for b in books]
    return "Deine Buchsätze:\n" + "\n".join(lines)


def quotes_text(book: str, result: dict[str, Any], limit: int) -> str:
    quotes = _rows(result, "saetze")
    if not quotes:
        return f"Aus „{book}“ habe ich keine Sätze. Sag „Meine Sätze“ für alle Bücher."
    lines: list[str] = []
    title = ""
    for quote in quotes[:limit]:
        if quote["buch"] != title:
            title = quote["buch"]
            lines.append(f"Aus „{title}“:")
        page = f"Seite {quote['seite']}: " if quote["seite"] else ""
        lines.append(f"{page}„{quote['text']}“")
    if len(quotes) > limit:
        lines.append(f"Dazu kommen noch {len(quotes) - limit}.")
    return "\n".join(lines)
