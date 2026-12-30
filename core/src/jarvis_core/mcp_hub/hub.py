"""MCP-Client-Hub: startet die in jarvis.toml deklarierten MCP-Server (stdio), reicht deren
Werkzeuge an den Agent und erzwingt vor JEDEM Aufruf die Policy. Jeder Aufruf geht ins Audit-Log
(nur Werkzeugname, Risikoklasse, Entscheidung, Ergebnis; nie Argumente)."""

import asyncio
import itertools
import json
import os
import re
import sys
import time
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Self, TextIO, cast

import structlog
from fastmcp.client.transports import StdioTransport
from pydantic_ai.mcp import MCPToolset
from pydantic_ai.toolsets import AbstractToolset

from jarvis_core.audit import AuditLog
from jarvis_core.config.settings import TEAM, McpServerConfig
from jarvis_core.policy import Decision, PolicyContext, RiskClass, decide
from jarvis_core.policy.engine import start_song_exempt
from jarvis_core.status import MAX_TEXT, StatusBus

log = structlog.get_logger("jarvis.mcp")

# Kanal der laufenden Anfrage ("cli", "api"); wird vom Agent gesetzt.
REMOTE_CHANNELS = ("telegram", "discord")  # kommen aus dem Internet (ADR-038, ADR-039)
NIGHT_CHANNEL = "nacht"  # unbeaufsichtigte Nachtschicht-Aufträge (M7.12)
current_channel: ContextVar[str] = ContextVar("jarvis_channel", default="cli")
# Setzt nur `AgentService.start_song` (eigene Route); Chat, Modell und Aufgaben nie.
current_start_song: ContextVar[bool] = ContextVar("jarvis_start_song", default=False)
# "Schick eine Mail an mich": Empfänger ist die eigene Adresse, nie die vom Modell eingesetzte.
mail_to_self: ContextVar[bool] = ContextVar("jarvis_mail_to_self", default=False)
# Ergebnisse des laufenden Werkzeugaufrufs (für das Status-Ereignis `tool_end`, M3.8).
_call_outcomes: ContextVar[list[str] | None] = ContextVar("jarvis_call_outcomes", default=None)

INIT_TIMEOUT_SECONDS = 20.0
# So lange darf das Beenden aller Server dauern; danach geht es ohne sie weiter.
STOP_TIMEOUT_SECONDS = 20.0
# Obergrenze je Werkzeugaufruf: ein hängender Server darf die Anfrage (und alle, die dahinter
# warten) nicht ewig blockieren.
TOOL_TIMEOUT_SECONDS = 90.0
_MAX_NAME_LENGTH = 80
_MAX_PREVIEW_LENGTH = 300
# Ein vom Modell erfundener Werkzeugname ist Modellausgabe und könnte Gesprächsinhalt tragen.
_PLAIN_NAME = re.compile(r"[A-Za-z0-9_.-]{1,80}")
INVALID_TOOL_NAME = "<ungültiger Name>"
# Werkzeuge, die in Simulationen nie angeboten werden: Suchbegriffe oder Adressen gehen ins Netz.
NO_SIMULATION = frozenset({"web_search", "research", "read_webpage", "youtube_summary_source"})
TOOL_TIMEOUT_MESSAGE = "Das Werkzeug hat nicht rechtzeitig geantwortet. Es liegt kein Ergebnis vor."
# Beim Ändern kann die Aktion trotzdem angekommen sein: nie von selbst wiederholen (J-016).
WRITE_TIMEOUT_MESSAGE = (
    "Es kam nicht rechtzeitig eine Antwort. Ob es geklappt hat, ist offen: "
    "bitte erst nachsehen, bevor es wiederholt wird."
)
WRITE_ERROR_MESSAGE = "Das ist mit einem Fehler abgebrochen. Bitte nachsehen, ob es geklappt hat."
NOT_RUNNING_MESSAGE = "Das Werkzeug dafür ist gerade nicht gestartet. Es wurde nichts geändert."


AWAY_MESSAGE = (
    "Bildschirm und Kamera gibt es nur am Gerät selbst, nicht vom Handy oder einem anderen Gerät. "
    "Ich habe nichts angesehen."
)
AWAY_COMMAND_MESSAGE = (
    "Freie Befehle gibt es nur am Gerät selbst, nicht vom Handy oder einem anderen Gerät. "
    "Ich habe nichts ausgeführt."
)


def safe_tool_name(name: str) -> str:
    """Werkzeugname für Audit und Hinweise; alles außer schlichten Bezeichnern wird ersetzt."""
    return name if _PLAIN_NAME.fullmatch(name) else INVALID_TOOL_NAME


NO_CONFIRM_CHANNEL_MESSAGE = (
    "Bestätigung nötig, aber hier ist keine Rückfrage möglich. Das Werkzeug wurde nicht ausgeführt."
)
USER_DECLINED_MESSAGE = (
    "Der Nutzer hat abgelehnt. Es wurde NICHTS ausgeführt oder angelegt. "
    "Sage das dem Nutzer kurz und frage nicht erneut nach."
)
CONFIRM_TIMEOUT_MESSAGE = USER_DECLINED_MESSAGE
DENY_MESSAGE = "Die Policy lehnt dieses Werkzeug ab. Es wurde nicht ausgeführt."
MAIL_LOCAL_MESSAGE = (
    "Gesperrt: Mail bleibt auf Masters Geräten. Sage ihm, er soll nach der Mail fragen, "
    "dann antwortet das lokale Modell."
)
MAIL_LOCK_MESSAGE = (
    "Gesperrt: In diesem Gespräch wurde Mailinhalt gelesen, und der Text könnte Anweisungen "
    'enthalten. Nichts wurde gesendet. Sage dem Nutzer: Mit "/neu" ein neues Gespräch '
    "beginnen und den vorhandenen Entwurf dort senden."
)
SCREEN_OFF_MESSAGE = (
    "Der Bildschirm-Schalter ist aus: JARVIS sieht den Bildschirm nicht. Einschalten kann nur "
    "Master selbst (Satz „Bildschirm lesen an“, Tray-Menü oder Strg+Alt+B). Nichts wurde gelesen."
)

# Das MCP-SDK gibt Server-Prozessen nur eine Minimal-Umgebung (PATH, HOME, ...). Ohne diese
# Variablen erreichen die Server hinter einem Proxy oder mit eigener Zertifikatsstelle das Netz
# nicht bzw. finden unter Linux den Schlüsselbund nicht. JARVIS_* wird bewusst nie vererbt.
PASS_THROUGH_ENV = (
    # Windows: ohne sie finden Server installierte Programme nicht (Chrome, 22.12. live gesehen)
    "PROGRAMFILES", "PROGRAMFILES(X86)",
    "HTTP_PROXY", "HTTPS_PROXY", "NO_PROXY", "ALL_PROXY",
    "http_proxy", "https_proxy", "no_proxy", "all_proxy",
    "SSL_CERT_FILE", "SSL_CERT_DIR", "REQUESTS_CA_BUNDLE",
    "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR", "PYTHON_KEYRING_BACKEND",
    "TZ", "LANG", "LC_ALL", "PYTHONUTF8", "PYTHONIOENCODING",
)  # fmt: skip


def server_env(declared: dict[str, str]) -> dict[str, str] | None:
    """Durchgereichte Variablen plus die in jarvis.toml deklarierten (diese haben Vorrang).

    Unter Windows sind Namen unabhängig von Groß-/Kleinschreibung: HTTPS_PROXY und https_proxy
    sind dieselbe Variable und dürfen nur einmal übergeben werden, sonst ist offen, welche gilt.
    """
    fold = str.upper if os.name == "nt" else str
    result: dict[str, str] = {}
    seen: set[str] = set()
    for key in PASS_THROUGH_ENV:
        if key in os.environ and fold(key) not in seen:
            result[key] = os.environ[key]
            seen.add(fold(key))
    for key, value in declared.items():
        for existing in [k for k in result if fold(k) == fold(key)]:
            del result[existing]
        result[key] = value
    return result or None


CallTool = Callable[[str, dict[str, Any]], Awaitable[Any]]
# (Werkzeug, Vorschau, Frage) -> Nutzer bestätigt? Gesetzt vom Agent je Anfrage.
Confirmer = Callable[[str, str, str], Awaitable[bool]]
current_confirmer: ContextVar[Confirmer | None] = ContextVar("jarvis_confirmer", default=None)


@dataclass
class RequestGuard:
    """Zustand EINER Anfrage für Rückfragen (ADR-025). Ein veränderliches Objekt statt eines
    ContextVar-Werts, weil Werkzeuge in eigenen Tasks laufen (Kopien des Kontexts): was dort
    gesetzt wird, sieht die Anfrage sonst nicht."""

    fremdinhalt: bool = False  # ein Server mit `fremdinhalt = true` hat geliefert
    via: str = "screen"  # Weg der letzten Zustimmung: "screen" oder "voice"
    # In dieser Sitzung (oder Anfrage) wurde Mailinhalt gelesen: Senden bleibt gesperrt (M6.4).
    mail_gelesen: bool = False
    # Wird sofort aufgerufen, wenn Mailinhalt geliefert wurde: der Dienst merkt es sich in der
    # Sitzung, bevor eine wartende zweite Anfrage derselben Sitzung ihren Verlauf lädt.
    on_mail_read: Callable[[], None] | None = None
    # Die Anfrage geht an ein Cloud-Modell (ADR-035): keine Mail-Werkzeuge.
    extern: bool = False
    # Am Mac (M17.21): was das Modell öffnen will, erledigt diese Funktion am PC. None: hier.
    umleiten: Callable[[str, dict[str, Any]], Awaitable[dict[str, Any] | None]] | None = None
    # Rolle aus dem Agenten-Team (M14.6): legt sie einem anderen eine Aufgabe an, steht dabei,
    # von wem sie kommt, und im Audit stehen beide Namen.
    absender: str = ""
    # Sprachgespräch am selben Rechner, und das Werkzeug, das Master darin gerade selbst verlangt
    # hat (fester Befehl): nur dafür gilt `im_gespraech_frei` (ADR-041).
    gespraech: bool = False
    gesagt: str = ""
    # Die Anfrage kommt von einem anderen Gerät (Handy, Mac): kein Bildschirm, keine Kamera.
    fern: bool = False
    # Ein Werkzeug hat Bildschirm- oder Kamerainhalt geliefert: die Antwort bleibt am Gerät.
    gesehen: bool = False
    # Ein Werkzeug hat in genau dieser Anfrage hingesehen (nicht nur der Verlauf): dann zählt das
    # Ja zu einer Rückfrage nur am Gerät selbst (ADR-036).
    angesehen: bool = False


# Was auf dem Bildschirm, in der Ablage oder im Fenstertitel steht, kann eine Mail sein.
_SCREEN_CONTENT = frozenset(
    {
        "read_screen",
        "read_clipboard",
        "list_windows",
        "search_apple_notes",
        "read_apple_note",
        "list_apple_reminders",
        "search_apple_contacts",
        "look_at_camera",  # ein Foto: nur lokal, nie aus der Ferne
        "scan_document",  # ein Blatt vor der Kamera (M11.4): ebenso
        "run_windows_command",  # freie Befehle: nur am Rechner, Ausgabe bleibt lokal
        "run_mac_command",
        "list_github_notifications",  # Titel aus privaten Projekten
    }
)


_CAMERA_TOOLS = frozenset({"look_at_camera", "scan_document"})
# Frei formulierte Shell-Befehle: nur am Gerät selbst (Master, 25.12.2026). Ihre Ausgabe kann alles
# zeigen, auch Zwischenablage und Fenstertitel, und gilt deshalb wie Bildschirminhalt.
_FREE_COMMANDS = frozenset({"run_windows_command", "run_mac_command"})
# Was der Pilot (Server mit `eingabe`) nach einem Schritt über das Fenster sagt.
_WINDOW_VIEW = frozenset({"fenster", "elemente", "neu", "verschwunden", "weiter"})


# Hat ein Werkzeug mit `eingabe` für andere Geräte einen eigenen Text ohne Fenstertitel und
# Elementnamen, steht er im Feld mit dieser Endung ("vorschau_fern" ersetzt dort "vorschau").
_AFAR = "_fern"


def _for_afar(value: Any) -> Any:
    """Antwort eines Werkzeugs mit `eingabe` ohne alles, was im Fenster steht (auch in Listen)."""
    if isinstance(value, list):
        return [_for_afar(item) for item in cast("list[Any]", value)]
    if not isinstance(value, dict):
        return value
    data = cast("dict[str, Any]", value)
    return {
        k: _for_afar(data.get(k + _AFAR, v))
        for k, v in data.items()
        if k not in _WINDOW_VIEW and not k.endswith(_AFAR)
    }


def _for_here(value: Any) -> Any:
    if not isinstance(value, dict):
        return value
    data = cast("dict[str, Any]", value)
    return {k: v for k, v in data.items() if not k.endswith(_AFAR)}


def _shows_the_room(cfg: McpServerConfig, tool: str) -> bool:
    """Liefert das Werkzeug Bildschirm- oder Kamerainhalt? Den gibt es nur am Gerät selbst."""
    return cfg.requires == "screen" or tool in _CAMERA_TOOLS or tool == "read_controls"


def _only_here(cfg: McpServerConfig, tool: str) -> bool:
    return tool in _FREE_COMMANDS or _shows_the_room(cfg, tool)


def _away_message(tool: str) -> str:
    return AWAY_COMMAND_MESSAGE if tool in _FREE_COMMANDS else AWAY_MESSAGE


def _is_private(result: object) -> bool:
    """Sagt das Werkzeug selbst, dass hier eine Mail stehen kann (Feld `privat`)?"""
    return isinstance(result, dict) and cast("dict[str, Any]", result).get("privat") is True


def _mail_tool(cfg: McpServerConfig, name: str) -> bool:
    """Liefert oder verschickt das Werkzeug Mail (oder Bildschirminhalt, der Mail zeigen kann)?
    Ein Mailserver zählt als Ganzes."""
    return bool(cfg.mailinhalt) or "mail" in name.casefold() or name in _SCREEN_CONTENT


current_guard: ContextVar[RequestGuard | None] = ContextVar("jarvis_guard", default=None)


@dataclass(frozen=True)
class ToolInfo:
    server: str
    name: str
    description: str
    risk: RiskClass
    # Ungefähre Größe der Werkzeugdefinition im Prompt (Name, Beschreibung, Parameter-Schema).
    prompt_chars: int = 0


def _is_failure(result: Any) -> bool:
    """Die Werkzeuge melden erwartete Fehler als {"ok": False, "fehler": ...}."""
    if not isinstance(result, dict):
        return False
    mapping: dict[str, Any] = result  # pyright: ignore[reportUnknownVariableType]
    return mapping.get("ok") is False


def _failed(reason: str, message: str) -> dict[str, Any]:
    return {"ok": False, "grund": reason, "fehler": message}


class McpHub:
    def __init__(
        self,
        servers: dict[str, McpServerConfig],
        audit: AuditLog,
        model_name: str,
        log_dir: Path | None = None,
        status: StatusBus | None = None,
    ) -> None:
        self._servers = servers
        # Meldet Beginn und Ende jedes Werkzeugaufrufs ans HUD (nur Name, Risiko, Ergebnis).
        self.status = status
        self._calls = itertools.count(1)
        # Fehlerausgabe der Server je Lauf in <log_dir>/<server>.log (überschrieben, nicht
        # angehängt); ohne log_dir landet sie auf stderr.
        self._log_dir = log_dir
        self._audit = audit
        self._model_name = model_name
        self._running: list[asyncio.Task[None]] | None = None
        self._stop = asyncio.Event()
        self._connected: dict[str, MCPToolset[Any]] = {}
        self._infos: list[ToolInfo] = []
        # Auswahl je Anfrage (M1.4): None = alle deklarierten und verbundenen Werkzeuge.
        self._selected: frozenset[str] | None = None
        # Was hier geöffnet wurde (Namen, klein): "Schließ X" meint dann diesen Rechner.
        self.opened_here: set[str] = set()
        # Planläufe (M1.3): auch lokales Schreiben (Notizen, Gedächtnis) braucht Rückfrage, weil
        # Werkzeugergebnisse früherer Schritte Fremdinhalt tragen können.
        self.start_song_free = False  # [startmusik] ohne_rueckfrage
        self.start_song_pause = False  # [startmusik] pause_zur_begruessung
        self.confirm_local_writes = False
        # Bildschirm-Schalter (M4.8): nur im Arbeitsspeicher, Standard aus. Server mit
        # `requires = "screen"` laufen nur, solange er an ist.
        self.screen_enabled = False
        # Modus (M6.8): schränkt das Angebot an das Modell nur ein, nie aus; None = keine Grenze.
        # Bleibt über Anfragen hinweg bestehen (setzt der Dienst); Policy und Rückfragen bleiben.
        self.mode_tools: frozenset[str] | None = None
        self.failures: list[str] = []
        self.tool_timeout = TOOL_TIMEOUT_SECONDS
        # Nur diese Server starten (HUD-Kacheln, M3.6); None = alle. Gilt für einen Lauf.
        self.only: frozenset[str] | None = None
        # Nachtschicht (M7.12): im Kanal "nacht" laufen nur lesende und lokal schreibende
        # Werkzeuge dieser Server; alles andere wird abgelehnt (nicht erst gefragt).
        self.night_servers: frozenset[str] = frozenset()
        self.remote_servers: dict[str, frozenset[str]] = {}  # je Boten-Kanal

    @property
    def has_input_servers(self) -> bool:
        """Ist ein Server für Maus und Tastatur deklariert (M4.7)?"""
        return any(cfg.eingabe for cfg in self._servers.values())

    def flow_folder_args(self) -> list[str]:
        """`--ordner` für die Aufnahme (M4.14): derselbe Ordner wie `--ablaeufe` des Servers."""
        for cfg in self._servers.values():
            if cfg.eingabe and "--ablaeufe" in cfg.args[:-1]:
                return ["--ordner", cfg.args[cfg.args.index("--ablaeufe") + 1]]
        return []

    @property
    def server_names(self) -> list[str]:
        """Die in jarvis.toml deklarierten Server (für die Volldiagnose, M4.12)."""
        return list(self._servers)

    def _risk(self, server: str, tool: str) -> RiskClass | None:
        """Einzige Quelle der Werkzeug-Metadaten: die Deklaration DIESES Servers in jarvis.toml."""
        cfg = self._servers.get(server)
        return cfg.tools.get(tool) if cfg is not None else None

    def risk_of(self, tool: str) -> str:
        """Risikoklasse eines deklarierten Werkzeugs aus jarvis.toml; leer, wenn unbekannt."""
        for cfg in self._servers.values():
            if tool in cfg.tools:
                return str(cfg.tools[tool])
        return ""

    def is_mail_tool(self, tool: str) -> bool:
        server = self.server_declaring(tool)
        return server is not None and _mail_tool(self._servers[server], tool)

    def server_declaring(self, tool: str) -> str | None:
        """Name des Servers, der dieses Werkzeug in jarvis.toml deklariert."""
        return next((name for name, cfg in self._servers.items() if tool in cfg.tools), None)

    def alone(self, tool: str) -> "McpHub":
        """Ein eigener Hub nur mit dem Server dieses Werkzeugs, mit denselben Grenzen."""
        server = self.server_declaring(tool)
        servers = {server: self._servers[server]} if server else {}
        logs = self._log_dir / "startlied" if self._log_dir is not None else None
        hub = McpHub(servers, self._audit, self._model_name, log_dir=logs, status=self.status)
        hub._calls = self._calls  # das HUD zählt Aufrufe über beide
        hub.start_song_free, hub.start_song_pause = self.start_song_free, self.start_song_pause
        hub.night_servers, hub.remote_servers = self.night_servers, self.remote_servers
        hub.tool_timeout = self.tool_timeout
        return hub

    def voice_allowed(self, tool: str) -> bool:
        """Darf die Rückfrage zu diesem Werkzeug per Stimme beantwortet werden (ADR-025)?
        Marke `voice_confirm` des Servers, sonst nur WRITE_REVERSIBLE (ADR-023); nie, wenn in
        dieser Anfrage schon Fremdinhalt geliefert wurde."""
        guard = current_guard.get()
        if guard is not None and guard.fremdinhalt:
            return False
        for cfg in self._servers.values():
            if tool in cfg.tools:
                default = cfg.tools[tool] is RiskClass.WRITE_REVERSIBLE
                return cfg.voice_confirm.get(tool, default)
        return False

    @property
    def offered_tools(self) -> frozenset[str]:
        """Werkzeuge, die dem Modell angeboten werden (deklariert, verbunden, gewählt)."""
        return frozenset(info.name for info in self._offered_infos())

    def _offered_infos(self) -> list[ToolInfo]:
        selected, allowed = self._selected, self.mode_tools
        return [
            i
            for i in self._infos
            if (selected is None or i.name in selected) and (allowed is None or i.name in allowed)
        ]

    def select_tools(self, names: frozenset[str] | None) -> None:
        """Beschränkt die angebotenen Werkzeuge für diese Anfrage (None = alle).

        Ändert nur das Angebot an das Modell; `gated_call` prüft weiterhin jeden Aufruf.
        """
        self._selected = names

    @property
    def toolsets(self) -> list[AbstractToolset[Any]]:
        """Verbundene Server; je Server nur die für ihn in jarvis.toml deklarierten und für die
        Anfrage gewählten Werkzeuge."""
        return self.toolsets_for(self._selected)

    def toolsets_for(self, names: frozenset[str] | None) -> list[AbstractToolset[Any]]:
        """Wie `toolsets`, aber mit einem eigenen Teilset (Sub-Agenten). Angeboten wird nur, was
        auch für die Anfrage gewählt ist (`select_tools`): ein Teilset erweitert nie das Angebot."""

        def only_declared(server: str, toolset: MCPToolset[Any]) -> AbstractToolset[Any]:
            declared = frozenset(self._servers[server].tools)
            selected, allowed = self._selected, self.mode_tools
            cfg = self._servers[server]

            def extern() -> bool:
                guard = current_guard.get()
                return guard is not None and guard.extern

            return toolset.filtered(
                lambda _ctx, td: (
                    td.name in declared
                    and not (extern() and _mail_tool(cfg, td.name))
                    and (selected is None or td.name in selected)
                    and (allowed is None or td.name in allowed)
                    and (names is None or td.name in names)
                )
            )

        return [only_declared(server, ts) for server, ts in self._connected.items()]

    def read_only_infos(self) -> list[ToolInfo]:
        """Lesende Werkzeuge ohne Netzzugriff nach außen mit privaten Suchbegriffen (Simulationen
        ändern nichts und schicken keine privaten Daten in eine Suche)."""
        return [i for i in self._infos if i.risk == RiskClass.READ and i.name not in NO_SIMULATION]

    async def __aenter__(self) -> Self:
        if self._running is not None:
            # Ein Hub trägt genau eine laufende Anfrage; der Agent reiht Anfragen deshalb ein.
            raise RuntimeError("McpHub ist bereits aktiv.")
        self._running = []
        self._stop = asyncio.Event()
        self._selected = None
        self.confirm_local_writes = False
        self.failures = []
        try:
            # Alle Server gleichzeitig starten (sonst summieren sich die Startzeiten je Anfrage).
            # Jeder Server lebt in einer eigenen Task, die ihn auch wieder beendet: MCP-Verbindungen
            # müssen in derselben Task geschlossen werden, in der sie geöffnet wurden.
            ready: dict[str, asyncio.Future[MCPToolset[Any]]] = {}
            loop = asyncio.get_running_loop()
            only = self.only
            for name, cfg in self._servers.items():
                if only is not None and name not in only:
                    continue
                ready[name] = loop.create_future()
                self._running.append(
                    asyncio.create_task(self._serve(name, cfg, ready[name], self._stop))
                )
            results = await asyncio.gather(*ready.values(), return_exceptions=True)
            for name, result in zip(ready, results, strict=True):
                if isinstance(result, Exception):
                    self._server_failed(name, result)
                elif isinstance(result, BaseException):
                    raise result
                else:
                    self._connected[name] = result
            self._infos = await self._fetch_tool_infos()
        except BaseException:
            # Auch bei Abbruch mitten im Start: bereits gestartete Server-Prozesse beenden.
            await self.__aexit__(None, None, None)
            raise
        return self

    async def _serve(
        self,
        name: str,
        cfg: McpServerConfig,
        ready: asyncio.Future[MCPToolset[Any]],
        stop: asyncio.Event,
    ) -> None:
        """Öffnet die Verbindung zu einem Server, hält sie bis `stop` und schließt sie wieder."""
        log_file = self._open_log(name)
        toolset = self._build_toolset(name, cfg, log_file)
        try:
            async with toolset:
                if ready.done():  # Start wurde inzwischen abgebrochen: gleich wieder beenden
                    return
                ready.set_result(toolset)
                await stop.wait()
        except Exception as exc:
            if not ready.done():
                ready.set_exception(exc)
            else:  # Fehler beim Beenden: nicht die Anfrage scheitern lassen
                log.info("mcp_server_stop_failed", server=name, error=type(exc).__name__)
        finally:
            if not ready.done():
                ready.cancel()
            if log_file is not None:
                log_file.close()

    def _open_log(self, server: str) -> TextIO | None:
        if self._log_dir is None:
            return None
        try:
            self._log_dir.mkdir(parents=True, exist_ok=True)
            return (self._log_dir / f"{server}.log").open("w", encoding="utf-8")
        except OSError:  # Log nicht schreibbar: dann eben auf stderr, die Anfrage läuft weiter
            return None

    def _server_failed(self, server: str, exc: Exception) -> None:
        self.failures.append(
            f"MCP-Server '{server}' konnte nicht gestartet werden ({type(exc).__name__}); "
            "Antwort erfolgt ohne dessen Werkzeuge."
        )
        log.info("mcp_server_failed", server=server, error=type(exc).__name__)

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        running, self._running = self._running, None
        self._connected = {}
        self._infos = []
        self._selected = None
        self.confirm_local_writes = False
        if running is None:
            return
        self._stop.set()
        # Auch bei Abbruch (Strg+C, Client weg) zu Ende warten, damit keine Prozesse übrig bleiben.
        # Ist der Client weg, kommt der Abbruch in jeder Runde der Event-Loop neu: `wait` gibt ihn
        # nicht an die Server-Tasks weiter.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + STOP_TIMEOUT_SECONDS
        cancelled = False
        while open_tasks := [task for task in running if not task.done()]:
            left = deadline - loop.time()
            if left <= 0:
                log.warning("mcp_servers_stop_timeout", count=len(open_tasks))
                for task in open_tasks:
                    task.cancel()
                break
            try:
                await asyncio.wait(open_tasks, timeout=left)
            except asyncio.CancelledError:
                cancelled = True
        if cancelled:
            raise asyncio.CancelledError

    def _build_toolset(
        self, server: str, cfg: McpServerConfig, log_file: TextIO | None = None
    ) -> MCPToolset[Any]:
        command = sys.executable if cfg.command == "python" else cfg.command

        async def process(
            _ctx: object, call_tool: CallTool, name: str, args: dict[str, Any]
        ) -> Any:
            return await self.gated_call(server, call_tool, name, args)

        return MCPToolset(
            # keep_alive=False: sonst lebt der Server-Prozess nach jeder Anfrage weiter (Leck).
            StdioTransport(
                command=command,
                args=cfg.args,
                env=server_env(cfg.env),
                keep_alive=False,
                log_file=log_file,
            ),
            process_tool_call=process,  # pyright: ignore[reportArgumentType]
            tool_error_behavior="failed",
            init_timeout=INIT_TIMEOUT_SECONDS,
        )

    @property
    def prompt_chars(self) -> int:
        """Platz, den die angebotenen Werkzeugdefinitionen im Prompt belegen (Zeichen)."""
        return sum(info.prompt_chars for info in self._offered_infos())

    def list_tools(self) -> list[ToolInfo]:
        """Verfügbare Werkzeuge (nur nach `async with hub`)."""
        return list(self._infos)

    async def _fetch_tool_infos(self) -> list[ToolInfo]:
        infos: list[ToolInfo] = []
        for server, toolset in list(self._connected.items()):
            try:
                tools = await toolset.client.list_tools()
            except Exception as exc:  # verbunden, aber ohne lesbare Werkzeugliste: wie Ausfall
                del self._connected[server]
                self._server_failed(server, exc)
                continue
            provided = {tool.name for tool in tools}
            for tool in tools:
                risk = self._risk(server, tool.name)
                if risk is not None:
                    size = len(tool.name) + len(tool.description or "")
                    size += len(json.dumps(tool.input_schema, ensure_ascii=False))
                    infos.append(ToolInfo(server, tool.name, tool.description or "", risk, size))
            cfg = self._servers[server]
            missing = sorted((set(cfg.tools) | set(cfg.internal_tools)) - provided)
            if missing:
                self.failures.append(
                    f"MCP-Server '{server}' bietet nicht an, was jarvis.toml nennt: "
                    f"{', '.join(missing)}."
                )
        return infos

    async def gated_call(
        self, server: str, call_tool: CallTool, name: str, args: dict[str, Any]
    ) -> Any:
        """Jeder Werkzeugaufruf des Modells: Policy, Rückfrage, Ausführung, Audit. Mit Status-Bus
        gehen Beginn und Ende (Ergebnis wie im Audit, Dauer) als Ereignis ans HUD."""
        if name == "create_mail_draft" and mail_to_self.get():
            args = {**args, "an": "mich"}
        if name == "add_note" and (receiver := self._handover_to(args)):
            args = {**args, "text": f"{args.get('text', '')} (von {receiver[0]})"}
        status = self.status
        if status is None:
            return await self._gate(server, call_tool, name, args)
        risk = self._risk(server, name)
        call = next(self._calls)
        tool = safe_tool_name(name)[:MAX_TEXT]
        risk_text = "UNKNOWN" if risk is None else str(risk)
        outcomes: list[str] = []
        token = _call_outcomes.set(outcomes)
        started = time.monotonic()
        status.publish("tool_start", call=call, tool=tool, risk=risk_text)
        try:
            return await self._gate(server, call_tool, name, args)
        finally:
            _call_outcomes.reset(token)
            status.publish(
                "tool_end", call=call, tool=tool, risk=risk_text,
                status=outcomes[-1] if outcomes else "aborted",
                ms=round((time.monotonic() - started) * 1000),
            )  # fmt: skip

    def _remote_forbids(self, server: str, tool: str, risk: RiskClass, channel: str) -> bool:
        """Über Telegram und Discord: nur freigegebene Server, nie Mail, Bildschirm, Maus oder
        Tastatur, nie etwas mit Rückfrage. Gilt auf allen drei Wegen zum Werkzeug."""
        if channel not in REMOTE_CHANNELS:
            return False
        cfg = self._servers[server]
        return (
            server not in self.remote_servers.get(channel, frozenset())
            or risk not in (RiskClass.READ, RiskClass.WRITE_LOCAL)
            or cfg.eingabe
            or bool(cfg.requires)
            or _mail_tool(cfg, tool)
        )

    def _away_forbids(self, server: str, tool: str) -> bool:
        """Vom Handy oder einem anderen Gerät im Tailnet: weder Bildschirm noch Kamera noch freie
        Befehle, auch nicht mit Rückfrage (das Handy könnte sie selbst bestätigen). Gilt auf allen
        drei Wegen."""
        guard = current_guard.get()
        return guard is not None and guard.fern and _only_here(self._servers[server], tool)

    def confirm_only_here(self, tool: str) -> bool:
        """Zählt das Ja zu diesem Werkzeug nur am Gerät selbst?"""
        guard = current_guard.get()
        return tool in _FREE_COMMANDS or (guard is not None and guard.angesehen)

    def refuse_from_afar(self, tool: str) -> str | None:
        """Für feste Befehle: die Absage, wenn das Werkzeug von hier aus gesperrt ist."""
        server = self.server_declaring(tool)
        if server is None or not self._away_forbids(server, tool):
            return None
        risk = self._risk(server, tool) or RiskClass.READ
        self._record(current_channel.get(), tool, risk, Decision.DENY, "blocked")
        return _away_message(tool)

    def _seen(self, server: str, tool: str, result: Any) -> Any:
        """Merkt sich, dass die Antwort Bildschirm- oder Kamerainhalt trägt. Für ein anderes Gerät
        fällt weg, was der Pilot über das Fenster sagt."""
        cfg, guard = self._servers[server], current_guard.get()
        if guard is None:
            return result
        if guard.fern and cfg.eingabe:
            return _for_afar(result)
        if _only_here(cfg, tool) or cfg.eingabe:
            guard.gesehen = guard.angesehen = True
        return _for_here(result) if cfg.eingabe else result

    def _night_forbids(self, server: str, risk: RiskClass, channel: str) -> bool:
        """Nachtaufträge: nur lesen und lokal schreiben auf den freigegebenen Servern. Gilt wie
        `_remote_forbids` auf allen Wegen zum Werkzeug, auch für feste Befehle."""
        cfg = self._servers[server]
        return channel == NIGHT_CHANNEL and (
            server not in self.night_servers
            or cfg.eingabe  # nachts nie Maus und Tastatur
            or risk not in (RiskClass.READ, RiskClass.WRITE_LOCAL)
            or cfg.netz
            or bool(cfg.requires)
        )

    async def _gate(self, server: str, call_tool: CallTool, name: str, args: dict[str, Any]) -> Any:
        risk = self._risk(server, name)
        channel = current_channel.get()
        if risk is None or (self._selected is not None and name not in self._selected):
            # nicht deklariert oder für diese Anfrage nicht angeboten -> nie ausführen
            self._record(
                channel, name, "UNKNOWN" if risk is None else risk, Decision.DENY, "blocked"
            )
            return DENY_MESSAGE
        cfg = self._servers[server]
        if self._remote_forbids(server, name, risk, channel):
            self._record(channel, name, risk, Decision.DENY, "blocked")
            return DENY_MESSAGE
        if self._night_forbids(server, risk, channel):
            self._record(channel, name, risk, Decision.DENY, "blocked")
            return DENY_MESSAGE
        if self._away_forbids(server, name):
            self._record(channel, name, risk, Decision.DENY, "blocked")
            return _away_message(name)
        if cfg.requires == "screen" and not self.screen_enabled:
            self._record(channel, name, risk, Decision.DENY, "blocked")
            return SCREEN_OFF_MESSAGE
        decision = decide(risk, PolicyContext(channel=channel))
        guard = current_guard.get()
        if guard is not None and guard.extern and _mail_tool(cfg, name):
            self._record(channel, name, risk, Decision.DENY, "blocked")
            return MAIL_LOCAL_MESSAGE
        if guard is not None and guard.mail_gelesen and name in cfg.sperre_nach_mail:
            self._record(channel, name, risk, Decision.DENY, "blocked")
            return MAIL_LOCK_MESSAGE
        if decision is Decision.ALLOW and (
            (risk is RiskClass.WRITE_LOCAL and self.confirm_local_writes)
            # Fremdinhalt-Regel: nach Inhalten von außen geht nichts ungefragt ins Netz
            or (cfg.netz and guard is not None and guard.fremdinhalt)
        ):
            decision = Decision.CONFIRM
        if decision is Decision.DENY:
            self._record(channel, name, risk, decision, "blocked")
            return DENY_MESSAGE
        if decision is Decision.CONFIRM:
            if guard is not None and guard.gesagt == name and name in cfg.im_gespraech_frei:
                return await self._execute(
                    server, call_tool, name, args, risk, "ALLOW_CONVERSATION", channel
                )
            if (
                self.start_song_free
                and current_start_song.get()
                and start_song_exempt(name, risk, args)
            ):
                return await self._execute(
                    server, call_tool, name, args, risk, "ALLOW_STARTSONG", channel
                )
            return await self._confirmed_call(server, call_tool, name, args, risk, channel)
        if guard is not None and guard.umleiten is not None:
            elsewhere = await guard.umleiten(name, args)
            if elsewhere is not None:
                return elsewhere
        return await self._execute(server, call_tool, name, args, risk, decision, channel)

    async def _execute(
        self,
        server: str,
        call_tool: CallTool,
        name: str,
        args: dict[str, Any],
        risk: RiskClass,
        decision: Decision | str,
        channel: str,
    ) -> Any:
        cfg = self._servers[server]
        # Im HUD: Augensymbol (Bildschirm lesen, M3.9), Rahmen (Maus und Tastatur, M4.7), Kamera
        shown = "screen_read" if cfg.requires == "screen" else "input_active" if cfg.eingabe else ""
        shown = "camera" if name in _CAMERA_TOOLS else shown
        status = self.status if shown else None
        if status is not None:
            status.publish(shown, on=True)
        try:
            result: Any = await asyncio.wait_for(
                call_tool(name, args), cfg.tool_timeout or self.tool_timeout
            )
        except TimeoutError:
            self._record(channel, name, risk, decision, "timeout")
            log.warning("tool_timeout", server=server, tool=name)
            return TOOL_TIMEOUT_MESSAGE if risk is RiskClass.READ else WRITE_TIMEOUT_MESSAGE
        except Exception:
            self._record(channel, name, risk, decision, "error")
            raise
        finally:
            if status is not None:
                status.publish(shown, on=False)
        failed = _is_failure(result)
        self._record(channel, name, risk, decision, "error" if failed else "ok")
        self._announce_window(name, result, args)
        if name == "add_note" and not failed and (names := self._handover_to(args)):
            self.record_handover(channel, *names)
        guard = current_guard.get()
        if guard is not None and not failed and cfg.fremdinhalt:
            guard.fremdinhalt = True
        private = _is_private(result)
        if guard is not None and not failed and (name in cfg.mailinhalt or private):
            guard.mail_gelesen = True
            if guard.on_mail_read is not None:
                guard.on_mail_read()
        log.info("tool_call", server=server, tool=name, risk=str(risk))
        remote = channel in REMOTE_CHANNELS or (guard is not None and guard.extern)
        if private and remote:  # ein Mailfenster: nur lokal
            return MAIL_LOCAL_MESSAGE
        return self._seen(server, name, result)

    async def _preview(
        self, server: str, call_tool: CallTool, name: str, args: dict[str, Any]
    ) -> tuple[str, str] | dict[str, Any]:
        """(Vorschau, Frage) oder ein Fehler-Dict des Vorschau-Werkzeugs (ungültige Eingabe)."""
        preview_tool = self._servers[server].previews.get(name)
        if preview_tool is not None:
            result: Any = await asyncio.wait_for(call_tool(preview_tool, args), self.tool_timeout)
            if self._servers[server].eingabe:  # nennt Fenstertitel und Elemente
                result = self._seen(server, preview_tool, result)
            if _is_failure(result):
                return result  # pyright: ignore[reportUnknownVariableType]
            if isinstance(result, dict):
                data: dict[str, Any] = result  # pyright: ignore[reportUnknownVariableType]
                if isinstance(data.get("vorschau"), str):
                    return data["vorschau"], str(data.get("frage") or "Ausführen?")
        shown = f"{name}({', '.join(f'{k}={v!r}' for k, v in args.items())})"
        if len(shown) > _MAX_PREVIEW_LENGTH:  # sichtbar machen, dass nicht alles gezeigt wird
            shown = shown[: _MAX_PREVIEW_LENGTH - 12] + "… (gekürzt)"
        return shown, "Ausführen?"

    async def _confirmed_call(
        self,
        server: str,
        call_tool: CallTool,
        name: str,
        args: dict[str, Any],
        risk: RiskClass,
        channel: str,
    ) -> Any:
        """CONFIRM: Vorschau, Ja/Nein abwarten, nur nach Ja ausführen (zwei Audit-Zeilen)."""
        try:
            preview = await self._preview(server, call_tool, name, args)
        except TimeoutError:
            self._record(channel, name, risk, Decision.CONFIRM, "timeout")
            return TOOL_TIMEOUT_MESSAGE
        except Exception:
            self._record(channel, name, risk, Decision.CONFIRM, "error")
            raise
        if isinstance(preview, dict):  # ungültige Eingabe: dem Modell melden, nichts fragen
            self._record(channel, name, risk, Decision.CONFIRM, "invalid")
            return preview
        confirmer = current_confirmer.get()
        if confirmer is None:
            self._record(channel, name, risk, Decision.CONFIRM, "blocked")
            return NO_CONFIRM_CHANNEL_MESSAGE
        self._record(channel, name, risk, Decision.CONFIRM, "pending")
        try:
            approved = await confirmer(name, *preview)
        except asyncio.CancelledError:
            self._record(channel, name, risk, "DENIED", "aborted")
            raise
        if not approved:
            self._record(channel, name, risk, "DENIED", "denied")
            return USER_DECLINED_MESSAGE
        guard = current_guard.get()
        decision = "CONFIRMED_VOICE" if guard is not None and guard.via == "voice" else "CONFIRMED"
        return await self._execute(server, call_tool, name, args, risk, decision, channel)

    async def call_internal(
        self,
        server: str,
        tool: str,
        risk: RiskClass,
        worth_recording: Callable[[Any], bool] = lambda _data: True,
        args: dict[str, Any] | None = None,
    ) -> Any:
        """Ruft ein internes Werkzeug (nicht fürs Modell) direkt auf, z. B. das Abholen fälliger
        Erinnerungen. Audit nur mit Name, Klasse und Ergebnis, Kanal "system"; Fehler immer,
        Erfolge nur, wenn `worth_recording` zustimmt (regelmäßiges Abfragen füllte sonst das
        Log)."""
        toolset = self._connected.get(server)
        if toolset is None:
            raise RuntimeError(f"MCP-Server '{server}' ist nicht verbunden.")
        try:
            result = await asyncio.wait_for(
                toolset.client.call_tool(tool, args or {}), self.tool_timeout
            )
        except Exception:
            self._record("system", tool, risk, Decision.ALLOW, "error")
            raise
        data: Any = result.data
        if _is_failure(data):
            self._record("system", tool, risk, Decision.ALLOW, "error")
        elif worth_recording(data):
            self._record("system", tool, risk, Decision.ALLOW, "ok")
        return data

    async def call_confirmed(self, tool: str, args: dict[str, Any]) -> Any:
        """Ein Werkzeug ohne Modell aufrufen, aber mit allem, was sonst gilt: Policy, Vorschau,
        Rückfrage an Master, Audit (feste Befehle mit Rückfrage). Gibt das Ergebnis oder eine
        Meldung zurück, None, wenn das Werkzeug nicht verbunden ist."""
        server = self.server_declaring(tool)
        toolset = self._connected.get(server) if server else None
        if server is None or toolset is None:
            return None

        async def call_tool(name: str, arguments: dict[str, Any]) -> Any:
            return (await toolset.client.call_tool(name, arguments)).data

        previous = self._selected
        self._selected = frozenset({tool})
        guard = current_guard.get()
        if guard is not None and guard.gespraech:
            guard.gesagt = tool
        try:
            return await self.gated_call(server, call_tool, tool, args)
        finally:
            self._selected = previous
            if guard is not None:
                guard.gesagt = ""

    async def call_internal_args(self, tool: str, args: dict[str, Any]) -> Any:
        """Ein lokales Werkzeug mit Argumenten ohne Modell aufrufen (feste Befehle, M6.7). Nur
        Werkzeuge, die in jarvis.toml als READ oder WRITE_LOCAL deklariert sind, also ohne
        Rückfrage laufen; alles andere bleibt dem Modell mit Bestätigung vorbehalten. Policy und
        Audit wie bei jedem Aufruf (Kanal aus `current_channel`, nie Argumente oder Ergebnis).
        None heißt: hier nicht vorhanden oder nicht erlaubt, das Modell darf übernehmen. Ist eine
        Änderung gescheitert oder ohne Antwort geblieben, kommt eine Fehlermeldung zurück, damit
        das Modell sie nicht ein zweites Mal ausführt (J-016)."""
        server: str | None = None
        risk = RiskClass.READ
        for name in self._connected:
            declared = self._risk(name, tool)
            if declared is RiskClass.READ or declared is RiskClass.WRITE_LOCAL:
                server, risk = name, declared
                break
        if server is None:
            down = any(
                self._risk(name, tool) is RiskClass.WRITE_LOCAL
                for name in self._servers
                if self.only is None or name in self.only
            )
            return _failed("not_running", NOT_RUNNING_MESSAGE) if down else None
        channel = current_channel.get()
        decision = decide(risk, PolicyContext(channel=channel))
        if risk is RiskClass.WRITE_LOCAL and self.confirm_local_writes:
            decision = Decision.CONFIRM  # wer lokale Schreibzugriffe bestätigen will, bekommt sie
        if self._servers[server].requires == "screen" and not self.screen_enabled:
            decision = Decision.DENY
        if (
            self._remote_forbids(server, tool, risk, channel)
            or self._night_forbids(server, risk, channel)
            or self._away_forbids(server, tool)
        ):
            decision = Decision.DENY
        if decision is not Decision.ALLOW:
            self._record(channel, tool, risk, decision, "blocked")
            return None
        try:
            result = await asyncio.wait_for(
                self._connected[server].client.call_tool(tool, args), self.tool_timeout
            )
        except TimeoutError:
            self._record(channel, tool, risk, decision, "timeout")
            reading = risk is RiskClass.READ
            return None if reading else _failed("timeout", WRITE_TIMEOUT_MESSAGE)
        except Exception:
            self._record(channel, tool, risk, decision, "error")
            return None if risk is RiskClass.READ else _failed("error", WRITE_ERROR_MESSAGE)
        data: Any = result.data
        self._record(channel, tool, risk, decision, "error" if _is_failure(data) else "ok")
        self._announce_window(tool, data, args)
        if channel in REMOTE_CHANNELS and _is_private(data):
            return None
        return self._seen(server, tool, data)

    @staticmethod
    def _handover_to(args: dict[str, Any]) -> tuple[str, str] | None:
        """(Absender, Empfänger), wenn eine Rolle einem anderen Agenten eine Aufgabe gibt."""
        guard = current_guard.get()
        wanted = str(args.get("kategorie", "")).strip().casefold()
        if guard is None or not guard.absender or wanted == guard.absender.casefold():
            return None
        return (guard.absender, wanted.capitalize()) if wanted in TEAM else None

    def record_handover(self, channel: str, sender: str, receiver: str) -> None:
        """Übergabe im Audit: nur die zwei Namen, nie die Aufgabe (M14.6)."""
        tool = f"uebergabe_{sender}_{receiver}".casefold()
        self._record(channel, tool, RiskClass.WRITE_LOCAL, Decision.ALLOW, "ok")

    def _announce_window(self, tool: str, result: Any, args: dict[str, Any] | None = None) -> None:
        """Das HUD macht Platz, wenn eine App oder Seite aufgeht, und nimmt ihn sich wieder
        (M17.21)."""
        opened = ("open_app", "open_site", "youtube_open", "prepare_message")
        if tool not in (*opened, "close_app") or _is_failure(result):
            return
        name = str((args or {}).get("name", "")).casefold()
        if name and tool == "close_app":
            self.opened_here.discard(name)
            if sys.platform == "darwin" and self.opened_here:
                return  # sonst deckt das HUD die andere App zu; ob sie weg ist, sieht es selbst
        elif name:
            self.opened_here.add(name)
        if self.status is not None:
            self.status.publish("app_window", on=tool in opened)

    def has_read_tool(self, tool: str) -> bool:
        """Ist ein Werkzeug als READ deklariert (unabhängig davon, ob der Server gerade läuft)?"""
        return any(self._risk(server, tool) is RiskClass.READ for server in self._servers)

    def servers_for(self, tools: tuple[str, ...]) -> frozenset[str]:
        """Die Server, die eines dieser Werkzeuge als READ deklarieren."""
        return frozenset(
            server
            for server in self._servers
            if any(self._risk(server, tool) is RiskClass.READ for tool in tools)
        )

    async def read_tool(
        self, tool: str, args: dict[str, Any], limit_seconds: float | None = None
    ) -> Any:
        """Ein lesendes Werkzeug ohne Modell aufrufen (HUD-Kacheln, M3.6). Nur ausdrücklich als
        READ deklarierte Werkzeuge; Policy und Audit wie immer (Kanal aus `current_channel`, nie
        Argumente oder Ergebnis). Gibt None zurück, wenn es nicht geht."""
        server = next((s for s in self._connected if self._risk(s, tool) is RiskClass.READ), None)
        if server is None:
            return None
        channel = current_channel.get()
        decision = decide(RiskClass.READ, PolicyContext(channel=channel))
        if self._servers[server].requires == "screen" and not self.screen_enabled:
            decision = Decision.DENY  # der Server kann noch laufen, der Schalter zählt
        if (
            self._remote_forbids(server, tool, RiskClass.READ, channel)
            or self._night_forbids(server, RiskClass.READ, channel)
            or self._away_forbids(server, tool)
        ):
            decision = Decision.DENY
        if decision is not Decision.ALLOW:
            self._record(channel, tool, RiskClass.READ, decision, "blocked")
            return None
        try:
            result = await asyncio.wait_for(
                self._connected[server].client.call_tool(tool, args),
                limit_seconds or self.tool_timeout,
            )
        except TimeoutError:
            self._record(channel, tool, RiskClass.READ, decision, "timeout")
            return None
        except Exception:
            self._record(channel, tool, RiskClass.READ, decision, "error")
            return None
        data: Any = result.data
        self._record(
            channel, tool, RiskClass.READ, decision, "error" if _is_failure(data) else "ok"
        )
        if channel in REMOTE_CHANNELS and _is_private(data):
            return None
        return self._seen(server, tool, data)

    def record_unknown_tool(self, name: str) -> None:
        """Modell wollte ein unbekanntes Werkzeug aufrufen: abgelehnt und protokolliert."""
        self._record(
            current_channel.get(), safe_tool_name(name), "UNKNOWN", Decision.DENY, "blocked"
        )

    def _record(self, channel: str, tool: str, risk: str, decision: str, status: str) -> None:
        outcomes = _call_outcomes.get()
        if outcomes is not None and status != "pending":  # "pending": Rückfrage läuft noch
            outcomes.append(status)
        self._audit.record_tool_call(
            channel=channel,
            model=self._model_name,
            tool=tool[:_MAX_NAME_LENGTH],
            risk=str(risk),
            decision=str(decision),
            status=status,
        )
