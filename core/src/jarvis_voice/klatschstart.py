"""Doppelklatschen und dann "Hey Jarvis" am Mac: HUD nach vorn, Startlied, HUD am PC.

Nur vorhandene Wege: die App öffnen (wie jarvis-start.command), `POST /v1/startmusik` (ohne
Rückfrage nur, wenn eingeschaltet; ADR-026) und `/v1/hud/open` am PC (wie der Mac-Start). Ein
ausgeschalteter PC wird nicht geweckt; fehlt etwas, bleibt es still.
"""

import asyncio
import subprocess
import sys
from pathlib import Path
from typing import Protocol

from jarvis_core.config.settings import VoiceConfig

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
        _run(["/usr/bin/open", str(APP)])  # läuft sie schon, kommt das Fenster nach vorn
    else:
        print("Hinweis: JARVIS HUD liegt nicht unter /Applications.", file=sys.stderr)


def _open_on_pc() -> None:
    from mcp_servers.pcnode import server  # lokal: nur beim Mac mit eingerichtetem PC

    server.hud_data(server.http_send)  # nicht eingerichtet oder aus: Ergebnis egal


async def _song(core: SongClient) -> None:
    answer = await core.start_song()
    if answer.get("status") == "fehler":
        print(f"Hinweis: Startlied: {answer.get('text', '')}", file=sys.stderr)


async def open_all(core: SongClient) -> None:
    """Alles nebeneinander: ein langsamer oder fehlender PC hält weder Lied noch HUD auf."""
    results = await asyncio.gather(
        asyncio.to_thread(_show_hud),
        _song(core),
        asyncio.to_thread(_open_on_pc),
        return_exceptions=True,
    )
    for result in results:
        if isinstance(result, Exception):
            print(f"Hinweis: Klatschstart ({type(result).__name__}).", file=sys.stderr)
