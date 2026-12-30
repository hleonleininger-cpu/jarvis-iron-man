"""Der Spotify-Server fürs Startlied (ADR-026): startet beim Klatschen und bleibt bis nach dem
Ausblenden offen. Ein eigener Hub mit nur diesem einen Server; Policy und Audit wie sonst."""

import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import asynccontextmanager, suppress

from jarvis_core.mcp_hub.hub import McpHub


class SongStage:
    def __init__(self, make: Callable[[], McpHub]) -> None:
        self._make = make
        self._lock = asyncio.Lock()  # immer nur ein Aufruf; der nächste wartet auf ihn
        self._hub: McpHub | None = None
        self._timer: asyncio.TimerHandle | None = None
        self._closing: set[asyncio.Task[None]] = set()

    @asynccontextmanager
    async def use(self, keep: Callable[[], float]) -> AsyncGenerator[McpHub]:
        """Den offenen Server nutzen oder ihn starten. Danach bleibt er `keep()` Sekunden offen,
        nach einem Fehler oder Abbruch gar nicht."""
        async with self._lock:
            self._forget_timer()
            if self._hub is None:
                hub = self._make()
                await hub.__aenter__()
                self._hub = hub
            seconds = 0.0
            try:
                yield self._hub
                seconds = keep()
            finally:
                if seconds > 0:
                    self._timer = asyncio.get_running_loop().call_later(seconds, self.close_soon)
                else:
                    await self._shut()

    def close_soon(self) -> None:
        """Nicht wartend (Not-Aus): schließt, sobald kein Aufruf mehr läuft."""
        if self._hub is not None:
            task = asyncio.create_task(self.close())
            self._closing.add(task)
            task.add_done_callback(self._closing.discard)

    async def close(self) -> None:
        async with self._lock:
            self._forget_timer()
            await self._shut()

    def _forget_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    async def _shut(self) -> None:
        hub, self._hub = self._hub, None
        if hub is not None:
            with suppress(Exception):
                await hub.__aexit__(None, None, None)
