"""Discord als zweiter Boten-Kanal (M17.15, ADR-039).

Übersetzt Direktnachrichten von Discord in die Form, die der Telegram-Client schon versteht. So
gelten dieselben Grenzen: nur Master, nichts Weitergeleitetes, nichts Altes, nie eine Bestätigung.
Gefragt wird alle paar Sekunden selbst (kein offener Port, keine Dauerverbindung). Nachrichten und
Token werden nirgends ausgegeben oder protokolliert."""

import asyncio
import contextlib
import math
from typing import Any, cast

import httpx2

API = "https://discord.com/api/v10/"
FILES = "cdn.discordapp.com"
PAUSE_SECONDS = 3.0  # Abstand der Nachfragen, weit unter der Grenze von Discord
MAX_MESSAGE = 2000  # so viele Zeichen nimmt Discord je Nachricht
PRIVATE_ROOM, FORWARD, IS_VOICE = 1, 1, 1 << 13
EPOCH_MS = 1_420_070_400_000  # Discord zählt die Zeit in seinen Nummern ab 2015


class DiscordError(Exception):
    """Der private Chat lässt sich nicht öffnen (deutsche Meldung, nie mit Token)."""


def _voice(message: dict[str, Any]) -> dict[str, Any] | None:
    files = cast("list[dict[str, Any]]", message.get("attachments") or [])
    if not int(message.get("flags") or 0) & IS_VOICE or not files:
        return None
    return {
        "file_id": str(files[0].get("url") or ""),
        "duration": math.ceil(float(files[0].get("duration_secs") or 0)),
        "file_size": int(files[0].get("size") or 0),
    }


class Discord:
    def __init__(
        self,
        token: str,
        user_id: int,
        transport: httpx2.AsyncBaseTransport | None = None,
        pause: float = PAUSE_SECONDS,
    ) -> None:
        self._user_id, self._pause = user_id, pause
        self._room, self._after = "", 0
        self._http = httpx2.AsyncClient(
            base_url=API, trust_env=False, transport=transport, timeout=30.0,
            headers={"Authorization": f"Bot {token}", "User-Agent": "DiscordBot (local, 1)"},
        )  # fmt: skip
        # Eigener Zugang ohne Token: Dateien liegen auf einem anderen Rechner.
        self._files = httpx2.AsyncClient(trust_env=False, transport=transport, timeout=30.0)

    async def open(self) -> None:
        """Öffnet den privaten Chat mit Master. Was dort schon steht, gilt als erledigt."""
        try:
            response = await self._http.post(
                "users/@me/channels", json={"recipient_id": str(self._user_id)}
            )
            response.raise_for_status()
            room = cast("dict[str, Any]", response.json())
        except (httpx2.HTTPError, ValueError):
            raise DiscordError("Discord ist nicht erreichbar oder lehnt das Token ab.") from None
        if room.get("type") != PRIVATE_ROOM:
            raise DiscordError("Das ist kein privater Chat.")
        self._room = str(room["id"])
        self._after = int(room.get("last_message_id") or 0)

    async def updates(self, offset: int) -> list[dict[str, Any]]:
        """Neue Nachrichten, älteste zuerst, in der Form von Telegram."""
        await asyncio.sleep(self._pause)
        after = max(self._after, offset - 1)
        response = await self._http.get(
            f"channels/{self._room}/messages", params={"after": after, "limit": 50}
        )
        response.raise_for_status()
        found: Any = response.json()
        if not isinstance(found, list):
            raise ValueError("unerwartete Antwort")
        updates: list[dict[str, Any]] = []
        for message in cast("list[Any]", found):
            # Eine unlesbare Nachricht darf den Bot nicht beenden: sie fällt weg.
            with contextlib.suppress(KeyError, TypeError, ValueError, AttributeError):
                updates.append(self._translate(message))
        return sorted(updates, key=lambda update: int(update["update_id"]))

    def _translate(self, message: dict[str, Any]) -> dict[str, Any]:
        number = int(message["id"])
        reference = cast("dict[str, Any]", message.get("message_reference") or {})
        body: dict[str, Any] = {
            "chat": {"id": self._user_id, "type": "private"},
            "from": {"id": int(message["author"]["id"])},
            "date": ((number >> 22) + EPOCH_MS) / 1000,
            "text": str(message.get("content") or ""),
        }
        if reference.get("type") == FORWARD or message.get("message_snapshots"):
            body["forward_origin"] = {}
        if (voice := _voice(message)) is not None:
            body["voice"] = voice
        return {"update_id": number, "message": body}

    async def send(self, chat_id: int, text: str) -> None:
        del chat_id  # es gibt nur den einen Chat mit Master
        for start in range(0, len(text), MAX_MESSAGE):
            body: dict[str, Any] = {
                "content": text[start : start + MAX_MESSAGE],
                "allowed_mentions": {"parse": []},
            }
            response = await self._http.post(f"channels/{self._room}/messages", json=body)
            response.raise_for_status()

    async def download(self, file_id: str, limit: int) -> bytes:
        address = httpx2.URL(file_id)
        if address.scheme != "https" or address.host != FILES:
            raise ValueError("unbekannter Ablageort")
        data = bytearray()
        async with self._files.stream("GET", address) as stream:
            stream.raise_for_status()
            async for chunk in stream.aiter_bytes():
                data += chunk
                if len(data) > limit:
                    raise ValueError("Datei zu groß")
        return bytes(data)

    async def aclose(self) -> None:
        await self._http.aclose()
        await self._files.aclose()
