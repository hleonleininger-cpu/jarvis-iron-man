"""Der Sprachclient spricht ausschließlich über die HTTP-Schnittstelle mit dem Core: /v1/chat als
SSE-Strom, /v1/confirm/{id} und /v1/stop. Nie direkt mit Ollama oder dem Netz."""

import asyncio
import contextlib
import json
import time
import uuid
from collections.abc import AsyncGenerator, AsyncIterator, Callable
from typing import Any

import httpx2

from jarvis_voice.protocols import (
    CoreConfirm,
    CoreDelta,
    CoreDone,
    CoreError,
    CoreEvent,
    CoreNotice,
    Transcript,
)

TIMEOUT_SECONDS = 300.0
# Die Dauerströme bekommen alle 15 s ein Lebenszeichen. Bleibt es so lange aus, ist das Netz weg
# oder der andere Rechner schläft; die Verbindung schließt dann niemand.
SILENT_SECONDS = 45.0
RECONNECT_SECONDS = 5.0  # /v1/events: nach einem Abbruch (Core neu gestartet) so bald neu
# Aktionsstrom: so lange verfällt eine Aktion (ADR-047). Alle 15 s kommt ein Lebenszeichen; eine
# größere Lücke heißt Ruhezustand, dann ist Gepuffertes zu alt.
STALE_SECONDS = 30.0
# So lange gilt beim Startlied, welcher Core beim Klatschen erreichbar war.
SONG_CHOICE_SECONDS = 15.0
# Spracherkennung am PC: danach erkennt dieser Rechner selbst ("Not-Aus" darf nicht warten).
RECOGNIZE_SECONDS = 8.0


def parse_sse(lines: list[str]) -> tuple[str, dict[str, object]] | None:
    """Ein SSE-Block (Zeilen "event: ..." und "data: ...") -> (Name, Daten); Lebenszeichen None."""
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


def to_event(name: str, data: dict[str, object]) -> CoreEvent | None:
    """Übersetzt ein SSE-Ereignis. Werkzeug- und Fortschrittsmeldungen werden nicht vorgelesen."""
    if name == "delta":
        return CoreDelta(str(data.get("text", "")))
    if name == "confirm":
        voice = data.get("voice_allowed")
        return CoreConfirm(
            str(data.get("id", "")), str(data.get("tool", "")), str(data.get("preview", "")),
            str(data.get("question", "")), str(data.get("risk", "")),
            voice if isinstance(voice, bool) else None,
        )  # fmt: skip
    if name == "notice":
        return CoreNotice(str(data.get("message", "")))
    if name == "done":
        return CoreDone(str(data.get("session_id", "")))
    if name == "error":
        return CoreError(str(data.get("message", "Fehler beim Core.")))
    return None


class Announcement(str):
    """Text einer Meldung; `own`: selbst gestellt (klingelt auch in der Ruhe)."""

    own: bool

    def __new__(cls, text: str, own: bool = False) -> "Announcement":
        made = super().__new__(cls, text)
        made.own = own
        return made


def _replayed(parsed: tuple[str, object], expected: list[tuple[str, object]]) -> bool:
    """True: beim Nachholen schon dagewesen. Erledigte Rückfragen fehlen in der Wiederholung."""
    while expected and expected[0] != parsed and expected[0][0] == "confirm":
        expected.pop(0)
    if expected and expected[0] == parsed:
        expected.pop(0)
        return True
    expected.clear()  # andere Antwort: nichts mehr übergehen
    return False


# Reißt eine Antwort ab, wird sie so lange mit derselben Nummer nachgeholt (ADR-047, 5).
REATTACH_SECONDS = 240.0
REATTACH_PAUSE_SECONDS = 3.0


class HttpCoreClient:
    def __init__(
        self,
        base_url: str,
        token: str | None = None,
        kind: str = "voice",
        transport: httpx2.AsyncBaseTransport | None = None,  # nur für Tests
        # Mit Geräte-Token: vor jeder Anfrage prüfen, ob der Weg über Tailscale führt (ADR-047).
        route: Callable[[str], bool] | None = None,
    ) -> None:
        # "voice", "telegram" oder "discord": danach richtet der Core Kanal und Rechte aus
        self._kind = kind
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._aborting: set[asyncio.Task[None]] = set()
        # Nummern der gerade laufenden eigenen Anfragen: nur zu ihnen gibt es ein Foto (ADR-054).
        self.open_requests: set[str] = set()
        self._kennung = uuid.uuid4().hex  # erkennt der Core an unserem Meldungsstrom wieder
        self._resting = False
        self.on_stop: Callable[[], None] | None = None  # Not-Aus am Core
        # Der Core auf diesem Rechner, wenn der eigentliche woanders läuft: Startlied ohne PC.
        self.here: HttpCoreClient | None = None
        self._song_from: HttpCoreClient | None = None  # wer das Startlied bekam
        # Beim Klatschen entschieden: (monotone Uhr, welcher Core spielt)
        self._song_choice: tuple[float, asyncio.Task[HttpCoreClient]] | None = None
        # trust_env=False: Gespräche gehen nie über einen System-Proxy.
        self._http = httpx2.AsyncClient(
            base_url=base_url, headers=headers, trust_env=False, transport=transport,
            timeout=httpx2.Timeout(TIMEOUT_SECONDS, connect=5.0),
        )  # fmt: skip
        if route is not None:

            async def guard(request: httpx2.Request) -> None:
                if not route(base_url):
                    raise httpx2.ConnectError("Tailscale ist nicht verbunden.", request=request)

            self._http.event_hooks = {"request": [guard]}

    async def ask(self, text: str, session_id: str | None) -> AsyncGenerator[CoreEvent]:
        # Jede Anfrage hat eine Nummer (ADR-049): sie läuft höchstens einmal.
        number = uuid.uuid4().hex
        body: dict[str, object] = {"message": text, self._kind: True, "request_id": number}
        finished = False
        seen: list[tuple[str, object]] = []  # schon Weitergegebenes, beim Nachholen übergangen
        give_up: float | None = None  # gesetzt, sobald eine laufende Antwort abgerissen ist
        self.open_requests.add(number)
        if session_id:
            body["session_id"] = session_id
        try:
            timeout = httpx2.Timeout(SILENT_SECONDS, connect=5.0)
            while True:
                expected = list(seen)
                try:
                    async with self._http.stream(
                        "POST", "/v1/chat", json=body, timeout=timeout
                    ) as response:
                        if response.status_code != 200:
                            yield CoreError(f"Der Core antwortete mit HTTP {response.status_code}.")
                            return
                        give_up = give_up or 0.0  # angenommen: ab jetzt darf nachgeholt werden
                        block: list[str] = []
                        async for line in response.aiter_lines():
                            if line:
                                block.append(line)
                                continue
                            parsed = parse_sse(block)
                            block = []
                            event = to_event(*parsed) if parsed else None
                            if event is None or parsed is None or _replayed(parsed, expected):
                                continue
                            seen.append(parsed)
                            finished = finished or isinstance(event, CoreDone | CoreError)
                            yield event
                    if finished or not expected:
                        return
                except httpx2.HTTPError:  # Verbindung weg: die Aufgabe darf am Core weiterlaufen
                    if finished:
                        return
                    # Ohne angenommene Anfrage nichts wiederholen: sie liefe sonst verspätet.
                    if give_up is None or (give_up and time.time() > give_up):
                        yield CoreError("Der Core ist nicht erreichbar.")
                        return
                    give_up = give_up or time.time() + REATTACH_SECONDS
                await asyncio.sleep(REATTACH_PAUSE_SECONDS)
        except (GeneratorExit, asyncio.CancelledError):  # "Stopp": ausdrücklich abbrechen
            if not finished:
                task = asyncio.ensure_future(self._abort(number))
                self._aborting.add(task)
                task.add_done_callback(self._aborting.discard)
            raise
        finally:
            self.open_requests.discard(number)

    async def _abort(self, number: str) -> None:
        with contextlib.suppress(httpx2.HTTPError):
            await self._http.post(f"/v1/chat/{number}/abbrechen", timeout=5.0)

    async def actions(self) -> AsyncIterator[tuple[str, dict[str, Any]]]:
        """Aktionen und Anforderungen des PCs an dieses Gerät (ADR-053), eigener Strom. Läuft,
        bis es abgebrochen wird, und verbindet sich selbst neu."""
        while True:
            with contextlib.suppress(httpx2.HTTPError):
                timeout = httpx2.Timeout(SILENT_SECONDS, connect=5.0)
                async with self._http.stream(
                    "GET", "/v1/events", params={"nur": "aktionen"}, timeout=timeout
                ) as response:
                    if response.status_code == 200:
                        block: list[str] = []
                        last = time.time()  # Wanduhr: die monotone steht im Ruhezustand
                        async for line in response.aiter_lines():
                            now = time.time()
                            if now - last > STALE_SECONDS:
                                break  # verwerfen und neu verbinden
                            last = now
                            if line:
                                block.append(line)
                                continue
                            parsed = parse_sse(block)
                            block = []
                            if parsed and parsed[0] in ("aktion", "foto"):
                                yield parsed[0], dict(parsed[1])
            await asyncio.sleep(RECONNECT_SECONDS)

    async def action_result(self, number: str, outcome: str) -> None:
        with contextlib.suppress(httpx2.HTTPError):
            await self._http.post(f"/v1/aktion/{number}", json={"status": outcome}, timeout=5.0)

    async def send_photo(self, number: str, jpeg: bytes) -> None:
        with contextlib.suppress(httpx2.HTTPError):
            await self._http.post(
                f"/v1/bild/{number}",
                content=jpeg,
                headers={"content-type": "image/jpeg"},
                timeout=30.0,
            )

    async def photo_refused(self, number: str) -> None:
        with contextlib.suppress(httpx2.HTTPError):
            await self._http.delete(f"/v1/bild/{number}", timeout=5.0)

    async def reminders(self) -> AsyncIterator[str]:
        """Texte fälliger Erinnerungen, Timer und Wecker aus /v1/events (M4.13). Läuft, bis es
        abgebrochen wird, und verbindet sich nach Fehlern selbst neu. Alles andere im Strom
        (Status, Rückfragen) wird hier übergangen."""
        while True:
            with contextlib.suppress(httpx2.HTTPError):
                timeout = httpx2.Timeout(SILENT_SECONDS, connect=5.0)
                async with self._http.stream(
                    "GET",
                    "/v1/events",
                    params={"stimme": "true", "kennung": self._kennung},
                    timeout=timeout,
                ) as response:  # "stimme": hier wird vorgelesen (ADR-059)
                    if response.status_code == 200:
                        block: list[str] = []
                        async for line in response.aiter_lines():
                            if line:
                                block.append(line)
                                continue
                            parsed = parse_sse(block)
                            block = []
                            if parsed and parsed[0] == "ready" and self._resting:
                                await self.status("ruhe", on=True)  # Core neu gestartet
                            if parsed and parsed[0] == "stop" and self.on_stop is not None:
                                self.on_stop()
                            if parsed and parsed[0] == "reminder":
                                text = str(parsed[1].get("text", "")).strip()
                                if text:
                                    yield Announcement(text, parsed[1].get("eigen") is True)
            await asyncio.sleep(RECONNECT_SECONDS)

    async def recognize(self, pcm: bytes) -> Transcript | None:
        """Die Aufnahme am PC erkennen lassen (ADR-052). None: hier selbst erkennen."""
        try:
            response = await self._http.post(
                "/v1/erkennen",
                content=pcm,
                headers={"content-type": "application/octet-stream"},
                timeout=httpx2.Timeout(RECOGNIZE_SECONDS, connect=3.0),
            )
            if response.status_code != 200:
                return None
            data = response.json()
            language = data.get("sprache")
            return Transcript(str(data["text"]), language if language in ("de", "en") else None)
        except (httpx2.HTTPError, ValueError, KeyError, AttributeError):
            return None

    async def confirm(
        self, request_id: str, approve: bool, by_voice: bool, phrase: str | None = None
    ) -> bool:
        body: dict[str, object] = {"approve": approve}
        if by_voice:
            body["via"] = "voice"
        if phrase:
            body["phrase"] = phrase
        try:
            response = await self._http.post(f"/v1/confirm/{request_id}", json=body)
        except httpx2.HTTPError:
            return False
        return response.status_code == 200

    async def status(self, event: str, **fields: str | bool | int) -> None:
        """Meldet dem Core Zustand, Mikrofon oder Lebenszeichen fürs HUD (M3, ohne Inhalte).
        Kurze Frist: ein hängender Core darf das Zuhören nicht aufhalten."""
        if event == "ruhe":
            self._resting = fields.get("on") is True
            fields["kennung"] = self._kennung
        with contextlib.suppress(httpx2.HTTPError):
            await self._http.post("/v1/voice/event", json={"event": event, **fields}, timeout=2.0)

    async def voice_event(self, event: str) -> None:
        """Meldet dem Core ein Ereignis ohne Inhalt (dictation_start/dictation_end, quote_end)."""
        with contextlib.suppress(httpx2.HTTPError):
            await self._http.post("/v1/voice/event", json={"event": event})

    async def start_song(self) -> dict[str, str]:
        """Das feste Startlied (ADR-026). Ohne Antwort oder Recht: "aus". Ist der andere Rechner
        aus (nicht: lehnt er ab), spielt der Core hier, mit seinen eigenen Schaltern. Immer nur
        einer von beiden: die Wahl fällt einmal, möglichst schon beim Klatschen."""
        choice, self._song_choice = self._song_choice, None
        if choice is not None and time.monotonic() - choice[0] <= SONG_CHOICE_SECONDS:
            core = await asyncio.shield(choice[1])
        else:
            core = await self._choose_song_core()
        self._song_from = core
        try:
            response = await core._http.post("/v1/startmusik", timeout=60.0)
            data = response.json() if response.status_code == 200 else None
        except (httpx2.HTTPError, ValueError):
            data = None
        return data if isinstance(data, dict) else {"status": "aus"}  # pyright: ignore[reportUnknownVariableType]

    async def _choose_song_core(self) -> "HttpCoreClient":
        return self.here if self.here is not None and not await self.reachable() else self

    async def prepare_song(self) -> None:
        """Doppelklatschen: wählen, welcher Core spielt, und ihn Titel und Gerät lesen lassen.
        Spielt nichts. Ein älterer Core kennt die Route nicht, dann bleibt es wie bisher."""
        task = asyncio.ensure_future(self._choose_song_core())
        self._song_choice = (time.monotonic(), task)
        core = await asyncio.shield(task)
        with contextlib.suppress(httpx2.HTTPError):
            await core._http.post("/v1/startmusik/vorbereiten", timeout=20.0)

    async def pause_song(self) -> None:
        """Das eigene Startlied ausblenden und anhalten (ADR-062), an dem Core,
        der es bekam. Ob es wirklich unseres ist, entscheidet der Core."""
        core = self._song_from
        if core is None:
            return
        with contextlib.suppress(httpx2.HTTPError):
            await core._http.post("/v1/startmusik/pause", timeout=20.0)

    async def reachable(self) -> bool:
        try:
            await self._http.get("/health", timeout=2.0)
        except httpx2.HTTPError:
            return False
        return True

    async def hide_hud(self) -> None:
        """Die Anzeigen am Core ausblenden (Ruhe nach "Gute Nacht"), auch die hier."""
        if self.here is not None:
            await asyncio.gather(self._hide(), self.here.hide_hud())
        else:
            await self._hide()

    async def _hide(self) -> None:
        with contextlib.suppress(httpx2.HTTPError):
            await self._http.post("/v1/hud/close", timeout=5.0)

    async def stop(self) -> None:
        """Not-Aus: an beide, keiner wartet auf den anderen."""
        if self.here is not None:
            await asyncio.gather(self._stop(), self.here.stop())
        else:
            await self._stop()

    async def _stop(self) -> None:
        with contextlib.suppress(httpx2.HTTPError):  # Core hängt oder ist weg: `jarvis stop` hilft
            await self._http.post("/v1/stop", timeout=5.0)

    async def aclose(self) -> None:
        if self._aborting:
            await asyncio.wait(self._aborting, timeout=5.0)
        await self._http.aclose()
        if self.here is not None:
            await self.here.aclose()
