"""Ein Foto vom Mac mit dem Bildmodell dieses Rechners ansehen (ADR-054). Nichts wird
gespeichert; ausgewertet wird nur auf 127.0.0.1, nie mit einem Cloud-Modell."""

from collections.abc import Awaitable, Callable
from urllib.parse import urlsplit

from jarvis_core.config import Settings
from mcp_servers.camera.server import INSTRUCTIONS, QUESTION
from mcp_servers.screen import vision
from mcp_servers.screen.adapter import ScreenError

type Describe = Callable[[bytes, str], Awaitable[str]]


def local_describer(settings: Settings) -> Describe | None:
    """None ohne eingetragenes Bildmodell oder wenn Ollama nicht auf diesem Rechner läuft: dann
    wird gar nicht erst fotografiert."""
    model = settings.geraete.bildmodell
    url = settings.ollama_base_url.removesuffix("/").removesuffix("/v1")
    if not model or urlsplit(url).hostname not in vision.LOOPBACK:
        return None

    async def describe(jpeg: bytes, question: str) -> str:
        return await vision.describe(jpeg, question, url, model, instructions=INSTRUCTIONS)

    return describe


__all__ = ["QUESTION", "Describe", "ScreenError", "local_describer"]
