"""Begrüßung nach der Klatsch-Geste am Mac (`[voice] klatsch_begruessung`, ADR-062).

Feste Sätze ohne Modell. Die Antwort wird nur hier ausgewertet: sie geht nie zum Core und damit
nie in Gesprächsverlauf oder Audit. Den Ablauf selbst führt `session.py`.
"""

import asyncio
import functools
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

from jarvis_core.config.settings import Settings
from jarvis_voice.commands import normalize

# Ab dem Tonbeginn des Lieds (ohne Lied: ab der Geste) voll zu hören, dann wird es ausgeblendet.
# So lange dauert auch die Animation (hud/).
ANIMATION_SECONDS = 10.0
ANSWER_SECONDS = 8.0  # so lange darf die Antwort auf sich warten lassen
PAUSE_SECONDS = 15.0  # Ausblenden etwa 3 s; länger hält ein hängender Core nicht auf
OPEN_SECONDS = 20.0  # ebenso der PC beim Öffnen der App

QUESTION = "Hey {anrede}, haben Sie gut geschlafen?"
SORRY = "Oh, das tut mir leid."
CLOSING = (
    "{anrede}, lassen Sie uns erst in der Disziplin-App die Sachen eintragen, "
    "dann können wir loslegen."
)
PC_OFF = "Der PC ist nicht erreichbar, die Disziplin-App habe ich nicht geöffnet."
NOT_OPENED = "Die Disziplin-App konnte ich am PC nicht öffnen."
NO_PAGE = "Die Disziplin-App ist hier noch nicht eingetragen."

_OPENED = re.compile(r"wird geöffnet|ist geöffnet|(?:ist|sind) offen")  # wie service._opened_there
_GOOD = re.compile(r"\bnicht (?:so )?schlecht\b")
_BAD = re.compile(
    r"^(?:nein|nee|nö|no)\b|\b(?:schlecht|mies|miserabel|furchtbar|schrecklich|unruhig|kaum)\b"
    r"|\bnicht (?:so |besonders |wirklich |gerade |sehr )?(?:gut|viel)\b"
    r"|\bgar nicht\b|\bnicht geschlafen\b"
)


def slept_badly(answer: str) -> bool:
    return _BAD.search(_GOOD.sub("", normalize(answer))) is not None


def reply(anrede: str, answer: str) -> str:
    closing = CLOSING.format(anrede=anrede)
    return f"{SORRY} {closing}" if slept_badly(answer) else closing


@dataclass(frozen=True)
class Greeting:
    """Was die Sitzung für die Begrüßung braucht."""

    address: str
    pause: Callable[[], Awaitable[None]]  # nur das eigene Startlied
    open_app: Callable[[], Awaitable[str]]  # "" = geöffnet, sonst der ehrliche Satz


def _order(text: str) -> dict[str, Any]:
    from mcp_servers.pcnode import server  # lokal: nur beim Mac mit eingerichtetem PC

    return server.order_data(text)


async def open_discipline(name: str, order: Callable[[str], dict[str, Any]] = _order) -> str:
    """Die Seite der Disziplin-App am PC, mit dem vorhandenen Auftrag "Öffne <Name>". Die Antwort
    des PCs ist fremder Text: nur auswerten, nie vorlesen."""
    if not name:
        return NO_PAGE
    try:
        result = await asyncio.wait_for(asyncio.to_thread(order, f"Öffne {name}"), OPEN_SECONDS)
    except TimeoutError:
        return PC_OFF
    if result.get("ok") is True and _OPENED.search(str(result.get("antwort", ""))):
        return ""
    return PC_OFF if result.get("grund") in ("unreachable", "timeout") else NOT_OPENED


class SongPauser(Protocol):
    async def pause_song(self) -> None: ...


def build(settings: Settings, core: SongPauser) -> Greeting | None:
    if not settings.voice.klatsch_begruessung:
        return None
    name = settings.heartbeat.disziplin_seite.strip()
    return Greeting(settings.anrede, core.pause_song, functools.partial(open_discipline, name))
