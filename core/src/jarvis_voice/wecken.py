"""Den PC für die Klatsch-Geste öffnen und, wenn er schweigt, im Heimnetz aufwecken (ADR-003,
Nachtrag). Das Wecksignal (Wake-on-LAN) geht nur als lokaler Rundruf, nur an die eingetragene
Gerätenummer und nur, wenn der Router der eingetragene ist. Gerätenummern und Adressen kommen nie
in Ausgaben, Logs oder ins Audit."""

import asyncio
import re
import socket
import sys
import time
from collections.abc import Awaitable, Callable
from typing import Any

from jarvis_core.agent.heimnetz import read_network

BROADCAST = ("255.255.255.255", 9)  # bleibt im eigenen Netz, kein Router reicht ihn weiter
GAP_SECONDS = 300.0  # Mindestabstand zwischen zwei Wecksignalen
WAIT_SECONDS = 180.0  # so lange auf den PC warten
RETRY_SECONDS = 5.0
_MAC = re.compile(r"[0-9a-f]{1,2}([:-])(?:[0-9a-f]{1,2}\1){4}[0-9a-f]{1,2}", re.IGNORECASE)


def parse_mac(text: str) -> bytes | None:
    """Sechs Bytes eines einzelnen Geräts, sonst None (auch für Rundruf und Gruppen)."""
    if not _MAC.fullmatch(text.strip()):
        return None
    mac = bytes(int(part, 16) for part in re.split("[:-]", text.strip()))
    return None if mac[0] & 1 or not any(mac) else mac


def send_magic_packet(mac: bytes, make: Callable[..., socket.socket] = socket.socket) -> None:
    with make(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(b"\xff" * 6 + mac * 16, BROADCAST)


def ask_pc() -> dict[str, Any]:
    """Das HUD am PC öffnen (vorhandener Weg, `/v1/hud/open`)."""
    from mcp_servers.pcnode import server  # lokal: nur beim Mac mit eingerichtetem PC

    return server.hud_data(server.http_send, geste=True)


class PcOpener:
    def __init__(
        self,
        mac: str,
        router: str,
        *,
        ask: Callable[[], dict[str, Any]] = ask_pc,
        send: Callable[[bytes], None] = send_magic_packet,
        network: Callable[[], tuple[str | None, dict[str, str]]] = read_network,
        note: Callable[[], None] = lambda: None,  # Audit, ohne Inhalte
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self._mac = parse_mac(mac)
        self._router = parse_mac(router)
        if (mac or router) and (self._mac is None or self._router is None):
            print(
                "Hinweis: Aufwecken ist aus (pc_wecken_mac und pc_wecken_router prüfen).",
                file=sys.stderr,
            )
        self._ask, self._send, self._network, self._note = ask, send, network, note
        self._clock, self._sleep = clock, sleep
        self._sent_at: float | None = None
        self._task: asyncio.Task[None] | None = None

    def start(self) -> asyncio.Task[None]:
        """Läuft nebenher; läuft schon einer, bleibt es bei ihm."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._open())
        return self._task

    def cancel(self) -> None:
        """Not-Aus, "Stopp", Schlaf oder Ende: nichts mehr senden und nicht weiter warten."""
        if self._task is not None:
            self._task.cancel()

    def _at_home(self) -> bool:
        gateway, neighbours = self._network()
        return parse_mac(neighbours.get(gateway or "", "")) == self._router

    async def _silent(self) -> bool:
        """True, wenn der PC gar nicht antwortet. Eine Absage heißt: er ist an."""
        result = await asyncio.to_thread(self._ask)
        return result.get("ok") is not True and result.get("grund") == "unreachable"

    async def _open(self) -> None:
        try:
            if not await self._silent() or self._mac is None or self._router is None:
                return
            now = self._clock()
            if self._sent_at is not None and now - self._sent_at < GAP_SECONDS:
                return
            if not await asyncio.to_thread(self._at_home):
                print("Hinweis: nicht im Heimnetz, kein Wecksignal.", file=sys.stderr)
                return
            self._sent_at = now
            self._send(self._mac)
            self._note()
            print("Wecksignal an den PC geschickt.", file=sys.stderr)
            while self._clock() - now < WAIT_SECONDS:
                await self._sleep(RETRY_SECONDS)
                if not await self._silent():
                    return
        except Exception as exc:  # nie mit Adresse, nie den Sprachclient stören
            print(f"Hinweis: PC öffnen ({type(exc).__name__}).", file=sys.stderr)
