"""Zugang von außen, auch wenn Tailscale erst nach dem Core da ist.

Nach einem Neustart des Rechners startet der Core oft zuerst. Er läuft dann sofort lokal, und die
Tailnet-Adresse kommt dazu, sobald es sie gibt. Welche Adresse und welche Token gelten, steht
schon beim Start fest; hier wird nur später gelauscht.
"""

import asyncio
import socket
from collections.abc import Callable
from typing import cast

import uvicorn

RETRY_SECONDS = 5.0


class LateAccessServer(uvicorn.Server):
    def __init__(
        self,
        config: uvicorn.Config,
        listen: Callable[[], socket.socket],
        report: Callable[[bool], None],
        every: float = RETRY_SECONDS,
    ) -> None:
        super().__init__(config)
        self._listen = listen
        self._report = report
        self._every = every
        self._opening: asyncio.Task[None] | None = None

    async def startup(self, sockets: list[socket.socket] | None = None) -> None:
        await super().startup(sockets)
        self._opening = asyncio.create_task(self._open_when_possible())

    async def shutdown(self, sockets: list[socket.socket] | None = None) -> None:
        if self._opening is not None:
            self._opening.cancel()
            await asyncio.wait([self._opening])
        await super().shutdown(sockets)

    async def _open_when_possible(self) -> None:
        waiting = False
        while not await self._open():
            if not waiting:  # einmal melden, nicht bei jedem Versuch
                waiting = True
                self._report(False)
            await asyncio.sleep(self._every)
        self._report(True)

    async def _open(self) -> bool:
        make = cast("Callable[..., asyncio.Protocol]", self.config.http_protocol_class)

        def protocol() -> asyncio.Protocol:  # wie uvicorn.Server.startup
            return make(
                config=self.config,
                server_state=self.server_state,
                app_state=self.lifespan.state,
            )

        try:
            sock = self._listen()
        except OSError:
            return False
        try:
            server = await asyncio.get_running_loop().create_server(
                protocol, sock=sock, backlog=self.config.backlog
            )
        except OSError:
            sock.close()
            return False
        self.servers.append(server)  # uvicorn schließt ihn beim Ende mit
        return True
