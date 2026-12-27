"""Aktionen PC -> Mac (ADR-047 Abschnitt 3, ADR-053).

Der Mac baut die Verbindung auf (`/v1/events?nur=aktionen`); der PC schickt darüber nur Einträge
der festen Liste. Ausgelöst wird ausschließlich durch feste Befehle aus Masters eigenem Satz: Das
Modell hat dafür kein Werkzeug, Fremdinhalt (Web, Mail, Dateien) kann also nichts auslösen.
Offenes lebt nur im Arbeitsspeicher und verfällt; nachgeholt wird nichts."""

import asyncio
import re
import secrets
import time
from collections.abc import Generator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any, Literal

from jarvis_core.agent.befehle import heard_as_said
from jarvis_core.agent.geraete import DeviceRegistry
from jarvis_core.policy.fernaktionen import check

TIMEOUT_SECONDS = 30.0
RIGHT = "aktionen"

type Order = tuple[str, dict[str, Any]]
type Outcome = Literal["ok", "abgelehnt", "fehler", "unklar", "nicht_verbunden"]

# Von welchem eigenen Gerät die laufende Anfrage kommt (aus dem Token), sonst None.
current_device: ContextVar[str | None] = ContextVar("current_device", default=None)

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
        (rf"(?:pausiere|stoppe?) {_MUSIC}|{_MUSIC} (?:aus|pause|stopp?)", "medien", "stopp"),
        (rf"{_MUSIC} (?:weiter|an)|spiel(?:e)? {_MUSIC}(?: weiter)?", "medien", "start_pause"),
        (r"(?:das )?nächste[sr]? (?:lied|titel|song)", "medien", "weiter"),
        (r"(?:das |den )?(?:vorige|vorherige|letzte)[srn]? (?:lied|titel|song)", "medien",
         "zurueck"),
        (r"zeig(?:e)? (?:die |eine )?(?:mitteilung|nachricht):? (?P<v>.+)", "mitteilung", None),
    )
)  # fmt: skip


def parse_order(message: str) -> Order | None:
    """Nur wenn der ganze Satz genau so ein Auftrag mit "am Mac" ist."""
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


class ActionHub:
    """Offene Verbindungen der Geräte und was auf eine Antwort wartet. Lebt in der Event-Loop."""

    def __init__(self, registry: DeviceRegistry, timeout: float = TIMEOUT_SECONDS) -> None:
        self.registry = registry
        self.timeout = timeout
        self._streams: list[tuple[str, asyncio.Queue[Any]]] = []  # neueste zuletzt
        self._pending: dict[str, tuple[str, asyncio.Future[Outcome]]] = {}

    def _with_right(self) -> set[str]:
        return {d.name for d in self.registry.devices() if RIGHT in d.rechte}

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

    def live(self, action: Action) -> bool:
        return action.id in self._pending and time.monotonic() < action.expires

    def cancel_all(self) -> None:
        """Not-Aus: nichts Offenes wird mehr ausgeliefert oder angenommen."""
        pending, self._pending = self._pending, {}
        for _, answer in pending.values():
            if not answer.done():
                answer.set_result("unklar")
