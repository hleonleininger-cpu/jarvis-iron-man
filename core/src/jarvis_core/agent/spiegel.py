"""Spiegel (ADR-034): das HUD dieses Rechners zeigt auch, was der Core eines anderen Rechners tut.

Beispiel: Master spricht am Mac, der Mac-Core ist die Steuerzentrale (ADR-032). Der PC-Core hört
im Hintergrund auf `/v1/events` des Mac-Cores und gibt dessen Zustand (Hört zu, Denkt, Spricht,
Mikrofon, Pegel) an den eigenen Status-Bus weiter. So "ploppt" das Gehirn im PC-HUD ebenfalls auf,
ohne dass das HUD je mit einem fremden Core spricht (es bleibt bei localhost, ADR-024).

Nur Status-Arten aus `MIRRORED`, nur erlaubte Felder, nie Inhalte, Rückfragen oder Erinnerungen.
Die Adresse steht im OS-Schlüsselbund (Eintrag "mac_spiegel"; ein Token nur, wenn der Mac-Core
eines verlangt) und muss privat oder im Tailnet liegen (ADR-003). Nur eine Richtung einrichten
(Mac -> PC), sonst spiegeln sich zwei Cores gegenseitig. Läuft ohne Modell; Logs nennen
weder Adresse noch Token.
"""

import asyncio
import ipaddress
import json
from collections.abc import AsyncIterator, Callable
from typing import Final
from urllib.parse import urlparse

import httpx2
import structlog

from jarvis_core.config.settings import MirrorConfig
from jarvis_core.secrets.store import SecretsError, read_secret_field
from jarvis_core.status import FIELDS, StatusBus, StatusError, Value

log = structlog.get_logger("jarvis.spiegel")
SECRET: Final = "mac_spiegel"
MIRRORED: Final = frozenset({"state", "mic", "level", "thinking", "heartbeat", "view", "agent"})
RETRY_MIN_SECONDS: Final = 2.0
RETRY_MAX_SECONDS: Final = 30.0
CONFIG_RETRY_SECONDS: Final = 60.0
PRIVATE_SUFFIXES: Final = (".local", ".lan", ".home.arpa", ".internal", ".ts.net")
TAILNET: Final = ipaddress.ip_network("100.64.0.0/10")

type Lines = Callable[[str, str], AsyncIterator[str]]
type Access = Callable[[], tuple[str, str] | None]  # (Adresse, Token oder "")


def is_private_host(host: str) -> bool:
    name = host.strip("[]").lower().rstrip(".")
    if not name:
        return False
    try:
        ip = ipaddress.ip_address(name)
    except ValueError:
        return name == "localhost" or "." not in name or name.endswith(PRIVATE_SUFFIXES)
    return ip.is_loopback or ip.is_private or ip in TAILNET


def load_access() -> tuple[str, str] | None:
    try:
        url = read_secret_field(SECRET, "url")
        token = read_secret_field(SECRET, "token")
    except SecretsError:
        return None
    return (url.rstrip("/"), token or "") if url else None


async def http_lines(url: str, token: str) -> AsyncIterator[str]:
    """Zeilen von `/v1/events` des anderen Cores; endet bei Abbruch, Fehlerstatus wirft."""
    timeout = httpx2.Timeout(None, connect=5.0)  # Dauerstrom mit Lebenszeichen
    async with (
        httpx2.AsyncClient(timeout=timeout, trust_env=False) as client,
        client.stream(
            "GET", f"{url}/v1/events", headers={"authorization": f"Bearer {token}"} if token else {}
        ) as response,
    ):
        if response.status_code != 200:
            raise ConnectionError(f"status {response.status_code}")
        async for line in response.aiter_lines():
            yield line


def parse_block(lines: list[str]) -> tuple[str, dict[str, object]] | None:
    name = ""
    data = ""
    for line in lines:
        if line.startswith("event: "):
            name = line[7:]
        elif line.startswith("data: "):
            data = line[6:]
    if not name or not data:
        return None
    try:
        loaded = json.loads(data)
    except ValueError:
        return None
    return (name, loaded) if isinstance(loaded, dict) else None  # pyright: ignore[reportUnknownVariableType]


class PeerMirror:
    def __init__(
        self,
        config: MirrorConfig,
        bus: StatusBus,
        lines: Lines = http_lines,
        access: Access = load_access,
    ) -> None:
        self._config = config
        self._bus = bus
        self._lines = lines
        self._access = access
        self._seen = False  # es wurde etwas gespiegelt: beim Abbruch den Zustand zurücksetzen

    @property
    def enabled(self) -> bool:
        return self._config.aktiv

    def _publish(self, kind: str, data: dict[str, object]) -> None:
        if kind not in MIRRORED:
            return
        allowed = FIELDS[kind]
        values: dict[str, Value] = {
            k: v
            for k, v in data.items()
            if k in allowed and isinstance(v, str | int | float | bool | None)
        }
        try:
            self._bus.publish(kind, **values)
        except StatusError:
            return  # zu langer Text o. Ä.: lieber nichts spiegeln als etwas Unerlaubtes
        self._seen = True

    def handle(self, name: str, data: dict[str, object]) -> None:
        """Ein Ereignis des anderen Cores. `snapshot` enthält den Stand je Art."""
        if name == "snapshot":
            for kind, fields in data.items():
                if isinstance(fields, dict):
                    self._publish(kind, {str(k): v for k, v in fields.items()})  # pyright: ignore[reportUnknownVariableType,reportUnknownArgumentType]
        else:
            self._publish(name, data)

    def reset(self) -> None:
        """Verbindung weg: nichts darf im HUD als "denkt" oder "hört zu" hängen bleiben."""
        if not self._seen:
            return
        self._seen = False
        for kind, data in (("thinking", {"active": False}), ("mic", {"on": False}),
                           ("state", {"state": "WARTET"})):  # fmt: skip
            self._bus.publish(kind, **data)

    async def follow(self, url: str, token: str) -> int:
        """Spiegelt, bis der Strom endet oder fehlschlägt; Anzahl der gespiegelten Ereignisse."""
        count = 0
        block: list[str] = []
        async for line in self._lines(url, token):
            if line:
                block.append(line)
                continue
            parsed = parse_block(block)
            block = []
            if parsed:
                self.handle(*parsed)
                count += 1
        return count

    async def run(self) -> None:
        delay = RETRY_MIN_SECONDS
        warned = False
        while True:
            access = self._access()
            host = urlparse(access[0]).hostname if access else None
            if access is None or not is_private_host(host or ""):
                if not warned:
                    log.warning("spiegel_not_configured")
                    warned = True
                await asyncio.sleep(CONFIG_RETRY_SECONDS)
                continue
            warned = False
            try:
                if await self.follow(*access):
                    delay = RETRY_MIN_SECONDS
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                log.info("spiegel_disconnected", error=type(exc).__name__)
            self.reset()
            await asyncio.sleep(delay)
            delay = min(delay * 2, RETRY_MAX_SECONDS)
