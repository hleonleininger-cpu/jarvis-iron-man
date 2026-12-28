"""Reisemodus des Sprachclients (ADR-057): Der PC führt. Ist er nicht erreichbar, antwortet der
Core auf diesem Rechner, aber nur, wenn er sich als Reise-Core meldet (nie ein Cloud-Modell). Der
Wechsel wird angesagt. Das Geräte-Token geht nur an den PC, `api_token` nur an diesen Rechner."""

import asyncio
import contextlib
import ipaddress
import socket
import sys
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from urllib.parse import urlsplit

import httpx2

from jarvis_core.config.settings import TAILNET, TAILNET_V6
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.protocols import (
    CoreConfirm,
    CoreDelta,
    CoreError,
    CoreEvent,
    Transcript,
)

AWAY = "Getrennt vom PC, Reisemodus. "
BACK = "Wieder mit dem PC verbunden. "
NOWHERE = "Der PC ist nicht erreichbar, und hier läuft kein Reise-Core."
PROBE_SECONDS = 2.0
WATCH_SECONDS = 10.0  # so oft schauen die Erinnerungen, ob der PC wieder da ist
MAX_ASKED = 20


def over_tailnet(url: str) -> bool:
    """Ginge eine Verbindung dorthin über Tailscale? Geprüft ohne ein Paket zu senden. Unterwegs,
    mit ausgeschaltetem Tailscale, ginge das Token sonst ins fremde Netz."""
    parts = urlsplit(url)
    host = parts.hostname or ""
    if host == "localhost":
        return True
    with contextlib.suppress(ValueError):
        if ipaddress.ip_address(host).is_loopback:
            return True
    try:
        family, kind, proto, _, address = socket.getaddrinfo(
            host, parts.port or 80, type=socket.SOCK_DGRAM
        )[0]
        with socket.socket(family, kind, proto) as probe:
            probe.connect(address)
            source = ipaddress.ip_address(probe.getsockname()[0])
    except (OSError, ValueError):
        return False
    return source in TAILNET or source in TAILNET_V6


class TravelCoreClient(HttpCoreClient):
    """Der PC-Client wie gehabt; bei fehlendem PC derselbe Aufruf an den Reise-Core hier."""

    def __init__(
        self,
        base_url: str,
        token: str | None,
        local_url: str,
        local_token: str | None,
        *,
        transport: httpx2.AsyncBaseTransport | None = None,
        route: Callable[[str], bool] = over_tailnet,
    ) -> None:
        super().__init__(base_url, token, transport=transport)
        self._here = HttpCoreClient(local_url, local_token, transport=transport)
        self.away = False
        self._asked: dict[str, bool] = {}  # Rückfrage -> kam sie vom Reise-Core?

        async def guard(request: httpx2.Request) -> None:
            if not route(base_url):
                raise httpx2.ConnectError("Tailscale ist nicht verbunden.", request=request)

        self._http.event_hooks = {"request": [guard]}  # gilt für jede Anfrage an den PC

    async def _pc_there(self) -> bool:
        try:
            await self._http.get("/health", timeout=PROBE_SECONDS)
        except httpx2.HTTPError:
            return False
        return True

    async def _travel_core_there(self) -> bool:
        try:
            response = await self._here._http.get("/health", timeout=PROBE_SECONDS)
            return response.json().get("reise") == "1"
        except (httpx2.HTTPError, ValueError, AttributeError):
            return False

    async def ask(self, text: str, session_id: str | None) -> AsyncGenerator[CoreEvent]:
        away = not await self._pc_there()
        if away and not await self._travel_core_there():
            yield CoreError(NOWHERE)
            return
        note = ""
        if away != self.away:
            self.away = away
            note = AWAY if away else BACK
            with contextlib.suppress(OSError):
                print(note.strip(), file=sys.stderr)
        source = self._here.ask(text, session_id) if away else super().ask(text, session_id)
        async with contextlib.aclosing(source) as events:
            async for event in events:
                if note:  # erst mit der Antwort, damit "Einen Moment." bis dahin kommen kann
                    yield CoreDelta(note)
                    note = ""
                if isinstance(event, CoreConfirm):
                    self._asked[event.id] = away
                    while len(self._asked) > MAX_ASKED:
                        del self._asked[next(iter(self._asked))]
                yield event

    async def confirm(
        self, request_id: str, approve: bool, by_voice: bool, phrase: str | None = None
    ) -> bool:
        if self._asked.pop(request_id, self.away):
            return await self._here.confirm(request_id, approve, by_voice, phrase)
        return await super().confirm(request_id, approve, by_voice, phrase)

    async def stop(self) -> None:
        """Not-Aus: an beide, keiner wartet auf den anderen."""
        await asyncio.gather(super().stop(), self._here.stop())

    async def status(self, event: str, **fields: str | bool | int) -> None:
        if self.away:
            await self._here.status(event, **fields)
        else:
            await super().status(event, **fields)

    async def voice_event(self, event: str) -> None:
        if self.away:
            await self._here.voice_event(event)
        else:
            await super().voice_event(event)

    async def recognize(self, pcm: bytes) -> Transcript | None:
        return None if self.away else await super().recognize(pcm)

    async def reminders(self) -> AsyncIterator[str]:
        """Immer nur von einem Core: Wer hört, gilt dort als beliefert. Vom Reise-Core deshalb nur,
        solange der PC fehlt."""
        texts: asyncio.Queue[str] = asyncio.Queue()

        async def pump(source: AsyncIterator[str]) -> None:
            async for text in source:
                texts.put_nowait(text)

        side = ""
        task: asyncio.Task[None] | None = None
        try:
            while True:
                if await self._pc_there():
                    wanted = "pc"
                else:
                    wanted = "hier" if await self._travel_core_there() else ""
                if wanted != side:
                    if task is not None:
                        task.cancel()
                    side, task = wanted, None
                    if wanted:
                        source = (
                            HttpCoreClient.reminders(self)
                            if wanted == "pc"
                            else self._here.reminders()
                        )
                        task = asyncio.create_task(pump(source))
                with contextlib.suppress(TimeoutError):
                    yield await asyncio.wait_for(texts.get(), WATCH_SECONDS)
        finally:
            if task is not None:
                task.cancel()

    async def aclose(self) -> None:
        await self._here.aclose()
        await super().aclose()
