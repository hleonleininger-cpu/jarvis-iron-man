"""Allgemeine Bestätigung für CONFIRM-Werkzeuge: Anfrage -> Nutzer sagt Ja/Nein -> Entscheidung.

Nicht kalenderspezifisch: jedes Werkzeug, für das die Policy CONFIRM liefert, nutzt diesen Fluss.
CLI und API beantworten Anfragen über `resolve()`; ohne Antwort gilt nach dem Timeout "Nein".
Die CLI wartet ohne Timeout: dort sitzt der Nutzer vor der Rückfrage und `input()` blockiert
ohnehin, eine späte Antwort darf nicht stillschweigend verworfen werden.

Mit Zeitgrenze entscheidet zusätzlich die Wanduhr: ruhte der Rechner, zählt ein spätes Ja nicht.
Ein `journal` (ADR-047, nur im Server) hält Metadaten der Fragen über einen Neustart fest.
"""

import asyncio
import time
import uuid
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Protocol

DEFAULT_TIMEOUT_SECONDS = 120.0

# Stand einer Rückfrage im Journal
OPEN, ANSWERED, EXPIRED, ABORTED = "offen", "beantwortet", "abgelaufen", "abgebrochen"


@dataclass(frozen=True)
class ConfirmRequest:
    id: str
    tool: str
    preview: str
    question: str
    risk: str = ""  # Risikoklasse des Werkzeugs; leer = unbekannt (dann nie per Stimme bestätigen)
    # Darf per Stimme beantwortet werden (ADR-025)? Entscheidet der Hub beim Anlegen.
    voice_allowed: bool = False
    # Zeigt Bildschirm- oder Kamerainhalt: andere Geräte erfahren nichts davon und sagen nicht Ja.
    only_here: bool = False
    created: float = field(default_factory=time.monotonic, compare=False)


@dataclass(frozen=True)
class ConfirmDone:
    """Rückfrage erledigt (Antwort, Zeitablauf, Not-Aus); `approved` None = Zeitablauf."""

    id: str
    approved: bool | None


class Journal(Protocol):
    def opened(self, request: ConfirmRequest) -> None: ...
    def closed(self, request_id: str, status: str) -> None: ...


class ConfirmationBroker:
    def __init__(self, timeout: float | None = DEFAULT_TIMEOUT_SECONDS) -> None:
        self.timeout = timeout
        self.clock: Callable[[], float] = time.time
        self.journal: Journal | None = None
        self._expires: dict[str, float] = {}  # Wanduhr, nur mit Zeitgrenze
        self._pending: dict[str, asyncio.Future[bool]] = {}
        self._requests: dict[str, ConfirmRequest] = {}
        self._via: dict[str, str] = {}  # Weg der Antwort je Rückfrage ("screen", "voice")
        # Zuhörer (Stream /v1/events): neue und erledigte Rückfragen, auch von anderen Geräten.
        self._listeners: list[asyncio.Queue[ConfirmRequest | ConfirmDone]] = []

    @contextmanager
    def listen(self) -> Generator[asyncio.Queue[ConfirmRequest | ConfirmDone]]:
        queue: asyncio.Queue[ConfirmRequest | ConfirmDone] = asyncio.Queue()
        self._listeners.append(queue)
        try:
            yield queue
        finally:
            self._listeners.remove(queue)

    def open_requests(self) -> list[ConfirmRequest]:
        """Gerade offene Rückfragen (für Clients, die sich erst jetzt verbinden)."""
        return list(self._requests.values())

    def risk_of(self, request_id: str) -> str | None:
        """Risikoklasse einer offenen Rückfrage; None, wenn es sie nicht (mehr) gibt."""
        request = self._requests.get(request_id)
        return None if request is None else request.risk

    def request(self, request_id: str) -> ConfirmRequest | None:
        """Die offene Rückfrage (für die Prüfung einer Antwort per Stimme); None, wenn keine."""
        return self._requests.get(request_id)

    def _publish(self, item: ConfirmRequest | ConfirmDone) -> None:
        for queue in self._listeners:
            queue.put_nowait(item)

    async def ask(
        self,
        tool: str,
        preview: str,
        question: str,
        emit: Callable[[ConfirmRequest], None],
        risk: str = "",
        voice_allowed: bool = False,
        only_here: bool = False,
    ) -> bool | None:
        """Ja/Nein des Nutzers; None, wenn bis zum Timeout keine Antwort kam."""
        answer, _via = await self.ask_with_via(
            tool, preview, question, emit, risk, voice_allowed, only_here
        )
        return answer

    async def ask_with_via(
        self,
        tool: str,
        preview: str,
        question: str,
        emit: Callable[[ConfirmRequest], None],
        risk: str = "",
        voice_allowed: bool = False,
        only_here: bool = False,
    ) -> tuple[bool | None, str]:
        """Wie `ask`, dazu der Weg der Antwort ("screen" oder "voice") fürs Audit (ADR-025)."""
        request = ConfirmRequest(
            uuid.uuid4().hex, tool, preview, question, risk, voice_allowed, only_here
        )
        future: asyncio.Future[bool] = asyncio.get_running_loop().create_future()
        self._pending[request.id] = future
        self._requests[request.id] = request
        answer: bool | None = None
        status = ABORTED  # alles außer Antwort und Zeitablauf: niemand wartet mehr
        if self.timeout is not None:
            self._expires[request.id] = self.clock() + self.timeout
        try:
            if self.journal is not None:
                self.journal.opened(request)
            emit(request)
            self._publish(request)
            answer = await asyncio.wait_for(future, self.timeout)
            status = ANSWERED
            return answer, self._via.get(request.id, "screen")
        except TimeoutError:
            status = EXPIRED
            return None, "screen"
        finally:
            self._pending.pop(request.id, None)
            self._requests.pop(request.id, None)
            self._via.pop(request.id, None)
            self._expires.pop(request.id, None)
            if self.journal is not None:
                self.journal.closed(request.id, status)
            self._publish(ConfirmDone(request.id, answer))

    def resolve(self, request_id: str, approve: bool, via: str = "screen") -> bool:
        """Beantwortet eine Anfrage (threadsicher). False, wenn unbekannt, schon beantwortet oder
        ein Ja zu spät kommt."""
        future = self._pending.pop(request_id, None)
        if future is None or future.done():
            return False
        expires = self._expires.get(request_id)
        if approve and expires is not None and self.clock() > expires:
            if self.journal is not None:
                self.journal.closed(request_id, EXPIRED)
            future.get_loop().call_soon_threadsafe(_expire, future)
            return False
        self._via[request_id] = via
        future.get_loop().call_soon_threadsafe(_set_result, future, approve)
        return True

    def reject_all(self) -> int:
        """Not-Aus: beantwortet alle offenen Rückfragen mit Nein. Gibt deren Anzahl zurück."""
        pending = list(self._pending)
        return sum(self.resolve(request_id, False) for request_id in pending)


def _set_result(future: "asyncio.Future[bool]", value: bool) -> None:
    if not future.done():
        future.set_result(value)


def _expire(future: "asyncio.Future[bool]") -> None:
    if not future.done():
        future.set_exception(TimeoutError())
