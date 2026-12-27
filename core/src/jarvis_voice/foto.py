"""Ein Foto für den PC (ADR-047 Abschnitt 4, ADR-054).

Nur mit `[voice] kamera_an_pc`, nur zu einer gerade offenen eigenen Anfrage, höchstens eines je
Anfrage, und jedes Mal mit Rückfrage hier am Mac. Das Bild bleibt im Arbeitsspeicher."""

import asyncio
import subprocess
from collections import deque
from collections.abc import Awaitable, Callable
from typing import Protocol

from jarvis_core.audit import AuditLog
from jarvis_core.policy import RiskClass
from mcp_servers.camera import mac

ASK_SECONDS = 30
_DIALOG = (
    'display dialog "Foto aufnehmen und an den PC senden?" with title "JARVIS" '
    f'buttons {{"Nein", "Ja"}} default button "Nein" giving up after {ASK_SECONDS}'
)
_YES = "button returned:Ja, gave up:false"  # alles andere gilt als Nein


async def ask_on_screen() -> bool:
    """Ein Fenster am Mac, Vorgabe "Nein". Per Stimme lässt es sich nicht beantworten."""

    def run() -> bool:
        try:
            done = subprocess.run(  # noqa: S603
                ["/usr/bin/osascript", "-e", _DIALOG],
                capture_output=True, text=True, timeout=ASK_SECONDS + 10, check=True,
            )  # fmt: skip
        except (OSError, subprocess.SubprocessError):
            return False
        return done.stdout.strip() == _YES

    return await asyncio.to_thread(run)


class PhotoClient(Protocol):
    open_requests: set[str]

    async def send_photo(self, number: str, jpeg: bytes) -> None: ...
    async def photo_refused(self, number: str) -> None: ...


class Photographer:
    def __init__(
        self,
        client: PhotoClient,
        audit: AuditLog,
        ask: Callable[[], Awaitable[bool]] = ask_on_screen,
        capture: Callable[[], bytes] = mac.take_photo,
    ) -> None:
        self._client = client
        self._audit = audit
        self._ask = ask
        self._capture = capture
        self._used: deque[str] = deque(maxlen=500)

    async def handle(self, number: str, request: str) -> None:
        photo: bytes | None = None
        if request in self._client.open_requests and request not in self._used:
            self._used.append(request)
            # Nach der Antwort noch einmal prüfen: nach "Stopp" gibt es kein Foto mehr.
            if await self._ask() and request in self._client.open_requests:
                try:
                    photo = await asyncio.to_thread(self._capture)
                except mac.CameraError:
                    photo = None
        self._audit.record_tool_call(
            channel="pc", model="-", tool="mac_foto", risk=RiskClass.WRITE_REVERSIBLE.value,
            decision="ALLOW" if photo else "DENY", status="ok" if photo else "error",
        )  # fmt: skip
        if photo is None:
            await self._client.photo_refused(number)
        else:
            await self._client.send_photo(number, photo)
