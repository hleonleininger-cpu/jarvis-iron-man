"""Live-Kacheln fürs HUD (M3.6): System, Termine, Missionen (offene Aufgaben), Fokus.

Systemwerte rechnet der Core selbst (psutil, ohne Werkzeug). Termine und Aufgaben kommen über die
vorhandenen READ-Werkzeuge auf demselben Weg wie Anfragen (Anfrage-Sperre, Hub, Policy, Audit
ohne Inhalte, Not-Aus). Sie werden höchstens alle fünf Minuten neu geholt: so bleibt das Audit
lesbar und iCloud bekommt nicht jede Minute eine Anfrage. Läuft gerade eine Anfrage, liefert der
Dienst den letzten Stand mit Zeitstempel und versucht es beim nächsten Abruf wieder.

Jede Kachel zeigt ehrlich "keine Daten", wenn die Quelle fehlt; nie einen erfundenen Wert.
"""

import asyncio
import time
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psutil
import structlog

from jarvis_core.agent import rollen
from jarvis_core.agent.service import ChatService
from jarvis_core.mcp_hub import current_channel

log = structlog.get_logger("jarvis.tiles")

TZ = ZoneInfo("Europe/Berlin")
TOOL_SECONDS = 300.0  # Termine und Aufgaben höchstens alle fünf Minuten
KEEP_SECONDS = 3600.0  # so lange gilt der letzte gute Stand, wenn eine Quelle ausfällt
RETRY_SECONDS = 60.0  # nach einem Fehler frühestens so bald wieder
CANCEL_RETRY_SECONDS = (
    10.0  # nach Abbruch (eine Anfrage hatte Vorrang): bald, sonst fehlen die Kacheln
)
READ_TIMEOUT = 10.0  # je Werkzeug; eine hängende Quelle hält nichts lange auf
FIRST_WAIT = 5.0  # beim allerersten Laden höchstens so lange warten, danach Zwischenspeicher
NO_END = timedelta(hours=1)  # Termin ohne Ende: so lange gilt er als laufend
MAX_EVENTS = 3
MAX_TASKS = 5
MAX_TEXT = 80
NO_FOCUS = "Noch kein aktives Projekt festgelegt."
NO_CALENDAR = "Kalender nicht eingerichtet."
# Gründe des Kalender-Servers, die keinen Fehler bedeuten, sondern fehlende Einrichtung.
NOT_SET_UP = {"not_configured"}

type Tile = dict[str, Any]


def _none(reason: str) -> Tile:
    return {"ok": False, "grund": reason}


def _short(text: object) -> str:
    value = text if isinstance(text, str) else ""
    return value if len(value) <= MAX_TEXT else value[: MAX_TEXT - 1] + "…"


def _as_dict(value: object) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    mapping: dict[str, Any] = value  # pyright: ignore[reportUnknownVariableType]
    return mapping


def _as_list(value: object) -> list[dict[str, Any]]:
    items: list[object] = value if isinstance(value, list) else []  # pyright: ignore[reportUnknownVariableType]
    return [entry for item in items if (entry := _as_dict(item)) is not None]


def system_tile() -> Tile:
    """CPU- und Speicherlast in Prozent, Akku falls vorhanden, Warnungen (M4.10). Nur Zahlen und
    feste Warntexte. Schwellen und Texte kommen vom Systemmonitor (eine Stelle für beides)."""
    from mcp_servers.system.monitor import read_status  # lokal wie der Embedder im Dienst

    try:
        status = read_status(cpu_interval=None)
    except Exception:  # exotische Systeme: lieber "keine Daten" als gar keine Kacheln
        return _none("Systemwerte nicht lesbar.")
    return {
        "ok": True,
        "cpu": status["cpu"]["last_prozent"],
        "ram": status["ram"]["belegt_prozent"],
        "akku": status["akku"],
        "warnungen": status["warnungen"],
    }


def _start_of(entry: dict[str, Any]) -> datetime | None:
    raw = entry.get("start")
    if not isinstance(raw, str):
        return None
    try:
        if len(raw) == 10:  # ganztägig: JJJJ-MM-TT
            return datetime.combine(date.fromisoformat(raw), datetime.min.time(), TZ)
        value = datetime.fromisoformat(raw)
    except ValueError:
        return None
    return value if value.tzinfo else value.replace(tzinfo=TZ)


def _end_of(entry: dict[str, Any], start: datetime) -> datetime:
    raw = entry.get("ende")
    if isinstance(raw, str):
        try:
            if len(raw) == 10:  # ganztägig: letzter Tag inklusive
                return datetime.combine(date.fromisoformat(raw), datetime.min.time(), TZ) + (
                    timedelta(days=1)
                )
            value = datetime.fromisoformat(raw)
            return value if value.tzinfo else value.replace(tzinfo=TZ)
        except ValueError:
            pass
    return start + NO_END


def event_spans(data: object) -> list[tuple[str, datetime, datetime, bool]]:
    """Alle Termine einer `list_events`-Antwort als (Titel, Beginn, Ende, ganztägig); leer, wenn
    die Quelle fehlt oder nicht lesbar war."""
    result = _as_dict(data)
    if result is None or result.get("ok") is not True:
        return []
    spans: list[tuple[str, datetime, datetime, bool]] = []
    for entry in _as_list(result.get("termine")):
        start = _start_of(entry)
        if start is not None:
            spans.append(
                (
                    _short(entry.get("titel")),
                    start,
                    _end_of(entry, start),
                    entry.get("ganztaegig") is True,
                )
            )
    return spans


def events_tile(data: object, now: datetime) -> Tile:
    """Die nächsten Termine, die noch nicht vorbei sind (laufende zählen mit). Je Tag stehen
    Termine mit Uhrzeit vor ganztägigen: Geburtstage oder Urlaube anderer verdrängen sonst den
    Zahnarzttermin um 15 Uhr."""
    result = _as_dict(data)
    if result is not None and result.get("ok") is False and result.get("grund") in NOT_SET_UP:
        return _none(NO_CALENDAR)
    if result is None or result.get("ok") is not True:
        return _none("Termine konnten nicht gelesen werden.")
    upcoming: list[tuple[datetime, dict[str, Any]]] = []
    for entry in _as_list(result.get("termine")):
        start = _start_of(entry)
        if start is not None and _end_of(entry, start) > now:
            upcoming.append((start, entry))
    upcoming.sort(key=lambda pair: (pair[0].date(), pair[1].get("ganztaegig") is True, pair[0]))
    return {
        "ok": True,
        "eintraege": [
            {
                "titel": _short(entry.get("titel")),
                "start": start.isoformat(),
                "ganztaegig": entry.get("ganztaegig") is True,
                "ort": _short(entry.get("ort")) or None,
            }
            for start, entry in upcoming[:MAX_EVENTS]
        ],
    }


def tasks_tile(data: object) -> Tile:
    """Offene Aufgaben: Einträge mit Fälligkeit, Erinnerung oder Agent (Board). Reine
    Merkzettel (etwa ein Passwort für Gäste) gehören nicht dauerhaft auf den Bildschirm."""
    result = _as_dict(data)
    if result is None or result.get("ok") is not True:
        return _none("Aufgaben konnten nicht gelesen werden.")
    entries = [
        entry
        for entry in _as_list(result.get("eintraege"))
        if isinstance(entry.get("faellig"), str)
        or isinstance(entry.get("erinnern_um"), str)
        or rollen.agent_name(str(entry.get("kategorie", "")))
    ]
    return {
        "ok": True,
        "anzahl": len(entries),
        "eintraege": [
            {
                "text": _short(entry.get("text")),
                "faellig": entry.get("faellig") if isinstance(entry.get("faellig"), str) else None,
                "ueberfaellig": entry.get("ueberfaellig") is True,
                "agent": rollen.agent_name(str(entry.get("kategorie", ""))) or None,
            }
            for entry in entries[:MAX_TASKS]
        ],
    }


def widget_lines(tiles: dict[str, Any], today: date) -> list[str]:
    """Kurzfassung der Kacheln für ein Widget auf dem Home-Bildschirm (M8.6): wenige Zeilen
    Klartext, damit ein Kurzbefehl oder Scriptable sie ohne weiteres Umbauen anzeigen kann."""
    lines: list[str] = []
    events = _as_dict(tiles.get("termine")) or {}
    if events.get("ok"):
        entries = _as_list(events.get("eintraege"))
        if entries:
            first = entries[0]
            start = str(first.get("start") or "")
            clock = (
                "" if first.get("ganztaegig") else f" {start[11:16]}" if len(start) >= 16 else ""
            )
            left = (date.fromisoformat(start[:10]) - today).days if len(start) >= 10 else 0
            day = "" if left <= 0 else " morgen" if left == 1 else f" {start[8:10]}.{start[5:7]}."
            lines.append(f"Termin:{day}{clock} {_short(first.get('titel'))}")
        else:
            lines.append("Keine Termine in den nächsten 7 Tagen.")
    tasks = _as_dict(tiles.get("missionen")) or {}
    if tasks.get("ok"):
        count = tasks.get("anzahl")
        lines.append(f"Offene Aufgaben: {count if isinstance(count, int) else 0}")
        overdue = [e for e in _as_list(tasks.get("eintraege")) if e.get("ueberfaellig")]
        if overdue:
            lines.append(f"Überfällig: {_short(overdue[0].get('text'))}")
    system = _as_dict(tiles.get("system")) or {}
    if system.get("ok"):
        lines.append(f"PC: CPU {system.get('cpu')} %, RAM {system.get('ram')} %")
    return lines or ["Keine Daten."]


class TileService:
    def __init__(
        self,
        service: ChatService,
        clock: Callable[[], float] = time.monotonic,
        now: Callable[[], datetime] = lambda: datetime.now(TZ),
    ) -> None:
        self._service = service
        self._clock = clock
        self._now = now
        self._tools: dict[str, Tile] | None = None
        self._tools_at: float | None = None
        self._good_at: dict[str, float] = {}  # Kachel -> zuletzt wirklich gelesen
        self._stand: str | None = None
        self._loading: asyncio.Task[None] | None = None
        psutil.cpu_percent(interval=None)  # der erste Wert ist immer 0: einmal vorab messen

    async def tiles(self) -> dict[str, Any]:
        due = self._tools_at is None or self._clock() - self._tools_at >= TOOL_SECONDS
        if due and (self._loading is None or self._loading.done()):
            self._loading = asyncio.create_task(self._load())
            self._loading.add_done_callback(self._loaded)
        if self._tools is None and self._loading is not None and not self._loading.done():
            # Nur beim allerersten Mal kurz warten; danach gilt der Zwischenspeicher, während im
            # Hintergrund neu geladen wird. Abbrechen der HTTP-Anfrage stoppt das Laden nicht.
            await asyncio.wait({asyncio.shield(self._loading)}, timeout=FIRST_WAIT)
        tools = self._tools or {
            "termine": _none("Noch nicht geladen."),
            "missionen": _none("Noch nicht geladen."),
        }
        return {
            "stand": self._stand,
            "aktuell": self._tools_at is not None and self._clock() - self._tools_at < TOOL_SECONDS,
            "system": await asyncio.to_thread(system_tile),
            **tools,
            "fokus": _none(NO_FOCUS),
        }

    async def settle(self) -> None:
        """Wartet, bis ein laufendes Nachladen fertig ist (Tests, geordnetes Beenden)."""
        if self._loading is not None and not self._loading.done():
            await asyncio.wait({self._loading})

    async def close(self) -> None:
        """Beim Herunterfahren: laufendes Nachladen abbrechen und seine Server sauber beenden."""
        if self._loading is not None and not self._loading.done():
            self._loading.cancel()
            await asyncio.wait({self._loading})

    def _loaded(self, task: asyncio.Task[None]) -> None:
        """Abgebrochen (eine Anfrage hatte Vorrang, Not-Aus): nicht gleich wieder, aber in 10 s;
        war der neue Stand schon gespeichert, bleibt es bei fünf Minuten. Andere Fehler ins Log,
        nie still verschlucken."""
        fresh = self._tools_at is not None and self._clock() - self._tools_at < RETRY_SECONDS
        if task.cancelled():
            if not fresh:
                self._tools_at = self._clock() - TOOL_SECONDS + CANCEL_RETRY_SECONDS
        elif (error := task.exception()) is not None:
            log.warning("tiles_failed", error=type(error).__name__)
            self._tools_at = self._clock() - TOOL_SECONDS + RETRY_SECONDS

    async def _load(self) -> None:
        hub = self._service.hub
        token = current_channel.set("hud")
        only = hub.servers_for(("list_events", "list_notes"))
        try:
            async with self._service.idle_turn(only) as free:
                if not free:
                    return  # eine Anfrage läuft: alter Stand bleibt, nächster Abruf versucht es
                now = self._now()
                today = now.date()
                tiles: dict[str, Tile] = {}
                if hub.has_read_tool("list_events"):
                    window = f"{today.isoformat()}/{(today + timedelta(days=6)).isoformat()}"
                    data = await hub.read_tool(
                        "list_events", {"zeitraum": window}, limit_seconds=READ_TIMEOUT
                    )
                    tiles["termine"] = events_tile(data, now)
                else:
                    tiles["termine"] = _none(NO_CALENDAR)
                if hub.has_read_tool("list_notes"):
                    notes = await hub.read_tool("list_notes", {}, limit_seconds=READ_TIMEOUT)
                    tiles["missionen"] = tasks_tile(notes)
                else:
                    tiles["missionen"] = _none("Keine Aufgabenliste eingerichtet.")
                # Konnte eine Quelle diesmal nicht gelesen werden, gilt ihr letzter guter Stand.
                old = self._tools or {}
                clock = self._clock()
                for name, tile in tiles.items():
                    if tile.get("ok"):
                        self._good_at[name] = clock
                    elif old.get(name, {}).get("ok") and (
                        clock - self._good_at.get(name, clock) < KEEP_SECONDS
                    ):
                        tiles[name] = old[name]
                self._tools = tiles
                self._tools_at = self._clock()
                self._stand = now.isoformat(timespec="seconds")
        finally:
            current_channel.reset(token)
