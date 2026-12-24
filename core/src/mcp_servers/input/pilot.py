"""Regeln für den Pilot (M17.6): was er nie tut, was Masters Ja braucht, wann er stoppt.

Die Idee (Knopfnamen lesen statt blind zu klicken, Stopp mit 2x Esc oder Mausbewegung) stammt aus
Open Ultron, der Code hier ist eigener.

Die Regeln gehen nach Namen. Ein Knopf, der anders heißt, als er wirkt, rutscht durch: deshalb
bleiben Konsolen, Explorer, Passwortmanager und Banking ganz gesperrt (server.py).
"""

import re
import threading
import time
import unicodedata
from collections.abc import Callable

from mcp_servers.input.adapter import Control, Window

# Zahlungen bleiben gesperrt, auch mit Rückfrage.
_NEVER = re.compile(
    r"\bkauf|bezahl|zahlungspflichtig|\bbestellen\b|überweis|abonnier|\bbuy\b|\bpay\b"
    r"|purchase|check ?out|kostenpflichtig|\bzur kasse\b|^kasse$|paypal|klarna|spenden\b|donate"
    r"|bestellung (?:jetzt )?(?:abschließen|aufgeben|abschicken|absenden|bestätigen)"
    r"|(?:jetzt|sicher|sofort) zahlen|\bzahlen mit\b|^zahlen$"
    r"|zahlung (?:bestätigen|abschließen|ausführen|freigeben|autorisieren)"
    r"|(?:place|complete|confirm|submit) (?:your |my )?(?:order|bid|payment)|\border now\b"
    r"|(?<!un)subscribe\b|\babo (?:abschließen|starten)|mitgliedschaft (?:abschließen|starten)"
    r"|gebot abgeben|\bbieten\b",
    re.IGNORECASE,
)
# Senden, Löschen, Zustimmen und alles, was sich schlecht zurücknehmen lässt.
_ASK = re.compile(
    r"\bsenden\b|\bsend\b|absenden|abschicken|löschen|entfernen|delete|remove|erase|format"
    r"|deinstall|install|veröffentlich|posten|\bpost\b|publish|submit|erlauben|zulassen"
    r"|akzeptier|zustimm|\ballow\b|\bagree\b|accept|abmelden|sign ?out|log ?out|herunterfahren"
    r"|neu starten|zurücksetzen|\breset\b|leeren|teilen|\bshare\b|nicht speichern|verwerfen"
    r"|discard|überschreiben|ersetzen|papierkorb|trash|nicht sichern|neustart"
    r"|bestätig|\bconfirm|kündig|unsubscribe|abbestell|konto schließen|close account"
    r"|weiterleiten|anruf|\bcall\b|hochladen|upload|\btransfer|upgrad|ausführen|\brun\b"
    r"|kostenlos testen|\btrial\b"
    # So heißt der Knopf auch unter "Wirklich löschen?"; der Name allein verrät es nicht.
    r"|^(?:ja|yes|ok|okay)\b|fortfahren|\bproceed\b",
    re.IGNORECASE,
)


def _combo(keys: str) -> frozenset[str]:
    """Reihenfolge und Schreibweise ("Shift"/"Umschalt") sind egal."""
    return frozenset(keys.casefold().replace("shift", "umschalt").split("+"))


_ASK_KEYS = frozenset(
    _combo(keys)
    for keys in (
        "alt+f4", "strg+w", "strg+shift+w", "entf", "shift+entf", "strg+enter", "strg+shift+entf",
        "strg+d",  # löscht in Outlook
        # Mac: beenden, schließen, senden, in den Papierkorb, Papierkorb leeren
        "cmd+q", "cmd+w", "cmd+shift+w", "cmd+enter", "cmd+shift+enter", "cmd+shift+d",
        "cmd+rück", "cmd+shift+rück", "cmd+alt+rück", "cmd+alt+shift+rück", "cmd+entf",
    )
)  # fmt: skip
# Enter in solchen Feldern sucht oder navigiert, es verschickt nichts.
_SEARCH_FIELD = re.compile(r"such|search|adress|address|filter|url", re.IGNORECASE)
_ADDRESS = re.compile(r"://|\?.*=|\.[a-z]{2,}/", re.IGNORECASE)
_CARD = re.compile(r"(?<!\d)(?:\d[ -]?){12,18}\d(?!\d)")
_PRIVATE_EXES = ("outlook", "olk", "hxoutlook", "thunderbird", "mail", "messages")
_PRIVATE_TITLE = re.compile(r"mail|posteingang|postfach|outlook|@", re.IGNORECASE)

ESC_PAUSE = 1.0  # zwei Drücke innerhalb so vieler Sekunden stoppen
STOP_SECONDS = 20.0  # so lange bleibt der Pilot danach stehen
WATCH_SECONDS = 120.0  # so lange nach dem letzten Schritt wird auf Esc geachtet


def is_private(window: Window) -> bool:
    """Könnte hier eine Mail stehen? Dann bekommt es nur das lokale Modell."""
    exe = window.exe.rsplit("\\", 1)[-1].casefold().removesuffix(".exe")
    return exe in _PRIVATE_EXES or _PRIVATE_TITLE.search(window.title) is not None


def is_search_field(control: Control | None) -> bool:
    return control is not None and _SEARCH_FIELD.search(control.name) is not None


def _plain(name: str) -> str:
    """Ohne weiche Trennstriche und andere unsichtbare Zeichen: die verstecken das Wort."""
    text = "".join(c for c in name if unicodedata.category(c) != "Cf")
    return " ".join(unicodedata.normalize("NFKC", text).split())


def is_payment(name: str) -> bool:
    """Kaufen, Bezahlen, Abo oder Spende. Gilt auch für den Browser-Server."""
    return _NEVER.search(_plain(name)) is not None


def has_card_number(text: str) -> bool:
    return _CARD.search(text) is not None


def judge_click(control: Control) -> str | None:
    """None: harmlos, "nie" oder "frage"."""
    if is_payment(control.name):
        return "nie"
    return "frage" if _ASK.search(_plain(control.name)) else None


def judge_text(text: str, field: Control | None) -> str | None:
    if has_card_number(text) or (field is not None and field.password):
        return "nie"
    if field is not None and field.kind != "Feld" and (" " in text or "\n" in text):
        verdict = judge_click(field)  # Leerzeichen und Enter drücken den fokussierten Knopf
        if verdict:
            return verdict
    if "\n" in text and not is_search_field(field):
        return "frage"  # Zeilenumbruch verschickt in Chats
    if is_search_field(field) and _ADDRESS.search(text):
        return "frage"  # eine Adresse mit Daten darin könnte etwas hinaustragen
    return None


def judge_keys(combo: str, focused: Control | None, mac: bool = False) -> str | None:
    """combo in der Schreibweise "Strg+S" (Namen aus der Vorschau)."""
    keys = combo.casefold()
    held = _combo(keys)
    if focused is not None and focused.password and not held & {"tab", "esc"}:
        return "nie"
    if held in _ASK_KEYS:
        return "frage"
    if not mac and "alt" in held and any(len(key) == 1 for key in held):
        return "frage"  # Alt+Buchstabe drückt den Knopf: Alt+S verschickt in Outlook
    if mac and keys in ("rück", "entf") and (focused is None or focused.kind != "Feld"):
        return "frage"  # in Listen (Mail, Notizen) löscht die Rücktaste den Eintrag
    if held & {"enter", "leertaste"} and focused is not None:
        verdict = judge_click(focused)  # ein fokussierter Knopf wird damit gedrückt
        if verdict:
            return verdict
        if keys == "enter" and focused.kind == "Feld" and not is_search_field(focused):
            return "frage"
    return None


class EscWatch:
    """Zweimal Esc stoppt. Läuft in einem Hintergrund-Thread, solange der Pilot arbeitet."""

    def __init__(
        self, down: Callable[[], bool], clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._down, self._clock = down, clock
        self._was_down = False
        self._pressed: float | None = None
        self._stopped: float | None = None
        self._busy = 0.0
        self.quiet_until = 0.0  # eigene Esc-Drücke zählen nicht
        self._thread: threading.Thread | None = None

    def poll(self) -> None:
        down = self._down()
        now = self._clock()
        if down and not self._was_down and now > self.quiet_until:
            if self._pressed is not None and now - self._pressed < ESC_PAUSE:
                self._stopped = now
            self._pressed = now
        self._was_down = down

    def stopped_recently(self) -> bool:
        return self._stopped is not None and self._clock() - self._stopped < STOP_SECONDS

    def end(self) -> None:
        self._busy = float("-inf")

    def start(self) -> None:
        self._busy = self._clock()
        if self._thread is not None and self._thread.is_alive():
            return

        def run() -> None:
            while self._clock() - self._busy < WATCH_SECONDS:
                try:
                    self.poll()
                except Exception:  # die Tastenabfrage darf den Server nie beenden
                    return
                time.sleep(0.025)

        self._thread = threading.Thread(target=run, daemon=True, name="pilot-esc")
        self._thread.start()
