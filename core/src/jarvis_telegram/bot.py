"""Telegram-Client (M17.9, ADR-038): Masters Textnachrichten an den lokalen Core und zurück.

Dünner Client wie der Sprachclient. Er fragt selbst bei Telegram nach (kein offener Port) und
spricht mit dem Core über /v1/chat mit dem Kennzeichen "telegram"; die engen Rechte setzt der Core.
Nachrichteninhalte und das Bot-Token werden nirgends ausgegeben oder protokolliert."""

import asyncio
import logging
import sys
import time
from collections.abc import AsyncIterator, Callable
from typing import Any, Protocol, cast

import httpx2

from jarvis_voice.protocols import CoreConfirm, CoreDelta, CoreError, CoreEvent

API = "https://api.telegram.org"
POLL_SECONDS = 50
RETRY_SECONDS = 10.0
MAX_AGE_SECONDS = 300  # was länger lag (Rechner aus), wird nicht mehr ausgeführt
MAX_MESSAGE = 4000  # Telegram nimmt höchstens 4096 Zeichen
STOP_WORDS = frozenset({"stop", "stopp", "/stop", "not-aus", "notaus"})
NEEDS_SCREEN = "Das braucht deine Bestätigung am Rechner."


class Core(Protocol):
    def ask(self, text: str, session_id: str | None) -> AsyncIterator[CoreEvent]: ...

    async def confirm(
        self, request_id: str, approve: bool, by_voice: bool, phrase: str | None = None
    ) -> bool: ...

    async def stop(self) -> None: ...


class Sender(Protocol):
    async def send(self, chat_id: int, text: str) -> None: ...


class Telegram:
    def __init__(self, token: str, transport: httpx2.AsyncBaseTransport | None = None) -> None:
        # Das Token steht in der Adresse: Anfragen dürfen deshalb nirgends protokolliert werden.
        for name in ("httpx2", "httpcore2"):
            logging.getLogger(name).setLevel(logging.WARNING)
        self._http = httpx2.AsyncClient(
            base_url=f"{API}/bot{token}/", trust_env=False, transport=transport,
            timeout=httpx2.Timeout(POLL_SECONDS + 10, connect=10.0),
        )  # fmt: skip

    async def updates(self, offset: int) -> list[dict[str, Any]]:
        body = {"offset": offset, "timeout": POLL_SECONDS, "allowed_updates": ["message"]}
        response = await self._http.post("getUpdates", json=body)
        response.raise_for_status()
        return cast("list[dict[str, Any]]", response.json().get("result") or [])

    async def send(self, chat_id: int, text: str) -> None:
        for start in range(0, len(text), MAX_MESSAGE):
            body = {"chat_id": chat_id, "text": text[start : start + MAX_MESSAGE]}
            (await self._http.post("sendMessage", json=body)).raise_for_status()

    async def aclose(self) -> None:
        await self._http.aclose()


class Poller(Sender, Protocol):
    async def updates(self, offset: int) -> list[dict[str, Any]]: ...


def _stderr(text: str) -> None:
    print(text, file=sys.stderr)


class Bot:
    def __init__(
        self,
        telegram: Sender,
        core: Core,
        chat_id: int | None,
        clock: Callable[[], float] = time.time,
        note: Callable[[str], None] = _stderr,
        retry_seconds: float = RETRY_SECONDS,
    ) -> None:
        self._telegram, self._core, self._chat_id = telegram, core, chat_id
        self._clock, self._note, self._retry = clock, note, retry_seconds
        self._one_at_a_time = asyncio.Lock()
        self._tasks: set[asyncio.Task[None]] = set()

    async def handle(self, update: dict[str, Any]) -> None:
        message = cast("dict[str, Any]", update.get("message") or {})
        chat = cast("dict[str, Any]", message.get("chat") or {})
        sender = cast("dict[str, Any]", message.get("from") or {})
        if chat.get("type") != "private":
            return
        if self._chat_id is None:
            self._note(
                f"Nachricht aus Chat {chat.get('id')}. Ist das deiner, trage in jarvis.toml unter "
                "[telegram] chat_id ein und starte neu."
            )
            return
        if chat.get("id") != self._chat_id or sender.get("id") != self._chat_id:
            return  # Fremde bekommen keine Antwort
        if self._clock() - float(message.get("date") or 0) > MAX_AGE_SECONDS:
            return
        await self._telegram.send(self._chat_id, await self._reply(message))

    async def _reply(self, message: dict[str, Any]) -> str:
        if "forward_origin" in message or "forward_date" in message:
            return "Weitergeleitete Texte führe ich nicht aus."  # fremder Text ist nie ein Befehl
        text = str(message.get("text") or "").strip()
        if not text:
            return "Ich verstehe hier vorerst nur Text."
        if text == "/start":  # schickt Telegram beim ersten Öffnen eines Bots
            return "JARVIS ist bereit. Schreib einfach, was du brauchst. Mit „Stopp“ halte ich an."
        if text.casefold().strip(".!") in STOP_WORDS:
            await self._core.stop()
            return "Angehalten."
        async with self._one_at_a_time:
            return await self._ask(text)

    async def _ask(self, text: str) -> str:
        parts: list[str] = []
        needs_screen = False
        async for event in self._core.ask(text, None):
            if isinstance(event, CoreDelta):
                parts.append(event.text)
            elif isinstance(event, CoreConfirm):
                needs_screen = True
                await self._core.confirm(event.id, False, by_voice=False)
            elif isinstance(event, CoreError):
                parts.append(event.message)
        if needs_screen:
            parts.append(f"\n{NEEDS_SCREEN}")
        return "".join(parts).strip() or "Darauf habe ich keine Antwort."

    async def poll_once(self, offset: int) -> int:
        """Holt neue Nachrichten und gibt den nächsten Versatz zurück."""
        poller = cast("Poller", self._telegram)
        try:
            updates = await poller.updates(offset)
        except (httpx2.HTTPError, ValueError):
            # Nie die Ausnahme ausgeben: ihre Meldung enthält die Adresse mit dem Token.
            self._note("Telegram ist nicht erreichbar oder lehnt das Token ab.")
            await asyncio.sleep(self._retry)
            return offset
        for update in updates:
            offset = max(offset, int(update.get("update_id", 0)) + 1)
            # Eigene Aufgabe: "Stopp" muss auch durchkommen, während eine Antwort entsteht.
            task = asyncio.ensure_future(self._safely(update))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        return offset

    async def _safely(self, update: dict[str, Any]) -> None:
        try:
            await self.handle(update)
        except httpx2.HTTPError:
            self._note("Eine Antwort ließ sich nicht senden.")

    async def run(self) -> None:
        offset = 0
        while True:
            offset = await self.poll_once(offset)
