"""FastAPI-Server: Web-Client (/), GET /health, POST /v1/chat (Server-Sent Events), Sitzungen,
Bestätigungen. /v1/* verlangt ein Token, sobald der Server nicht nur lokal lauscht (ADR-011)."""

import asyncio
import hmac
import ipaddress
import json
import sys
import time
from collections.abc import AsyncGenerator, AsyncIterator
from contextlib import aclosing, asynccontextmanager, suppress
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi import Path as PathParam
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field, field_validator, model_validator
from pydantic_ai.models import Model
from starlette.middleware.trustedhost import TrustedHostMiddleware

from jarvis_core import __version__
from jarvis_core.agent import (
    SESSION_ID_PATTERN,
    Answered,
    ChatError,
    ChatService,
    ConfirmRequested,
    Notice,
    Progress,
    Reminder,
    ReminderWatcher,
    TextDelta,
    ToolUsed,
    build_service,
    is_valid_session_id,
)
from jarvis_core.agent.backup_job import BackupJob
from jarvis_core.agent.bild import Describe, local_describer
from jarvis_core.agent.confirmation import OPEN, ConfirmDone, ConfirmRequest
from jarvis_core.agent.fernaktionen import Action, ActionHub, PhotoRequest
from jarvis_core.agent.geraete import Device, DeviceRegistry
from jarvis_core.agent.heartbeat import Finding, Heartbeat, HeartbeatState
from jarvis_core.agent.heimnetz import HomeNetwork
from jarvis_core.agent.muster import WINDOW_DAYS, find_patterns, suggestion
from jarvis_core.agent.nachtschicht import NightShift
from jarvis_core.agent.push import Pusher
from jarvis_core.agent.recording import RecordingError
from jarvis_core.agent.routinen import Routine, RoutineScheduler, RoutineState
from jarvis_core.agent.rueckfragen import (
    ABORTED,
    REQUEST_ID_PATTERN,
    STALE,
    Ledger,
    LedgerError,
)
from jarvis_core.agent.spiegel import PeerMirror
from jarvis_core.agent.tiles import TZ, TileService, widget_lines
from jarvis_core.agent.waechter import PcWatchdog, take_sample
from jarvis_core.api import hud, laeufe, spotify_show, ton
from jarvis_core.api.zugang import Lockout
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings, config_path
from jarvis_core.hardware import detect_hardware, power, recommend
from jarvis_core.hardware import geste as gesture
from jarvis_core.selfcare import abgleich, backup, umzug
from jarvis_core.status import StatusEvent


def _check_voice_approval(request: ConfirmRequest, answer: "ConfirmAnswer") -> None:
    """Ein Ja per Stimme prüft der Core selbst, nicht nur der Sprachclient (ADR-025)."""
    if not request.voice_allowed:
        raise HTTPException(
            status_code=403,
            detail="Das lässt sich nicht per Stimme bestätigen, bitte am Bildschirm.",
        )
    if request.risk == "IRREVERSIBLE" and answer.phrase != "ausfuehren":
        raise HTTPException(status_code=403, detail='Dafür bitte "Ja, ausführen" sagen.')
    if time.monotonic() - request.created > VOICE_CONFIRM_SECONDS:
        raise HTTPException(
            status_code=403, detail="Die Antwort kam zu spät, bitte am Bildschirm bestätigen."
        )


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=20_000)
    # Anfrage per Sprache (Kanal "voice", Antwort wird vorgelesen).
    voice: bool = False
    # Vom Telegram-Client (M17.9): Kanal "telegram" mit engen Rechten und eigenem Gespräch.
    telegram: bool = False
    discord: bool = False  # wie Telegram (M17.15)
    # Ohne Angabe gilt das gemeinsame Gespräch "haupt" (M8.7); die ID steht im `done`-Ereignis.
    session_id: str | None = Field(default=None, pattern=SESSION_ID_PATTERN)
    # Anfrage-Nummer (ADR-049): dieselbe Nummer läuft nur einmal. Ohne sie wie bisher.
    request_id: str | None = Field(default=None, pattern=REQUEST_ID_PATTERN)

    @field_validator("message")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Die Nachricht ist leer.")
        return value


class AskRequest(BaseModel):
    """Einfache Frage für Kurzbefehle (M8.3, M8.5): ein Text hinein, ein Text heraus."""

    text: str = Field(min_length=1, max_length=2_000)
    session_id: str | None = Field(default=None, pattern=SESSION_ID_PATTERN)
    request_id: str | None = Field(default=None, pattern=REQUEST_ID_PATTERN)

    @field_validator("text")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Der Text ist leer.")
        return value


ASK_NEEDS_CONFIRM = (
    "Dafür brauche ich eine Bestätigung, die hier nicht geht. Bitte am PC oder in der "
    "Web-Oberfläche fragen."
)


REPEATED_REPLY = "Diese Nachricht habe ich schon angenommen, sie läuft nicht noch einmal."
CUT_OFF_REPLY = (
    "Diese Nachricht wurde nicht zu Ende ausgeführt. Ich wiederhole nichts von selbst; bitte "
    "prüfen, was schon geschehen ist, und neu fragen."
)
STALE_CONFIRM = (
    "Die Rückfrage ist veraltet, es wurde nichts ausgeführt. Bitte die Aufgabe neu stellen."
)
# So lange erfährt ein neu verbundener Zuhörer von verfallenen Rückfragen.
STALE_NOTICE_SECONDS = 3600.0


class ConfirmAnswer(BaseModel):
    approve: bool
    # Woher die Antwort kommt. Per Stimme nur, wenn die Rückfrage `voice_allowed` trägt
    # (ADR-023, ADR-025); ein Nein ist über jeden Weg erlaubt.
    via: Literal["voice"] | None = None
    # Gesprochene Phrase: "bestaetigt" ("Ja, bestätigt") oder "ausfuehren" ("Ja, ausführen").
    # IRREVERSIBLE per Stimme braucht "ausfuehren" (ADR-025).
    phrase: Literal["bestaetigt", "ausfuehren"] | None = None


MAX_PHOTO_BYTES = 8 * 1024 * 1024
JPEG_START = b"\xff\xd8\xff"


class ActionResult(BaseModel):
    status: Literal["ok", "abgelehnt", "fehler"]


class ScreenSwitch(BaseModel):
    on: bool


class RecordingSwitch(BaseModel):
    on: bool


# Was Zuhörer eines abgebrochenen Laufs zuletzt bekommen.
RUN_CUT_OFF = 'event: error\ndata: {"message": "Abgebrochen, nichts wird wiederholt."}\n\n'


def _bearer_matches(authorization: str | None, expected: bytes | None) -> bool:
    scheme, _, value = (authorization or "").strip().partition(" ")
    given = value.strip().encode() if scheme.lower() == "bearer" else b""
    return bool(given) and expected is not None and hmac.compare_digest(given, expected)


def _bearer(authorization: str | None) -> str:
    scheme, _, value = (authorization or "").strip().partition(" ")
    return value.strip() if scheme.lower() == "bearer" else ""


def _device_of(http: Request) -> Device | None:
    """Das Gerät, das sich mit seinem Token ausgewiesen hat; nie aus einem Feld der Anfrage."""
    return getattr(http.state, "device", None)


def _is_loopback(host: str) -> bool:
    if host in ("testclient", "localhost"):  # Starlette-Testclient bzw. Name statt Adresse
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


# Ein Ja per Stimme zählt nur so lange nach dem Anlegen der Rückfrage (Vorlesen plus Hörfenster).
VOICE_CONFIRM_SECONDS = 45.0


VoiceState = Literal[
    "SCHLAF", "WARTET", "HÖRT ZU", "DENKT", "SPRICHT", "DIKTAT", "WARTET AUF JA/NEIN"
]
# Welche Angabe zu welcher Art gehört; mehr nimmt der Core nicht an.
_VOICE_FIELDS: dict[str, frozenset[str]] = {
    "quote_end": frozenset(),
    "ruhe": frozenset({"on", "kennung"}),
    "dictation_start": frozenset(),
    "dictation_end": frozenset(),
    "state": frozenset({"state"}),
    "mic": frozenset({"on"}),
    "level": frozenset({"level", "source"}),
    "heartbeat": frozenset(),
    "agent": frozenset({"name"}),
    "camera": frozenset({"on"}),  # Kamera an für den Handstopp
}


class VoiceEvent(BaseModel):
    """Ereignis des Sprachclients: nie Inhalte. Diktat, Zustand und Mikrofon gehen ins Audit
    (nur die Art); Pegel und Lebenszeichen nur ans HUD, sonst flutete das Audit."""

    event: Literal[
        "dictation_start", "dictation_end", "state", "mic", "level", "heartbeat", "agent",
        "camera", "quote_end", "ruhe",
    ]  # fmt: skip
    state: VoiceState | None = None
    on: bool | None = None
    level: int | None = Field(default=None, ge=0, le=7)
    source: Literal["mic", "speaker"] | None = None
    name: Literal["Jarvis", "Astra", "Neon", "Qwen", "Athena", ""] | None = (
        None  # leer = niemand mehr
    )
    kennung: str | None = Field(default=None, pattern="^[0-9a-f]{32}$")  # Ereignisstrom

    @model_validator(mode="after")
    def _fields_match_event(self) -> "VoiceEvent":
        names = ("state", "on", "level", "source", "name", "kennung")
        given = frozenset(name for name in names if getattr(self, name) is not None)
        if given != _VOICE_FIELDS[self.event]:
            raise ValueError(f"Für '{self.event}' passen diese Angaben nicht: {sorted(given)}")
        return self


# Lebenszeichen während Funkstille (z. B. Rückfrage offen): Clients und Proxys trennen sonst
# leerlaufende Verbindungen (iOS nach 60 s), und die Antwort ginge verloren.
KEEPALIVE_SECONDS = 15.0
KEEPALIVE = ": ping\n\n"

LOCAL_HOSTS = ("127.0.0.1", "localhost", "::1")


# Gemeinsames Gespräch (M8.7): Clients ohne eigene Sitzungs-ID (HUD, Web, iPhone, Sprache) landen
# in derselben Sitzung und behalten sie. "/neu" beginnt für alle zugleich ein neues Gespräch.
SHARED_SESSION = "haupt"
NEW_SESSION_WORDS = ("/neu", "/new")
NEW_SESSION_REPLY = "Neues Gespräch."

WEB_DIR = Path(__file__).parent / "web"
# Pfad -> (Datei, Medientyp). Der Client lädt nichts von außen (kein CDN, keine Schriften).
WEB_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    # Als App auf den Home-Bildschirm (M8.1): Manifest und Symbole, ohne Dienst-Skript und ohne
    # Zwischenspeicher für Antworten; die Oberfläche braucht ohnehin den Core.
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/apple-touch-icon.png": ("apple-touch-icon.png", "image/png"),
}
WEB_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; "
        "img-src 'self'; manifest-src 'self'; base-uri 'none'; form-action 'self'; "
        "frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-cache",
}


def token_required(settings: Settings) -> bool:
    """Ein Token ist Pflicht, sobald der Server nicht nur lokal lauscht (Tailnet) oder es so
    konfiguriert ist."""
    if settings.require_api_token is not None:
        return settings.require_api_token
    return not is_loopback(settings.host)


def allowed_hosts(host: str, phone_host: str | None = None) -> list[str]:
    """Host-Header, unter denen der Core antwortet. An einer Tailnet-Adresse gebunden, kommt das
    iPhone meist über den MagicDNS-Namen (pc.tailXXXX.ts.net); diese Namen vergibt nur Tailscale."""
    names = {*LOCAL_HOSTS, host.strip("[]")}
    if phone_host:
        names |= {phone_host, "*.ts.net"}
    if not is_loopback(host):
        names.add("*.ts.net")
    return sorted(names)


def is_loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host.strip("[]")).is_loopback
    except ValueError:
        return host == "localhost"


# Ereignisse sofort und unverändert ausliefern: kein Zwischenspeichern, kein Proxy-Puffer.
SSE_HEADERS = {"Cache-Control": "no-store", "X-Accel-Buffering": "no"}


async def with_keepalive[T](source: AsyncGenerator[T], interval: float) -> AsyncGenerator[T | None]:
    """Reicht Ereignisse durch; nach `interval` Sekunden ohne Ereignis kommt None (Lebenszeichen).

    Das Warten auf das nächste Ereignis wird dabei nie abgebrochen, nur nicht länger blockiert.
    """
    pending: asyncio.Task[T] | None = None
    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(anext(source))
            done, _ = await asyncio.wait({pending}, timeout=interval)
            if not done:
                yield None
                continue
            finished, pending = pending, None
            try:
                item = finished.result()
            except StopAsyncIteration:
                return
            yield item
    finally:
        if pending is not None and not pending.done():
            pending.cancel()
            with suppress(asyncio.CancelledError, StopAsyncIteration, Exception):
                await pending
        await source.aclose()


async def merge_queues(*queues: asyncio.Queue[Any]) -> AsyncGenerator[Any]:
    """Liefert Einträge aus allen Warteschlangen, in der Reihenfolge ihres Eintreffens."""
    waiting = {asyncio.ensure_future(queue.get()): queue for queue in queues}
    try:
        while True:
            done, _ = await asyncio.wait(waiting, return_when=asyncio.FIRST_COMPLETED)
            for future in [f for f in waiting if f in done]:  # feste Reihenfolge der Quellen
                queue = waiting.pop(future)
                yield future.result()
                waiting[asyncio.ensure_future(queue.get())] = queue
    finally:
        for future in waiting:
            future.cancel()


def _sse(event: str, data: dict[str, object]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


def create_app(
    settings: Settings,
    model: Model | None = None,
    model_name: str | None = None,
    keepalive_seconds: float = KEEPALIVE_SECONDS,
    api_token: str | None = None,
    reminder_poll_seconds: float | None = None,
    transcribe: ton.Transcribe | None = None,
    describe: Describe | None = None,
) -> FastAPI:
    """`api_token`: erwartetes Token für /v1/*; None = ohne Token (nur lokal zulässig)."""
    if (
        token_required(settings) or (settings.phone_host and settings.phone_token)
    ) and not api_token:
        raise ValueError("Für diesen Server ist ein Zugangstoken nötig (ADR-011).")
    audit = AuditLog(settings.audit_db_path)
    service: ChatService = build_service(settings, audit, model=model, model_name=model_name)
    ledger = Ledger(settings.data_dir / "rueckfragen.json")
    service.broker.journal = ledger
    watcher = ReminderWatcher(
        settings.mcp_servers, audit, log_dir=settings.data_dir / "logs",
        quiet=service.reminders_quiet,  # Modus (M6.8): Aufgaben-Erinnerungen warten, kommen später
        **({"poll_seconds": reminder_poll_seconds} if reminder_poll_seconds else {}),
    )  # fmt: skip

    tiles = TileService(service)

    async def routine_text(routine: Routine) -> str | None:
        return await service.routine_text(routine.art)

    scheduler_routines = [
        Routine(r.name, r.art, r.zeit, tuple(r.tage), r.wecken, r.wecken_minuten_vorher)
        for r in settings.routinen
    ]
    scheduler = RoutineScheduler(
        scheduler_routines,
        RoutineState(settings.data_dir / "routinen.json"),
        routine_text,
        lambda _routine, text: watcher.announce(text),
        lambda: watcher.attentive,
        quiet=service.reminders_quiet,
        arm=service.arm_wake if any(r.wecken for r in settings.routinen) else None,
    )

    def pattern_findings(now: datetime) -> list[Finding]:
        """Routinen-Vorschläge aus dem Verhalten (M7.10), nur aus Zeitpunkt und Werkzeugname."""
        calls = audit.user_tool_calls(now - timedelta(days=WINDOW_DAYS))
        return [
            Finding(key, suggestion(text, hour, days))
            for key, text, hour, days in find_patterns(calls, now, scheduler_routines)
        ]

    night = NightShift(
        settings.nachtschicht,
        service.night,
        service.night_job,
        watcher.announce,
        lambda: watcher.attentive,
    )
    pusher = Pusher(settings.push, name=settings.name)
    if settings.name != "JARVIS":
        service.status.publish("assistant", name=settings.name)
    beat = Heartbeat(
        settings.heartbeat,
        HeartbeatState(settings.data_dir / "heartbeat.json"),
        lambda: service.heartbeat_data(
            settings.heartbeat.wetter, goals=settings.heartbeat.disziplin_stunden > 0
        ),
        watcher.announce,
        lambda: watcher.attentive,
        quiet=service.reminders_quiet,
        last_activity=lambda: service.last_activity,
        patterns=pattern_findings,
        push=pusher.send if pusher.enabled else None,
        speak=watcher.speak,
        voice=lambda: watcher.voice_listening,
        address=service.address,
        show=service.show_discipline,
    )

    backups = BackupJob(
        settings.backup,
        settings.backup.ordner or settings.data_dir / "backups",
        backup.default_roots(settings.data_dir, config_path().resolve().parent),
        lambda status: audit.record_tool_call(
            channel="system", model="-", tool="backup", risk="WRITE_LOCAL",
            decision="ALLOW", status=status,
        ),
        watcher.announce,
    )  # fmt: skip

    guard = PcWatchdog(
        settings.waechter,
        HeartbeatState(settings.data_dir / "pcwaechter.json"),
        lambda: take_sample(settings.waechter.prozess_ram_gb),
        lambda: audit.verify_chain().ok,
        watcher.announce,
        lambda: watcher.attentive,
        quiet=service.reminders_quiet,
        network=(
            HomeNetwork(settings.data_dir / "heimnetz.json").check
            if settings.waechter.heimnetz
            else None
        ),
    )

    mirror = PeerMirror(settings.spiegel, service.status)
    runs = laeufe.Runs(RUN_CUT_OFF, KEEPALIVE)
    recognizer = ton.Recognizer(transcribe)
    devices = DeviceRegistry(settings.data_dir)
    actions = ActionHub(devices)
    if settings.geraete.aktiv:  # ohne Geräte-Token gibt es kein Ziel
        service.fernaktionen = actions
        service.describe_photo = describe or local_describer(settings)

    async def publish_profile() -> None:
        """Hardware-Profil fürs HUD (M3.10), einmal im Hintergrund: die Erkennung startet
        Unterprozesse und gehört nicht in jeden Verbindungsaufbau."""
        with suppress(Exception):
            found = await asyncio.to_thread(lambda: recommend(detect_hardware()).profile)
            service.status.publish("profile", name=str(found))

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncGenerator[None]:
        task = asyncio.create_task(watcher.run()) if watcher.enabled else None
        profile = asyncio.create_task(publish_profile())
        routines = asyncio.create_task(scheduler.run()) if scheduler.enabled else None
        beating = asyncio.create_task(beat.run()) if beat.enabled else None
        nights = asyncio.create_task(night.run()) if night.enabled else None
        guarding = asyncio.create_task(guard.run()) if guard.enabled else None
        saving = asyncio.create_task(backups.run()) if backups.enabled else None
        mirroring = asyncio.create_task(mirror.run()) if mirror.enabled else None
        try:
            yield
        finally:
            await runs.close()  # Aufgaben ohne Zuhörer enden mit dem Server
            await service.close_song()
            await tiles.close()  # ein Kachel-Abruf hält sonst Werkzeug-Server offen
            for running in (task, profile, routines, beating, nights, saving, guarding, mirroring):
                if running is not None:
                    running.cancel()
                    with suppress(asyncio.CancelledError):
                        await running

    # Keine selbst beschreibende API ohne Anmeldung: /docs und /openapi.json zeigen sonst jedem im
    # Netz alle Pfade, bevor er ein Token hat.
    app = FastAPI(
        title="JARVIS Core",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    app.state.service = service  # für Tests und Werkzeuge, die den laufenden Service brauchen
    app.state.watcher = watcher
    app.state.heartbeat = beat
    app.state.laeufe = runs
    app.state.fernaktionen = actions
    app.state.settings = settings
    # Nur Anfragen an die eigene Adresse annehmen: sonst könnte eine fremde Webseite per
    # DNS-Rebinding im Browser des Nutzers mit dem Core sprechen (ADR-003).
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=allowed_hosts(settings.host, settings.phone_host)
    )
    expected = api_token.encode() if api_token else None

    everyone_needs_token = token_required(settings)
    lockout = Lockout()

    def device_or_refuse(request: Request, authorization: str | None) -> Device:
        """Nur ein Geräte-Token zählt (ADR-047); bei jeder Prüfung frisch gelesen."""
        device = devices.check(_bearer(authorization))
        if device is None:
            peer = request.client.host if request.client else ""
            locked, note = lockout.failed(peer)
            if note:
                service.record_event("api", "geraet_abgelehnt", "READ", "DENY", "401")
            if locked:
                raise HTTPException(status_code=429, detail="Zu viele Fehlversuche.")
            raise unauthorized()
        request.state.device = device
        request.state.device_token = _bearer(authorization)
        devices.seen(device)
        return device

    def still_valid(http: Request) -> bool:
        """Für offene Ströme: False, sobald das Gerät widerrufen oder erneuert wurde."""
        token: str | None = getattr(http.state, "device_token", None)
        return token is None or devices.check(token) is not None

    def device_name(http: Request) -> str | None:
        device = _device_of(http)
        return device.name if device is not None else None

    def note_device(http: Request) -> None:
        if (device := _device_of(http)) is not None:  # Name im Audit, ohne Inhalte
            service.record_event("api", f"geraet_{device.name}", "READ", "ALLOW", "ok")

    async def authorized(
        request: Request, authorization: str | None = Header(default=None)
    ) -> None:
        local = _is_loopback(request.client.host if request.client else "")
        if settings.geraete.aktiv and not local:  # von außen nur noch Geräte-Token
            device_or_refuse(request, authorization)
            return
        if expected is None:
            return
        # Nur fürs Handy geöffnet (phone_host): Programme auf diesem Rechner brauchen kein Token.
        open_for_phone = local or not settings.phone_token
        if open_for_phone and settings.phone_host and not everyone_needs_token:
            return
        require_token(authorization)

    def unauthorized() -> HTTPException:
        return HTTPException(
            status_code=401,
            detail="Zugangstoken fehlt oder ist falsch.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    def require_token(authorization: str | None) -> None:
        if not _bearer_matches(authorization, expected):
            raise unauthorized()

    async def same_site(
        origin: str | None = Header(default=None),
        host: str | None = Header(default=None),
        sec_fetch_site: str | None = Header(default=None),
    ) -> None:
        """Fremde Webseiten dürfen im Browser des Nutzers nichts auslösen (CSRF), auch nicht den
        Not-Aus, der ohne Token und ohne Inhalt auskommt. Programme ohne Browser senden diese
        Header nicht."""
        foreign = sec_fetch_site not in (None, "same-origin", "none")
        if origin is not None and origin.partition("://")[2] != (host or ""):
            foreign = True
        if foreign:
            raise HTTPException(status_code=403, detail="Anfrage von einer fremden Seite.")

    guarded = [Depends(same_site), Depends(authorized)]

    for route, (name, media_type) in WEB_FILES.items():
        content = (WEB_DIR / name).read_bytes()

        async def web_file(content: bytes = content, media_type: str = media_type) -> Response:
            return Response(content, media_type=media_type, headers=WEB_HEADERS)

        app.add_api_route(route, web_file, methods=["GET"], include_in_schema=False)

    @app.get("/health")
    async def health() -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        found = {"status": "ok", "version": __version__, "model": service.shown_model}
        if settings.reise.aktiv:  # daran erkennt ein Client den Reise-Core (ADR-057)
            found["reise"] = "1"
        return found

    def claim(request_id: str | None) -> str | None:
        """None: darf laufen. Sonst die Antwort auf die Wiederholung."""
        if request_id is None:
            return None
        try:
            earlier = ledger.claim(request_id)
        except LedgerError:
            raise HTTPException(
                status_code=503,
                detail="Nicht ausgeführt: Die Anfrage-Nummer ließ sich nicht speichern.",
            ) from None
        if earlier is None:
            return None
        return CUT_OFF_REPLY if earlier == ABORTED else REPEATED_REPLY

    def finished(request_id: str | None, ok: bool) -> None:
        if request_id is not None:
            ledger.finish(request_id, ok)

    def owner_of(http: Request) -> str:
        """Wem ein Lauf gehört: nur dasselbe Gerät sieht das Ergebnis oder bricht ihn ab."""
        if (device := _device_of(http)) is not None:
            return f"geraet:{device.kennung}"
        peer = http.client.host if http.client else ""
        return "lokal" if _is_loopback(peer) else f"adresse:{peer}"

    def still_wanted(chunk: str) -> bool:
        """Eine schon erledigte Rückfrage wird beim Nachlesen nicht neu gestellt."""
        if not chunk.startswith("event: confirm\n"):
            return True
        data = json.loads(chunk.partition("data: ")[2])
        return service.broker.request(str(data["id"])) is not None

    def following(run: laeufe.Run) -> StreamingResponse:
        return StreamingResponse(
            runs.follow(run, keepalive_seconds, still_wanted),
            media_type="text/event-stream",
            headers=SSE_HEADERS,
        )

    @app.post("/v1/chat", dependencies=guarded)
    async def chat(request: ChatRequest, http: Request) -> StreamingResponse:  # pyright: ignore[reportUnusedFunction]
        local = _is_loopback(http.client.host if http.client else "")
        session_id = request.session_id or SHARED_SESSION
        channel = "voice" if request.voice else "api"
        note_device(http)
        if request.telegram:  # nie das gemeinsame Gespräch, nie als "am Gerät"
            channel, session_id, local = "telegram", "telegram", False
        elif request.discord:
            channel, session_id, local = "discord", "discord", False
        key = None
        if settings.aufgabe_ohne_client and request.request_id is not None:
            key = (owner_of(http), request.request_id)
        if (repeated := claim(request.request_id)) is not None:
            if key is not None and (earlier := runs.get(key)) is not None:
                return following(earlier)  # derselbe Lauf: Stand oder Ergebnis, kein zweiter

            async def again() -> AsyncIterator[str]:
                yield _sse("delta", {"text": repeated})
                yield _sse(
                    "done",
                    {"model": service.model_name, "session_id": session_id, "neu": False,
                     "doppelt": True},
                )  # fmt: skip

            return StreamingResponse(again(), media_type="text/event-stream", headers=SSE_HEADERS)
        if request.message.strip().lower() in NEW_SESSION_WORDS:
            service.sessions.clear(session_id)
            finished(request.request_id, True)

            async def reset() -> AsyncIterator[str]:
                yield _sse("delta", {"text": NEW_SESSION_REPLY})
                yield _sse(
                    "done", {"model": service.model_name, "session_id": session_id, "neu": False}
                )

            return StreamingResponse(reset(), media_type="text/event-stream", headers=SSE_HEADERS)
        # Gab es zu dieser ID keinen Verlauf (neu, abgelaufen, Server neu gestartet)? Der Client
        # erfährt es im `done`-Ereignis und kann sagen, dass JARVIS das Gespräch nicht mehr kennt.
        fresh = not service.sessions.history(session_id)
        accepted_at = service.stop_count

        async def events() -> AsyncGenerator[str]:
            answered = service.model_name
            stream = service.stream(
                request.message,
                channel=channel,
                session_id=session_id,
                accepted_at=accepted_at,
                local=local,
                device=device_name(http),
                request_id=request.request_id,
            )
            try:
                async with aclosing(with_keepalive(stream, keepalive_seconds)) as alive:
                    async for event in alive:
                        if not still_valid(http):  # widerrufen: nichts mehr, Aufgabe endet
                            finished(request.request_id, False)
                            return
                        match event:
                            case None:
                                yield KEEPALIVE
                            case Answered(model):
                                answered = model
                            case TextDelta(text):
                                yield _sse("delta", {"text": text})
                            case ToolUsed(name):
                                yield _sse("tool", {"name": name})
                            case Notice(message):
                                yield _sse("notice", {"message": message})
                            case Progress(kind, text):
                                yield _sse("progress", {"kind": kind, "text": text})
                            case ConfirmRequested(request_id, tool, preview, question, risk, voice):
                                yield _sse(
                                    "confirm",
                                    {"id": request_id, "tool": tool, "preview": preview,
                                     "question": question, "risk": risk, "voice_allowed": voice},
                                )  # fmt: skip
            except ChatError as exc:
                finished(request.request_id, False)
                yield _sse("error", {"message": str(exc)})
                return
            except BaseException:  # Client weg oder Server endet
                finished(request.request_id, False)
                raise
            finished(request.request_id, True)
            yield _sse("done", {"model": answered, "session_id": session_id, "neu": fresh})

        if key is not None:
            return following(runs.start(key, events()))
        return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)

    @app.post("/v1/chat/{request_id}/abbrechen", dependencies=guarded)
    async def cancel_chat(  # pyright: ignore[reportUnusedFunction]
        http: Request, request_id: str = PathParam(pattern=REQUEST_ID_PATTERN)
    ) -> dict[str, object]:
        """ "Stopp" eines Geräts für seine eigene Aufgabe (bei `aufgabe_ohne_client` reicht das
        Schließen des Stroms nicht mehr)."""
        cancelled = runs.cancel((owner_of(http), request_id))
        return {"status": "ok", "abgebrochen": cancelled}

    @app.post("/v1/ask", dependencies=guarded)
    async def ask(request: AskRequest, http: Request) -> dict[str, object]:  # pyright: ignore[reportUnusedFunction]
        """Für iPhone-Kurzbefehle (M8.3 Sprechtaste, M8.5 Orts- und Zeit-Auslöser): ein Text hinein,
        die fertige Antwort als Text heraus. Rückfragen kann ein Kurzbefehl nicht beantworten; sie
        werden abgelehnt, und die Antwort sagt, wo bestätigt werden muss. Fester Befehl wie
        "Suit up" oder "Status" geht ohne Modell."""
        session_id = request.session_id or SHARED_SESSION
        note_device(http)
        if (repeated := claim(request.request_id)) is not None:
            return {
                "antwort": repeated,
                "session_id": session_id,
                "bestaetigung_noetig": False,
                "doppelt": True,
            }
        if request.text.strip().lower() in NEW_SESSION_WORDS:
            service.sessions.clear(session_id)
            finished(request.request_id, True)
            return {
                "antwort": NEW_SESSION_REPLY,
                "session_id": session_id,
                "bestaetigung_noetig": False,
            }
        answer: list[str] = []
        needs_confirm = False
        stream = service.stream(
            request.text,
            channel="api",
            session_id=session_id,
            accepted_at=service.stop_count,
            local=_is_loopback(http.client.host if http.client else ""),
            device=device_name(http),
            request_id=request.request_id,
        )
        ok = False
        try:
            async for event in stream:
                if isinstance(event, TextDelta):
                    answer.append(event.text)
                elif isinstance(event, ConfirmRequested):
                    needs_confirm = True
                    service.broker.resolve(event.id, False)
            ok = True
        except ChatError as exc:
            raise HTTPException(status_code=503, detail=str(exc)) from None
        finally:
            finished(request.request_id, ok)
        if not still_valid(http):  # während der Antwort widerrufen: nichts mehr ausliefern
            raise unauthorized()
        text = "".join(answer).strip()
        if needs_confirm:
            text = f"{text}\n{ASK_NEEDS_CONFIRM}".strip()
        return {"antwort": text, "session_id": session_id, "bestaetigung_noetig": needs_confirm}

    @app.get("/v1/meldungen", dependencies=guarded)
    async def meldungen(nach: int = 0) -> dict[str, object]:  # pyright: ignore[reportUnusedFunction]
        """Für einen iPhone-Kurzbefehl (M8.4, Ersatz für Push ohne fremden Server): liefert die
        Meldungen (Erinnerungen, Routinen, Warnungen) seit der Nummer `nach`. Der Kurzbefehl merkt
        sich `stand` und zeigt jede neue Meldung als lokale Mitteilung. Wer nachfragt, gilt
        zehn Minuten als Zuhörer, damit Erinnerungen auch ohne offenes HUD zugestellt werden."""
        watcher.touch_remote()
        stand, items = watcher.recent(max(nach, 0))
        for _, item in items:
            watcher.taken(item)  # mit dieser Antwort abgeholt
        return {
            "stand": stand,
            "meldungen": [
                {
                    "nr": n,
                    "text": r.text,
                    "zeitpunkt": r.when,
                    "warnung": r.text.startswith("Warnung:"),
                }
                for n, r in items
            ],
        }

    @app.post("/v1/confirm/{request_id}", dependencies=guarded)
    async def confirm(  # pyright: ignore[reportUnusedFunction]
        request_id: str, answer: ConfirmAnswer, http: Request
    ) -> dict[str, str]:
        pending = service.broker.request(request_id)
        if answer.approve and pending is not None:
            here = _is_loopback(http.client.host if http.client else "")
            if pending.only_here and not here:
                raise HTTPException(status_code=403, detail="Das geht nur am Gerät selbst.")
            if answer.via == "voice":
                _check_voice_approval(pending, answer)
        via = "voice" if answer.via == "voice" else "screen"
        if not service.broker.resolve(request_id, answer.approve, via):
            old = ledger.question(request_id)
            here = _is_loopback(http.client.host if http.client else "")
            if old is not None and old.status in STALE and (here or not old.only_here):
                raise HTTPException(status_code=410, detail=STALE_CONFIRM)
            raise HTTPException(status_code=404, detail="Unbekannte oder bereits beantwortete ID.")
        return {"status": "ok"}

    @app.get("/v1/confirm", dependencies=guarded)
    async def confirmations(http: Request) -> dict[str, object]:  # pyright: ignore[reportUnusedFunction]
        """Braucht es noch eine Antwort? Offene und erledigte Rückfragen, ohne Inhalte."""
        here = _is_loopback(http.client.host if http.client else "")
        waiting = [
            (r.id, r.tool, r.risk, r.only_here, OPEN) for r in service.broker.open_requests()
        ]
        old = [(q.id, q.tool, q.risk, q.only_here, q.status) for q in ledger.settled()]
        return {
            "rueckfragen": [
                {
                    "id": request_id,
                    "tool": tool,
                    "risk": risk,
                    "status": status,
                    "antwort_noetig": status == OPEN,
                }
                for request_id, tool, risk, only_here, status in [*old, *waiting]
                if here or not only_here
            ]
        }

    @app.post("/v1/screen", dependencies=guarded)
    async def screen(switch: ScreenSwitch, request: Request) -> dict[str, object]:  # pyright: ignore[reportUnusedFunction]
        """Bildschirm-Schalter (M4.8). Aus geht von überall, an nur vom PC selbst (Tray, Kürzel):
        weder das Handy noch ein Modell sollen JARVIS den Bildschirm sehen lassen können."""
        if switch.on and not _is_loopback(request.client.host if request.client else ""):
            raise HTTPException(
                status_code=403, detail="Einschalten nur am PC selbst (Tray oder Strg+Alt+B)."
            )
        return {"status": "ok", "an": service.set_screen(switch.on, "api")}

    @app.post("/v1/recording", dependencies=guarded)
    async def recording(switch: RecordingSwitch, request: Request) -> dict[str, object]:  # pyright: ignore[reportUnusedFunction]
        """Vormachen (M4.14): Aufnahme an nur vom PC selbst (Tray, Strg+Alt+R), nie vom Handy
        oder Modell; aus von überall. Antwort ohne Inhalte: Name des Ablaufs und Zahl der
        Schritte stehen nur in der Antwort an den PC, nie im Audit."""
        if switch.on and not _is_loopback(request.client.host if request.client else ""):
            raise HTTPException(
                status_code=403, detail="Aufnahme nur am PC selbst (Tray oder Strg+Alt+R)."
            )
        try:
            last = await service.set_recording(switch.on, "api")
        except RecordingError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from None
        return {"status": "ok", "an": service.recording.running, "letzte": last}

    async def outside_needs_token(
        request: Request, authorization: str | None = Header(default=None)
    ) -> None:
        """Für Aktionen an diesem PC: von außen immer nur mit Token, auch wenn fürs Handy keins
        verlangt wird (phone_token = false)."""
        if not _is_loopback(request.client.host if request.client else ""):
            if settings.geraete.aktiv:
                if "pc_anzeige" not in device_or_refuse(request, authorization).rechte:
                    raise HTTPException(status_code=403, detail="Dafür fehlt dem Gerät das Recht.")
                return
            if expected is None:
                raise HTTPException(status_code=403, detail="Dafür ist ein Token nötig.")
            require_token(authorization)

    pc_action = [Depends(same_site), Depends(outside_needs_token)]

    @app.post("/v1/spotify/show", dependencies=pc_action)
    async def spotify_big() -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Spotify an diesem PC öffnen und groß zeigen."""
        shown = await asyncio.to_thread(spotify_show.show)
        service.record_event("api", "spotify_show", "WRITE_LOCAL", "ALLOW", "ok")
        return {"status": "ok", "spotify": shown}

    def start_song_guard(http: Request) -> None:
        """Am Gerät selbst nur, wenn dieser Core auf dem Mac läuft; sonst nur ein eigenes Gerät
        mit dem Recht `startmusik`."""
        if not _is_loopback(http.client.host if http.client else ""):
            with_right(http, "startmusik")
        elif sys.platform != "darwin":
            raise HTTPException(status_code=403, detail="Das Startlied gibt es nur für den Mac.")
        note_device(http)

    @app.post("/v1/startmusik", dependencies=guarded)
    async def start_music(http: Request) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Das feste Startlied des Mac-HUD (ADR-026). Ohne Parameter: Titel und Gerät stehen
        fest."""
        start_song_guard(http)
        return await service.start_song()

    @app.post("/v1/startmusik/vorbereiten", dependencies=guarded)
    async def prepare_music(http: Request) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Beim Doppelklatschen: Titel und Gerät nur lesen, damit das Lied gleich kommt."""
        start_song_guard(http)
        return await service.prepare_start_song()

    @app.post("/v1/startmusik/pause", dependencies=guarded)
    async def pause_music(http: Request) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Genau dieses selbst gestartete Lied anhalten (ADR-062), ohne Parameter."""
        start_song_guard(http)
        return await service.pause_start_song()

    @app.post("/v1/hud/open", dependencies=pc_action)
    async def hud_open(geste: bool = False) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Das HUD an diesem PC zeigen oder starten. `geste`: die Klatsch-Geste öffnet, das HUD
        zeigt dann die Kern-Ansicht mit Anflug."""
        if geste:
            gesture.mark_gesture()  # vor dem Start: ein neues HUD liest sie beim Start
        shown = await asyncio.to_thread(hud.start_hud)
        service.status.publish("show")
        if geste:
            service.status.publish("geste")
        service.record_event("api", "hud_open", "WRITE_LOCAL", "ALLOW", "ok")
        return {"status": "ok", "hud": shown}

    @app.post("/v1/hud/close", dependencies=pc_action)
    async def hud_close() -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Das Gegenstück ("Gute Nacht"), gleiches Recht: HUDs an diesem Core ausblenden, mit
        `[geraete] gute_nacht_beendet` JARVIS an diesem PC ganz beenden."""
        service.status.publish("hide")
        service.record_event("api", "hud_close", "WRITE_LOCAL", "ALLOW", "ok")
        if settings.geraete.gute_nacht_beendet:
            ended = await asyncio.to_thread(power.end_jarvis)
            status = "ok" if ended else "error"
            service.record_event("api", "jarvis_ende", "WRITE_LOCAL", "ALLOW", status)
        return {"status": "ok"}

    @app.post("/v1/stop", dependencies=guarded)
    async def stop() -> dict[str, object]:  # pyright: ignore[reportUnusedFunction]
        """Not-Aus (ADR-018): bricht alle laufenden und wartenden Anfragen ab."""
        return {"status": "ok", "abgebrochen": service.emergency_stop("api")}

    def with_right(http: Request, right: str) -> Device:
        """Nur ein eigenes Gerät mit diesem Recht; ohne Token-Pflicht gibt es das nicht."""
        device = _device_of(http)
        if device is None or right not in device.rechte:
            raise HTTPException(status_code=403, detail="Dafür fehlt dem Gerät das Recht.")
        return device

    def still_with_right(http: Request, right: str) -> None:
        """Nach Upload und Auswertung noch einmal: Widerruf und entzogenes Recht gelten auch für
        eine schon offene Anfrage."""
        device = devices.check(getattr(http.state, "device_token", ""))
        if device is None:
            raise unauthorized()
        if right not in device.rechte:
            raise HTTPException(status_code=403, detail="Dafür fehlt dem Gerät das Recht.")

    def sync_home(http: Request) -> tuple[Path, str]:
        """Nur ein eigenes Gerät mit dem Recht `abgleich` (ADR-058)."""
        device = with_right(http, "abgleich")
        if umzug.own_files({name: cfg.args for name, cfg in settings.mcp_servers.items()}):
            raise HTTPException(
                status_code=409, detail="Am PC nutzt ein Server eine eigene Datei (--datei)."
            )
        return Path.home() / ".jarvis", device.name

    @app.get("/v1/abgleich", dependencies=guarded)
    async def sync_export(http: Request) -> dict[str, list[dict[str, Any]]]:  # pyright: ignore[reportUnusedFunction]
        home, device = sync_home(http)
        service.record_event("api", f"geraet_{device}", "READ", "ALLOW", "ok")
        service.record_event("api", "abgleich_lesen", "READ", "ALLOW", "ok")
        return await asyncio.to_thread(abgleich.export, home)

    @app.post("/v1/abgleich", dependencies=guarded)
    async def sync_apply(changes: dict[str, Any], http: Request) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Fügt an und ändert, löscht nie. Davor eine Sicherung der Ablagen am PC."""
        home, device = sync_home(http)
        service.record_event("api", f"geraet_{device}", "WRITE_LOCAL", "ALLOW", "ok")

        def write() -> None:
            umzug.secure_home(home, settings.data_dir, datetime.now())
            abgleich.apply(home, changes)

        try:
            await asyncio.to_thread(write)
        except (abgleich.SyncError, umzug.MigrationError) as exc:
            service.record_event("api", "abgleich_schreiben", "WRITE_LOCAL", "ALLOW", "error")
            raise HTTPException(status_code=400, detail=str(exc)) from None
        service.record_event("api", "abgleich_schreiben", "WRITE_LOCAL", "ALLOW", "ok")
        return {"status": "ok"}

    @app.post("/v1/erkennen", dependencies=guarded)
    async def recognize(http: Request) -> dict[str, object]:  # pyright: ignore[reportUnusedFunction]
        """Sprachaufnahme eines Geräts nach seinem Weckwort erkennen (Recht `ton`)."""
        with_right(http, "ton")
        note_device(http)
        text, language = await recognizer.recognize(await ton.read_limited(http, ton.MAX_BYTES))
        service.record_event("voice", "erkennen", "READ", "ALLOW", "ok")
        still_with_right(http, "ton")
        return {"text": text, "sprache": language}

    @app.post("/v1/voice/event", dependencies=guarded)
    async def voice_event(item: VoiceEvent) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Meldungen des Sprachclients: Diktat (Audit), Zustand und Mikrofon (Audit und HUD),
        Pegel und Lebenszeichen (nur HUD)."""
        match item.event:
            case "dictation_start" | "dictation_end":
                service.record_event("voice", f"voice_{item.event}", "WRITE_LOCAL", "ALLOW", "ok")
            case "ruhe":  # nach "Gute Nacht": diesem Client nur noch Selbstgestelltes
                watcher.set_resting(item.kennung or "", bool(item.on))
            case "quote_end":  # niemand antwortet mehr auf "Satz merken" (J-027)
                service.sessions.end_quotes()
            case "state":
                service.record_event("voice", "voice_state", "READ", "ALLOW", "ok")
                service.status.publish("state", state=item.state)
            case "mic":
                tool = "voice_mic_on" if item.on else "voice_mic_off"
                service.record_event("voice", tool, "READ", "ALLOW", "ok")
                service.status.publish("mic", on=item.on)
            case "camera":
                tool = "voice_camera_on" if item.on else "voice_camera_off"
                service.record_event("voice", tool, "READ", "ALLOW", "ok")
                service.status.publish("hand_watch", on=item.on)
            case "level":
                service.status.publish("level", level=item.level, source=item.source)
            case "heartbeat":
                service.status.publish("heartbeat")
            case "agent":
                color = service.agent_color(item.name or "")
                service.status.publish("agent", name=item.name, farbe=color)
        return {"status": "ok"}

    @app.get("/v1/tiles", dependencies=guarded)
    async def tiles_view() -> dict[str, object]:  # pyright: ignore[reportUnusedFunction]
        """Live-Kacheln fürs HUD (M3.6): System, Termine, offene Aufgaben, Fokus."""
        return await tiles.tiles()

    @app.get("/v1/widget", dependencies=guarded)
    async def widget_view() -> dict[str, object]:  # pyright: ignore[reportUnusedFunction]
        """Kompakter Überblick fürs iPhone-Widget (M8.6): `zeilen` plus `text` zum Einfügen."""
        lines = widget_lines(await tiles.tiles(), datetime.now(TZ).date())
        return {"zeilen": lines, "text": "\n".join(lines)}

    async def action_events(http: Request, device: str) -> AsyncIterator[str]:
        with actions.connect(device) as queue:
            yield _sse("ready", {})
            async with aclosing(with_keepalive(merge_queues(queue), keepalive_seconds)) as items:
                item: Action | PhotoRequest | None
                async for item in items:
                    if not still_valid(http):  # widerrufen: nichts mehr an dieses Gerät
                        return
                    if item is None:
                        yield KEEPALIVE
                    elif not actions.live(item):  # Verfallenes und Verworfenes nie nachliefern
                        continue
                    elif isinstance(item, PhotoRequest):
                        yield _sse("foto", {"id": item.id, "anfrage": item.anfrage})
                    else:
                        yield _sse(
                            "aktion",
                            {"id": item.id, "aktion": item.name, "argumente": item.args},
                        )

    @app.post("/v1/aktion/{aktion_id}", dependencies=guarded)
    async def action_result(  # pyright: ignore[reportUnusedFunction]
        aktion_id: str, result: ActionResult, http: Request
    ) -> dict[str, str]:
        device = with_right(http, "aktionen")
        if not actions.answer(aktion_id, device.name, result.status):
            raise HTTPException(status_code=404, detail="Unbekannte oder verfallene Aktion.")
        return {"status": "ok"}

    @app.post("/v1/bild/{nummer}", dependencies=guarded)
    async def photo(nummer: str, http: Request) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        """Das eine angeforderte Foto (ADR-054): roh in den Speicher, nie in eine Datei."""
        device = with_right(http, "kamerabild")
        if not actions.expects_photo(nummer, device.name):  # ungebeten: gar nicht erst lesen
            raise HTTPException(status_code=404, detail="Kein Foto angefordert.")
        jpeg = await ton.read_limited(http, MAX_PHOTO_BYTES)
        still_with_right(http, "kamerabild")
        if not jpeg.startswith(JPEG_START):
            raise HTTPException(status_code=400, detail="Nur JPEG.")
        if not actions.answer_photo(nummer, device.name, jpeg):
            raise HTTPException(status_code=404, detail="Kein Foto angefordert.")
        return {"status": "ok"}

    @app.delete("/v1/bild/{nummer}", dependencies=guarded)
    async def no_photo(nummer: str, http: Request) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        device = with_right(http, "kamerabild")
        if not actions.answer_photo(nummer, device.name, "abgelehnt"):
            raise HTTPException(status_code=404, detail="Kein Foto angefordert.")
        return {"status": "ok"}

    @app.get("/v1/events", dependencies=guarded)
    async def events_stream(  # pyright: ignore[reportUnusedFunction]
        http: Request,
        nur: Literal["aktionen"] | None = None,
        stimme: bool = False,
        kennung: str = "",
    ) -> StreamingResponse:
        """Dauerhafter Stream für Meldungen ohne Anfrage: Erinnerungen (ADR-013), Rückfragen
        (auch auf einem anderen Gerät beantwortbar) und Status-Ereignisse fürs HUD (M3, ADR-024;
        nie Inhalte). `stimme`: ein Sprachclient, er liest vor (ADR-059). Beim Verbinden kommt der
        aktuelle Stand als `snapshot`. Rückfragen, die
        Bildschirm- oder Kamerainhalt zeigen, gehen nur an dieses Gerät selbst."""
        here = _is_loopback(http.client.host if http.client else "")

        if nur == "aktionen":  # eigener Strom eines Geräts, nur für Aktionen an dieses Gerät
            device = _device_of(http)
            if device is None or not device.rechte & {"aktionen", "kamerabild"}:
                raise HTTPException(status_code=403, detail="Dafür fehlt dem Gerät das Recht.")
            return StreamingResponse(
                action_events(http, device.name),
                media_type="text/event-stream",
                headers=SSE_HEADERS,
            )

        async def events() -> AsyncIterator[str]:
            yield _sse("ready", {"erinnerungen": watcher.enabled})
            with (
                watcher.listen(spoken=stimme, kennung=kennung[:32]) as reminder_queue,
                service.broker.listen() as confirm_queue,
                service.status.listen() as status_queue,
            ):
                yield _sse("snapshot", dict(service.status.snapshot()))
                for old in ledger.settled():  # während der Trennung oder beim Neustart verfallen
                    recent = time.time() - old.since <= STALE_NOTICE_SECONDS
                    if recent and old.status in STALE and (here or not old.only_here):
                        yield _sse(
                            "confirm_done",
                            {"id": old.id, "approved": None, "veraltet": True, "tool": old.tool},
                        )
                for request in service.broker.open_requests():  # schon offene Rückfragen
                    confirm_queue.put_nowait(request)
                merged = merge_queues(reminder_queue, confirm_queue, status_queue)
                item: Reminder | ConfirmRequest | ConfirmDone | StatusEvent | None
                async for item in with_keepalive(merged, keepalive_seconds):
                    # Widerrufen oder erneuert: nichts mehr liefern, spätestens beim Lebenszeichen.
                    if not still_valid(http):
                        return
                    if item is None:
                        yield KEEPALIVE
                    elif isinstance(item, StatusEvent):
                        yield _sse(item.kind, dict(item.data))
                    elif isinstance(item, Reminder):
                        told: dict[str, object] = {
                            "id": item.id,
                            "text": item.text,
                            "zeitpunkt": item.when,
                        }
                        yield _sse("reminder", told | ({"eigen": True} if item.own else {}))
                        watcher.taken(item)  # erst hier ist sie beim Client abgeschickt
                    elif isinstance(item, ConfirmRequest):
                        if item.only_here and not here:
                            continue
                        yield _sse(
                            "confirm",
                            {"id": item.id, "tool": item.tool, "preview": item.preview,
                             "question": item.question, "risk": item.risk,
                             "voice_allowed": item.voice_allowed},
                        )  # fmt: skip
                    else:
                        yield _sse("confirm_done", {"id": item.id, "approved": item.approved})

        return StreamingResponse(events(), media_type="text/event-stream", headers=SSE_HEADERS)

    @app.delete("/v1/sessions/{session_id}", dependencies=guarded)
    async def forget_session(session_id: str) -> dict[str, str]:  # pyright: ignore[reportUnusedFunction]
        if not is_valid_session_id(session_id) or not service.sessions.clear(session_id):
            raise HTTPException(status_code=404, detail="Unbekannte Sitzung.")
        return {"status": "ok"}

    return app
