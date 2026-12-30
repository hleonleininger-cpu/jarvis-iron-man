"""Doppelklatschen und dann "Hey Jarvis" am Mac: HUD nach vorn, Startlied, HUD am PC.

Vorhandene Wege: die App öffnen (wie jarvis-start.command), `POST /v1/startmusik` (ohne
Rückfrage nur, wenn eingeschaltet; ADR-026) und `/v1/hud/open` am PC (wie der Mac-Start).
Schweigt der PC, weckt ihn `wecken.py`, wenn eingetragen; fehlt etwas, bleibt es still.
"""

import asyncio
import subprocess
import sys
from pathlib import Path
from typing import Protocol

from jarvis_core.config.settings import VoiceConfig
from jarvis_core.hardware import geste

APP = Path("/Applications/JARVIS HUD.app")


def enabled(config: VoiceConfig, system: str) -> bool:
    if config.klatsch_start and system != "darwin":
        print("Hinweis: klatsch_start gibt es nur am Mac.", file=sys.stderr)
    return config.klatsch_start and system == "darwin"


class SongClient(Protocol):
    async def start_song(self) -> dict[str, str]: ...


def _run(command: list[str]) -> None:
    subprocess.run(command, timeout=10, check=False, capture_output=True)  # noqa: S603


def _show_hud() -> None:
    if APP.exists():
        geste.mark_gesture()  # vorher: das HUD liest die Marke beim Start und beim Holen
        _run(["/usr/bin/open", str(APP)])  # läuft sie schon, kommt das Fenster nach vorn
    else:
        print("Hinweis: JARVIS HUD liegt nicht unter /Applications.", file=sys.stderr)


async def _song(core: SongClient) -> None:
    answer = await core.start_song()
    if answer.get("status") == "fehler":
        print(f"Hinweis: Startlied: {answer.get('text', '')}", file=sys.stderr)


class HudClient(Protocol):
    async def hide_hud(self) -> None: ...


def _hide_on_pc() -> None:
    from mcp_servers.pcnode import server  # lokal: nur beim Mac mit eingerichtetem PC

    server.hud_close_data(server.http_send)  # aus oder nicht eingerichtet: egal, nie wecken


async def hide_all(core: HudClient) -> None:
    """Ruhe: das HUD ausblenden, am Core dieses Rechners und am PC, falls er antwortet."""
    await asyncio.gather(core.hide_hud(), asyncio.to_thread(_hide_on_pc), return_exceptions=True)


class PcStarter(Protocol):
    def start(self) -> object: ...


async def open_all(core: SongClient, pc: PcStarter) -> None:
    """HUD und Lied sofort; der PC läuft nebenher und hält nichts auf (auch nicht beim Wecken)."""
    pc.start()
    results = await asyncio.gather(
        asyncio.to_thread(_show_hud), _song(core), return_exceptions=True
    )
    for result in results:
        if isinstance(result, Exception):
            print(f"Hinweis: Klatschstart ({type(result).__name__}).", file=sys.stderr)
