"""Aktionen PC -> Mac (ADR-047 Abschnitt 3, ADR-053).

Der Mac baut die Verbindung auf (`/v1/events?nur=aktionen`); der PC schickt darüber nur Einträge
der festen Liste. Ausgelöst wird ausschließlich durch feste Befehle aus Masters eigenem Satz: Das
Modell hat dafür kein Werkzeug, Fremdinhalt (Web, Mail, Dateien) kann also nichts auslösen.
Offenes lebt nur im Arbeitsspeicher und verfällt; nachgeholt wird nichts."""

import asyncio
import re
import secrets
import time
from collections import deque
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal

from jarvis_core.agent.befehle import heard_as_said
from jarvis_core.agent.geraete import DeviceRegistry
from jarvis_core.policy.fernaktionen import check

TIMEOUT_SECONDS = 30.0
PHOTO_SECONDS = 60.0
RIGHT = "aktionen"
PHOTO_RIGHT = "kamerabild"

type Order = tuple[str, dict[str, Any]]
type Outcome = Literal["ok", "abgelehnt", "fehler", "unklar", "nicht_verbunden"]

# Von welchem eigenen Gerät die laufende Anfrage kommt (aus dem Token), sonst None.
current_device: ContextVar[str | None] = ContextVar("current_device", default=None)
# Ihre Anfrage-Nummer (ADR-049): daran bindet sich ein Foto.
current_request: ContextVar[str | None] = ContextVar("current_request", default=None)

REPLIES: dict[Outcome, str] = {
    "ok": "Am Mac erledigt.",
    "abgelehnt": "Der Mac hat das nicht erlaubt.",
    "fehler": "Am Mac hat das nicht geklappt.",
    "unklar": "Der Mac hat nicht geantwortet: unklar, ob es ausgeführt wurde.",
    "nicht_verbunden": "Der Mac ist nicht verbunden.",
}
NOT_FROM_HERE = "Aktionen am Mac nehme ich nur von dir am PC oder am Mac selbst an."

_AT_MAC = r"(?:am|auf dem|auf meinem) (?:mac ?book(?: air)?|mac|laptop)"
_PREFIX = re.compile(rf"^{_AT_MAC}\s*[:,]?\s+", re.IGNORECASE)
_INFIX = re.compile(rf"\s+{_AT_MAC}\b", re.IGNORECASE)
# Whisper hört "am Mac" gern als "am Markt", "am Mack" oder "am Markoff 30" (gemessen 29.12.).
_MISHEARD = re.compile(
    r"\s+(?:am|an) (?:mark(?:t|e)?|mack)(?P<auf>\s?(?:auf|off))?\b", re.IGNORECASE
)
_MUSIC = r"(?:die )?(?:musik|wiedergabe)"
_ORDERS: tuple[tuple[re.Pattern[str], str, str | None], ...] = tuple(
    (re.compile(pattern, re.IGNORECASE), action, value)
    for pattern, action, value in (
        (
            r"(?:öffne|starte) (?:die app |das programm )?"
            r"(?!(?:die|das|der|den|eine?[nms]?|mein\w*) )"
            r"(?P<v>[\w.+-]+(?: [\w.+-]+){0,3})",
            "app",
            None,
        ),
        (
            r"(?:(?:stell|setz|mach)e? )?(?:die )?lautstärke (?:auf )?(?P<v>\d{1,3})"
            r"(?: ?(?:prozent|%))?",
            "lautstaerke",
            None,
        ),
        (
            r"(?:mach(?:e)? )?(?:(?:die musik|den ton|es) )?"
            r"(?:(?:etwas|ein bisschen|ein wenig) )?(?P<v>lauter|leiser)",
            "richtung",
            None,
        ),
        (rf"(?:pausiere|stoppe?) {_MUSIC}|{_MUSIC} (?:aus|pause|stopp?)", "medien", "stopp"),
        (rf"{_MUSIC} (?:weiter|an)|spiel(?:e)? {_MUSIC}(?: weiter)?", "medien", "start_pause"),
        (r"(?:das )?nächste[sr]? (?:lied|titel|song)", "medien", "weiter"),
        (r"(?:das |den )?(?:vorige|vorherige|letzte)[srn]? (?:lied|titel|song)", "medien",
         "zurueck"),
        (r"zeig(?:e)? (?:die |eine )?(?:mitteilung|nachricht):? (?P<v>.+)", "mitteilung", None),
    )
)  # fmt: skip


def parse_order(message: str) -> Order | None:
    """Nur wenn der ganze Satz genau so ein Auftrag mit "am Mac" ist. Ein verhörtes "am Markt" zählt
    nur, wenn der Satz damit eine App mit einem Wort, die Lautstärke oder Medien steuert; nie bei
    einer Mitteilung, deren Text den Markt selbst nennen kann."""
    order = _parse(message)
    if order is not None or not _MISHEARD.search(message):
        return order
    order = _parse(_MISHEARD.sub(lambda m: " am Mac" + (" auf" if m["auf"] else ""), message, 1))
    if order is None or order[0] == "mitteilung":
        return None
    return None if order[0] == "app" and " " in order[1]["name"] else order


def _parse(message: str) -> Order | None:
    text = heard_as_said(message).strip()
    text = re.sub(r"^bitte ", "", text, flags=re.IGNORECASE).rstrip(" .!")
    if _PREFIX.match(text):
        text = _PREFIX.sub("", text, count=1)
    elif _INFIX.search(text):
        text = _INFIX.sub("", text, count=1)
    else:
        return None
    text = re.sub(r"^bitte ", "", text, flags=re.IGNORECASE)
    for pattern, action, fixed in _ORDERS:
        found = pattern.fullmatch(text)
        if found is None:
            continue
        value: Any = fixed if fixed is not None else found["v"]
        if action == "richtung":
            return "lautstaerke", check("lautstaerke", {"richtung": value.lower()})
        field = {"app": "name", "lautstaerke": "prozent", "medien": "befehl"}.get(action, "text")
        if action == "app" and re.search(r"\b(?:und|oder|dann)\b", value, re.IGNORECASE):
            return None
        try:
            args = check(action, {field: int(value) if action == "lautstaerke" else value})
        except ValueError:
            return None
        return action, args
    return None


@dataclass(frozen=True)
class Action:
    id: str
    name: str
    args: dict[str, Any]
    expires: float  # monotone Uhr; danach wird nicht mehr ausgeliefert


@dataclass(frozen=True)
class PhotoRequest:
    id: str
    anfrage: str  # Nummer der offenen Chat-Anfrage desselben Geräts
    expires: float


class ActionHub:
    """Offene Verbindungen der Geräte und was auf eine Antwort wartet. Lebt in der Event-Loop."""

    def __init__(self, registry: DeviceRegistry, timeout: float = TIMEOUT_SECONDS) -> None:
        self.registry = registry
        self.timeout = timeout
        self._streams: list[tuple[str, asyncio.Queue[Any]]] = []  # neueste zuletzt
        self._pending: dict[str, tuple[str, asyncio.Future[Outcome]]] = {}
        self._photos: dict[str, tuple[str, asyncio.Future[bytes | Outcome]]] = {}
        self._photographed: deque[tuple[str, str]] = deque(maxlen=500)

    def _with_right(self, right: str = RIGHT) -> set[str]:
        return {d.name for d in self.registry.devices() if right in d.rechte}

    def may_photograph(self, device: str) -> bool:
        return device in self._with_right(PHOTO_RIGHT)

    async def photo(self, device: str, request: str) -> "bytes | Outcome":
        """Genau ein Foto für diese offene Anfrage dieses Geräts; das Bild bleibt im Speicher."""
        if not self.may_photograph(device) or (device, request) in self._photographed:
            return "abgelehnt"
        queue = self.queue_of(device)
        if queue is None:
            return "nicht_verbunden"
        self._photographed.append((device, request))
        number = secrets.token_hex(12)
        answer: asyncio.Future[bytes | Outcome] = asyncio.get_running_loop().create_future()
        self._photos[number] = (device, answer)
        queue.put_nowait(PhotoRequest(number, request, time.monotonic() + PHOTO_SECONDS))
        try:
            return await asyncio.wait_for(answer, PHOTO_SECONDS)
        except TimeoutError:
            return "unklar"
        finally:
            self._photos.pop(number, None)

    def expects_photo(self, number: str, device: str) -> bool:
        waiting = self._photos.get(number)
        return waiting is not None and waiting[0] == device and not waiting[1].done()

    def answer_photo(self, number: str, device: str, photo: "bytes | Outcome") -> bool:
        if not self.expects_photo(number, device):
            return False
        self._photos.pop(number)[1].set_result(photo)
        return True

    def available(self) -> bool:
        """Hat überhaupt ein Gerät das Recht? Sonst bleibt alles wie ohne diese Funktion."""
        return bool(self._with_right())

    @contextmanager
    def connect(self, device: str) -> Generator[asyncio.Queue[Any]]:
        entry: tuple[str, asyncio.Queue[Any]] = (device, asyncio.Queue())
        self._streams.append(entry)
        try:
            yield entry[1]
        finally:
            self._streams.remove(entry)

    def connected(self, device: str) -> bool:
        return any(name == device for name, _ in self._streams)

    def target(self, requester: str | None) -> str | None:
        """Vom Gerät selbst nur dieses; am PC verlangt das zuletzt verbundene mit dem Recht."""
        allowed = self._with_right()
        if requester is not None:
            return requester if requester in allowed else None
        return next((n for n, _ in reversed(self._streams) if n in allowed), None)

    def queue_of(self, device: str) -> "asyncio.Queue[Any] | None":
        return next((q for n, q in reversed(self._streams) if n == device), None)

    async def send(self, device: str, action: str, args: dict[str, Any]) -> Outcome:
        queue = self.queue_of(device)
        if queue is None:
            return "nicht_verbunden"
        number = secrets.token_hex(12)
        answer: asyncio.Future[Outcome] = asyncio.get_running_loop().create_future()
        self._pending[number] = (device, answer)
        queue.put_nowait(Action(number, action, args, time.monotonic() + self.timeout))
        try:
            return await asyncio.wait_for(answer, self.timeout)
        except TimeoutError:
            return "unklar"
        finally:
            self._pending.pop(number, None)

    def answer(self, number: str, device: str, outcome: Outcome) -> bool:
        """Nur das Gerät, dem die Aktion geschickt wurde; nur einmal und nur rechtzeitig."""
        waiting = self._pending.get(number)
        if waiting is None or waiting[0] != device or waiting[1].done():
            return False
        del self._pending[number]
        waiting[1].set_result(outcome)
        return True

    def live(self, item: "Action | PhotoRequest") -> bool:
        waiting = self._photos if isinstance(item, PhotoRequest) else self._pending
        return item.id in waiting and time.monotonic() < item.expires

    def cancel_all(self) -> None:
        """Not-Aus: nichts Offenes wird mehr ausgeliefert oder angenommen."""
        pending, self._pending = self._pending, {}
        photos, self._photos = self._photos, {}
        for _, answer in [*pending.values(), *photos.values()]:
            if not answer.done():
                answer.set_result("unklar")
