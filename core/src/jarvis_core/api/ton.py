"""Sprachaufnahme eines eigenen Geräts am PC erkennen (ADR-047 Abschnitt 6, ADR-052).

Roh im Rumpf (16 kHz, 16 Bit, Mono), nur im Arbeitsspeicher: keine Datei, kein Log, und im Audit
nur, dass erkannt wurde."""

import asyncio
from collections.abc import Awaitable, Callable

from fastapi import HTTPException, Request

type Transcribe = Callable[[bytes], Awaitable[tuple[str, str | None]]]

MAX_BYTES = 120 * 16_000 * 2  # so lang darf eine Äußerung höchstens sein
MAX_WAITING = 2


async def read_limited(http: Request, limit: int) -> bytes:
    """Der Rumpf bis `limit`; mehr wird gar nicht erst gelesen (Content-Length zählt nicht)."""
    body = bytearray()
    async for part in http.stream():
        body += part
        if len(body) > limit:
            raise HTTPException(status_code=413, detail="Zu groß.")
    return bytes(body)


class Recognizer:
    def __init__(self, transcribe: Transcribe | None) -> None:
        self._transcribe = transcribe
        self._lock = asyncio.Lock()
        self._waiting = 0

    async def recognize(self, pcm: bytes) -> tuple[str, str | None]:
        if self._transcribe is None:
            raise HTTPException(status_code=503, detail="Hier ist keine Spracherkennung bereit.")
        if not pcm or len(pcm) % 2:
            raise HTTPException(status_code=400, detail="Keine Aufnahme (16 Bit, Mono).")
        if self._waiting >= MAX_WAITING:
            raise HTTPException(status_code=429, detail="Die Erkennung ist beschäftigt.")
        self._waiting += 1
        try:
            async with self._lock:
                return await self._transcribe(pcm)
        except HTTPException:
            raise
        except Exception:  # nie ausgeben: die Meldung könnte Inhalte tragen
            raise HTTPException(status_code=503, detail="Die Erkennung ist gescheitert.") from None
        finally:
            self._waiting -= 1
