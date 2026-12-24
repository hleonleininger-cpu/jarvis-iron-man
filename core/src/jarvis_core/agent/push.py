"""Meldung aufs Handy (M16.6, ADR-030): eine Benachrichtigung über ntfy.

Der Text ist immer neutral ("JARVIS hat etwas für dich"); was ansteht, steht erst auf der
JARVIS-Seite, die ein Tipp auf die Meldung über das Tailnet öffnet. Das Thema ist ein langer
Zufallsname im Schlüsselbund (`jarvis secrets generate ntfy`). Nie Inhalte, nie Fehlertexte im Log.
"""

import asyncio
from collections.abc import Callable

import httpx2
import structlog

from jarvis_core.config.settings import PushConfig
from jarvis_core.secrets.store import SecretsError, read_secret_field

log = structlog.get_logger("jarvis.push")

NEUTRAL_TEXT = "{name} hat etwas für dich."
TIMEOUT_SECONDS = 10.0


class Pusher:
    def __init__(
        self,
        config: PushConfig,
        topic: Callable[[], str | None] = lambda: read_secret_field("ntfy", "token"),
        name: str = "JARVIS",
    ) -> None:
        self._config = config
        self._topic = topic
        self._name = name

    @property
    def enabled(self) -> bool:
        return self._config.aktiv

    async def notify(self) -> bool:
        """Schickt die neutrale Meldung. False bei Fehler oder fehlendem Thema."""
        try:
            topic = self._topic()
        except SecretsError:
            topic = None
        if not topic:
            log.warning("push_no_topic")
            return False
        headers = {"Title": self._name, "Priority": "high"}
        if self._config.klick:
            headers["Click"] = self._config.klick
        try:
            async with httpx2.AsyncClient(timeout=TIMEOUT_SECONDS, trust_env=False) as client:
                reply = await client.post(
                    f"{self._config.server.rstrip('/')}/{topic}",
                    content=NEUTRAL_TEXT.format(name=self._name).encode(),
                    headers=headers,
                )
            reply.raise_for_status()
        except httpx2.HTTPError as exc:
            log.warning("push_failed", error=type(exc).__name__)
            return False
        return True

    def send(self, _text: str) -> None:
        """Für den Heartbeat: der Text bleibt zu Hause, nur die neutrale Meldung geht hinaus."""
        task = asyncio.get_running_loop().create_task(self.notify())
        task.add_done_callback(lambda t: t.cancelled() or t.exception())
