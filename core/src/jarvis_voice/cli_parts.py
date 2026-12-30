"""Bausteine, die `cli.py` (Textmodus) und `run.py` (echtes Mikrofon) gemeinsam nutzen."""

import contextlib
from collections.abc import AsyncIterator
from urllib.parse import urlsplit

import typer

from jarvis_core.config import Settings
from jarvis_core.secrets import SecretsError, read_secret_field
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.protocols import State
from jarvis_voice.reise import TravelCoreClient
from mcp_servers.tailnet import over_tailnet


class ConsoleIndicator:
    """Zeigt jeden Zustandswechsel in der Konsole (Mikrofon-Anzeige, Masterauftrag §6)."""

    def show(self, state: State) -> None:
        # Die Anzeige ist nur Komfort: Ein ungültiges Konsolenhandle (Windows error 6, z. B. in
        # manchen Terminals) darf den Sprachclient nicht beenden.
        with contextlib.suppress(OSError):
            typer.echo(f"● {state.value}", err=True)

    def cue(self, name: str) -> None:
        del name  # Hinweistöne kommen mit der Audio-Ausgabe (Block B)


def core_client(settings: Settings) -> HttpCoreClient:
    token: str | None = None
    # Mit Geräte-Token (ADR-047) nie ersatzweise das Haupt-Token: ohne Eintrag lehnt der Core ab.
    entry = "geraet_token" if settings.voice.geraet_token else "api_token"
    with contextlib.suppress(SecretsError):
        token = read_secret_field(entry, "token")
    own: str | None = None
    with contextlib.suppress(SecretsError):
        own = read_secret_field("api_token", "token")
    here = f"http://127.0.0.1:{settings.port}"
    if settings.voice.reisemodus:
        return TravelCoreClient(settings.voice.core_url, token, here, own)
    route = over_tailnet if settings.voice.geraet_token else None
    core = HttpCoreClient(settings.voice.core_url, token, route=route)
    elsewhere = urlsplit(settings.voice.core_url).hostname not in ("127.0.0.1", "localhost", "::1")
    if settings.voice.klatsch_start and elsewhere:
        core.here = HttpCoreClient(here, own)  # Startlied, wenn der andere Rechner aus ist
    return core


class NullSink:
    async def play(self, pcm: bytes, sample_rate: int) -> None:
        del pcm, sample_rate

    def stop(self) -> None:
        pass


class NoSource:
    async def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    async def frames(self) -> AsyncIterator[bytes]:
        return
        yield b""


class NeverWake:
    def process(self, frame: bytes) -> bool:
        del frame
        return False

    def reset(self) -> None:
        pass
