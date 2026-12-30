"""Doppelklatschen und dann "Hey Jarvis" am Mac: Startlied, HUD und HUD am PC zugleich.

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


async def _song(core: SongClient) -> float | None:
    """Seit wann das Lied klingt (Uhr der Event-Loop), None ohne Lied. Gerechnet wird nur mit
    vergangener Zeit: die Uhren von Mac und PC gehen verschieden."""
    loop = asyncio.get_running_loop()
    began = loop.time()
    answer = await core.start_song()
    now = loop.time()
    status = answer.get("status")
    if status == "fehler":
        print(f"Hinweis: Startlied: {answer.get('text', '')}", file=sys.stderr)
    if status not in ("spielt", "laeuft"):
        return None
    try:
        since = max(0.0, float(answer.get("vor_ms") or 0) / 1000)
    except ValueError:
        since = 0.0
    zero = max(began, now - since)
    print(f"Takt: Lied nach {zero - began:.1f} s, gemeldet nach {now - began:.1f} s.",
          file=sys.stderr)  # fmt: skip
    return zero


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


_opening: set[asyncio.Task[None]] = set()


async def _open_hud() -> None:
    try:
        await asyncio.to_thread(_show_hud)
    except Exception as exc:
        print(f"Hinweis: Klatschstart ({type(exc).__name__}).", file=sys.stderr)


async def open_all(core: SongClient, pc: PcStarter) -> float | None:
    """Lied, HUD und PC gleichzeitig; keiner wartet auf den anderen. Fertig, sobald das Lied
    klingt: gibt den Nullpunkt zurück, None ohne Lied."""
    song = asyncio.ensure_future(_song(core))
    await asyncio.sleep(0)  # die Anfrage fürs Lied geht zuerst hinaus
    hud = asyncio.ensure_future(_open_hud())
    _opening.add(hud)
    hud.add_done_callback(_opening.discard)
    pc.start()
    try:
        return await song
    except asyncio.CancelledError:
        song.cancel()
        raise
    except Exception as exc:
        print(f"Hinweis: Klatschstart ({type(exc).__name__}).", file=sys.stderr)
        return None


async def settle() -> None:
    """Wartet auf ein noch startendes HUD."""
    await asyncio.gather(*_opening)
