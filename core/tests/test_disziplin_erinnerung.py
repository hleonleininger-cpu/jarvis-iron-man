"""Disziplin-App und JARVIS sind eins (ADR-059): "Status" nennt das Offene, der Heartbeat erinnert
gesprochen daran. Die App bleibt die einzige Datenquelle."""

import asyncio
from collections.abc import AsyncGenerator
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, cast

import httpx2
import pytest
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ChatService, ReminderWatcher, befehle, build_service
from jarvis_core.agent.heartbeat import TZ, Data, DisciplineSite, Heartbeat, HeartbeatState
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import HeartbeatConfig, McpServerConfig
from jarvis_core.policy import RiskClass
from jarvis_voice.core_client import HttpCoreClient
from jarvis_voice.session import spoken_reminder

NOW = datetime(2026, 12, 28, 10, 0, tzinfo=TZ)


def _goals(**kw: Any) -> dict[str, Any]:
    values: dict[str, Any] = {
        "lernen_min": 10,
        "lernen_ziel_min": 45,
        "wasser_ml": 1200,
        "wasser_ziel_ml": 3000,
        "sport_erledigt": True,
        "lesen_erledigt": True,
        "alle_erreicht": False,
    }
    return {"ok": True, "bereich": "ziele", "daten": {**values, **kw}}


DONE = _goals(lernen_min=45, wasser_ml=3000, alle_erreicht=True)


def _school(*entries: dict[str, Any], evening: bool | None = None) -> dict[str, Any]:
    daylog = None if evening is None else {"v": {"evening": {"done": evening}}}
    return {"ok": True, "tageslog": daylog, "hausaufgaben": list(entries)}


HOMEWORK = (
    {"id": "a", "v": {"subject": "Mathe", "title": "Seite 12", "due": "2026-12-30"}},
    {"id": "b", "subject": "Deutsch", "title": "Aufsatz\nschreiben", "due": "2026-12-29"},
    {"id": "c", "v": {"title": "fertig", "done": True}},
    {"id": "d", "v": None},
)


def _remind(goals: object, school: object, now: datetime = NOW) -> str | None:
    return befehle.discipline_reminder(goals, school, now, "Master")


def test_reminder_names_what_is_open() -> None:
    assert _remind(_goals(), _school(evening=False)) == (
        "Master, du musst noch Wasser trinken (1,2 von 3 Liter) und Lernen ist offen "
        "(10 von 45 Minuten)."
    )


def test_reminder_lists_sport_reading_and_homework() -> None:
    text = _remind(_goals(sport_erledigt=False, lesen_erledigt=False), _school(*HOMEWORK))
    assert text == (
        "Master, du musst noch Wasser trinken (1,2 von 3 Liter), Lernen ist offen "
        "(10 von 45 Minuten), Sport ist offen und Lesen ist offen. "
        "Offene Hausaufgaben: Deutsch Aufsatz schreiben; Mathe Seite 12."
    )
    assert _remind(DONE, _school(HOMEWORK[0])) == "Master, offene Hausaufgaben: Mathe Seite 12."


def test_reminder_is_silent_when_done_or_unreadable() -> None:
    assert _remind(DONE, _school(HOMEWORK[2], HOMEWORK[3])) is None
    for goals in (None, {}, {"ok": False, "fehler": "nicht erreichbar"}, {"ok": True}):
        assert _remind(goals, _school(*HOMEWORK)) is None


def test_evening_check_only_from_19() -> None:
    school = _school(evening=False)
    assert _remind(DONE, school, NOW.replace(hour=18, minute=59)) is None
    evening = NOW.replace(hour=19)
    assert _remind(DONE, school, evening) == "Master, der Abendcheck fehlt noch."
    assert _remind(DONE, _school(), evening) == "Master, der Abendcheck fehlt noch."
    assert _remind(DONE, _school(evening=True), evening) is None


def test_status_line() -> None:
    line = befehle.discipline_line(_goals(sport_erledigt=False), _school(HOMEWORK[0]), NOW)
    assert line == (
        "Wasser 1,2 von 3 Liter; Lernen 10 von 45 Minuten; Sport; Hausaufgaben: Mathe Seite 12"
    )
    assert befehle.discipline_line(DONE, _school(), NOW) == "alles erledigt"
    missing = "Die Disziplin-App ist nicht eingerichtet (jarvis secrets set disziplin)."
    assert befehle.discipline_line({"ok": False, "fehler": missing}, {}, NOW) == missing
    assert befehle.discipline_line({}, {}, NOW) == "Die Disziplin-App konnte ich nicht lesen."
    # Ohne Hausaufgabenliste nie "alles erledigt" behaupten.
    assert befehle.discipline_line(DONE, {}, NOW) == "Hausaufgaben nicht lesbar"


def test_homework_titles_are_capped() -> None:
    many = [{"id": str(n), "title": f"Blatt {n} " + "x" * 200} for n in range(5)]
    text = _remind(DONE, _school(*many))
    assert text is not None and "und 2 weitere" in text and len(text) < 260


def _service(tmp_path: Path, servers: bool = True, **config: Any) -> ChatService:
    server = McpServerConfig(
        command="python",
        args=["-m", "mcp_servers.disziplin"],
        tools={"disziplin_heute": RiskClass.READ, "disziplin_lesen": RiskClass.READ},
    )
    settings = Settings(
        data_dir=tmp_path, mcp_servers={"disziplin": server} if servers else {}, **config
    )
    model = TestModel(call_tools=[], custom_output_text="Modell")
    return build_service(settings, AuditLog(settings.audit_db_path), model, "test")


def _fake_app(
    service: ChatService, monkeypatch: pytest.MonkeyPatch, goals: dict[str, Any]
) -> list[tuple[str, dict[str, Any]]]:
    calls: list[tuple[str, dict[str, Any]]] = []

    async def read(tool: str, args: dict[str, Any], *_rest: object) -> Any:
        calls.append((tool, args))
        return {"disziplin_lesen": goals, "disziplin_heute": _school()}.get(tool)

    monkeypatch.setattr(service.hub, "read_tool", read)
    return calls


@pytest.mark.anyio
async def test_status_command_reads_the_app(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path)
    service.hub.only = frozenset()
    calls = _fake_app(service, monkeypatch, _goals())
    data = await service._befehl_data(befehle.Request(befehle.Befehl.STATUS))  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    assert ("disziplin_lesen", {"bereich": "ziele"}) in calls
    assert "- Disziplin-App: Wasser 1,2 von 3 Liter; Lernen" in befehle.status_text(data)
    calls.clear()
    await service._befehl_data(befehle.Request(befehle.Befehl.NOW))  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    assert not [c for c in calls if c[0].startswith("disziplin")]


@pytest.mark.anyio
async def test_status_without_the_server_stays_as_before(tmp_path: Path) -> None:
    service = _service(tmp_path, servers=False)
    data = await service._befehl_data(befehle.Request(befehle.Befehl.STATUS))  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    assert "Disziplin" not in befehle.status_text(data)


@pytest.mark.anyio
async def test_heartbeat_data_reads_goals_only_when_asked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path)
    calls = _fake_app(service, monkeypatch, _goals())
    data = await service.heartbeat_data(False)
    assert data is not None and data.ziele is None
    assert not [c for c in calls if c[0] == "disziplin_lesen"]
    data = await service.heartbeat_data(False, goals=True)
    assert data is not None and data.ziele == _goals()


class Beat:
    def __init__(self, tmp_path: Path, **config: Any) -> None:
        self.now = NOW
        self.voice = True
        self.quiet = False
        self.goals: dict[str, Any] | None = _goals()
        self.school: dict[str, Any] = _school()
        self.sent: list[str] = []
        self.spoken: list[str] = []
        self.pushed: list[str] = []
        self.collected = 0
        self.shown = 0
        self.path = tmp_path / "h.json"
        self.heartbeat = Heartbeat(
            HeartbeatConfig(aktiv=True, **config),
            HeartbeatState(self.path),
            self.collect,
            self.sent.append,
            lambda: self.voice,
            quiet=lambda: self.quiet,
            now=lambda: self.now,
            push=self.pushed.append,
            speak=self.spoken.append,
            voice=lambda: self.voice,
            show=self.show,
        )

    async def show(self) -> None:
        self.shown += 1

    async def collect(self) -> Data:
        self.collected += 1
        return Data(now=self.now, ziele=self.goals, disziplin=self.school)

    async def at(self, hours: float) -> int:
        self.now = NOW + timedelta(hours=hours)
        return await self.heartbeat.tick()


@pytest.mark.anyio
async def test_reminds_every_two_hours_only_by_voice(tmp_path: Path) -> None:
    beat = Beat(tmp_path, disziplin_stunden=2)
    assert await beat.at(0) == 1
    assert await beat.at(1.75) == 0
    beat.goals = _goals(wasser_ml=2000)  # neue Werte: live gelesen
    assert await beat.at(2) == 1
    assert "2 von 3 Liter" in beat.spoken[1]
    assert len(beat.spoken) == 2 and beat.sent == [] and beat.pushed == []
    saved = beat.path.read_text(encoding="utf-8")
    assert "Wasser" not in saved and "Liter" not in saved  # nur Schlüssel und Zeit


@pytest.mark.anyio
async def test_interval_survives_a_restart(tmp_path: Path) -> None:
    assert await Beat(tmp_path, disziplin_stunden=2).at(0) == 1
    assert await Beat(tmp_path, disziplin_stunden=2).at(1) == 0


@pytest.mark.anyio
async def test_nothing_is_saved_up_without_listener_or_when_quiet(tmp_path: Path) -> None:
    beat = Beat(tmp_path, disziplin_stunden=2)
    beat.voice = False
    assert await beat.at(0) == 0
    beat.voice = True
    assert await beat.at(12) == 0  # 22 Uhr: Ruhezeit
    assert await beat.at(20.75) == 0  # 06:45
    beat.quiet = True
    assert await beat.at(21) == 0
    beat.quiet = False
    assert await beat.at(21) == 1  # 07:00: genau eine, nichts nachgeholt
    assert await beat.at(21.25) == 0


@pytest.mark.anyio
async def test_done_or_unreachable_app_is_silent_and_checked_again(tmp_path: Path) -> None:
    beat = Beat(tmp_path, disziplin_stunden=2)
    for goals in (DONE, {"ok": False, "fehler": "nicht erreichbar"}, None):
        beat.goals = goals
        assert await beat.at(0) == 0
    beat.goals = _goals()
    assert await beat.at(0.25) == 1


@pytest.mark.anyio
async def test_off_by_default(tmp_path: Path) -> None:
    assert HeartbeatConfig().disziplin_stunden == 0
    beat = Beat(tmp_path)
    assert await beat.at(0) == 0 and beat.spoken == []
    for bad in (-1, 25):
        with pytest.raises(ValidationError):
            HeartbeatConfig(disziplin_stunden=bad)


def test_watcher_speaks_only_to_voice_clients(tmp_path: Path) -> None:
    watcher = ReminderWatcher({}, AuditLog(tmp_path / "a.sqlite3"))
    with watcher.listen() as screen:
        watcher.touch_remote()  # iPhone-Kurzbefehl
        assert watcher.listening and not watcher.voice_listening
        with watcher.listen(spoken=True) as voice:
            assert watcher.voice_listening
            watcher.speak("Master, Sport ist offen.")
            assert voice.get_nowait().text == "Master, Sport ist offen."
        assert not watcher.voice_listening
        assert screen.empty()
    assert watcher.recent(0) == (0, [])  # nichts fürs Handy


def test_voice_client_says_the_reminder_without_prefix() -> None:
    assert spoken_reminder("Master, Sport ist offen.") == "Master, Sport ist offen."


@pytest.mark.anyio
async def test_voice_client_identifies_itself(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[str] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request.url.query.decode())
        return httpx2.Response(200, text='event: reminder\ndata: {"text": "Hallo"}\n\n')

    client = HttpCoreClient("http://127.0.0.1")
    client._http = httpx2.AsyncClient(  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
        transport=httpx2.MockTransport(handler), base_url="http://127.0.0.1"
    )
    stream = cast(AsyncGenerator[str], client.reminders())
    assert await anext(stream) == "Hallo"
    await stream.aclose()
    await client.aclose()
    assert len(seen) == 1 and seen[0].startswith("stimme=true&kennung=")


@pytest.mark.anyio
@pytest.mark.parametrize(("query", "heard"), [(b"stimme=true", True), (b"", False)])
async def test_server_reminds_a_connected_voice_client(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, query: bytes, heard: bool
) -> None:
    """Echter Server: /v1/events, Heartbeat und Wächter zusammen, die App ist nachgestellt."""
    server = McpServerConfig(
        command="python",
        args=["-m", "mcp_servers.disziplin"],
        tools={"disziplin_heute": RiskClass.READ, "disziplin_lesen": RiskClass.READ},
    )
    settings = Settings(
        data_dir=tmp_path,
        mcp_servers={"disziplin": server},
        heartbeat=HeartbeatConfig(
            aktiv=True, disziplin_stunden=2, ruhe_von="00:00", ruhe_bis="00:00"
        ),
    )
    app = create_app(settings, TestModel(), "test", keepalive_seconds=0.1)
    _fake_app(app.state.service, monkeypatch, _goals())

    body: list[bytes] = []
    connected, done = asyncio.Event(), asyncio.Event()

    async def receive() -> dict[str, Any]:
        await done.wait()
        return {"type": "http.disconnect"}

    async def send(message: Any) -> None:
        body.append(message.get("body", b""))
        if b"event: snapshot" in body[-1]:
            connected.set()

    scope = {
        "type": "http", "method": "GET", "path": "/v1/events", "raw_path": b"/v1/events",
        "query_string": query, "headers": [(b"host", b"127.0.0.1")], "scheme": "http",
        "client": ("127.0.0.1", 50000), "server": ("127.0.0.1", 80),
        "asgi": {"version": "3.0", "spec_version": "2.4"}, "http_version": "1.1",
        "root_path": "",
    }  # fmt: skip
    stream = asyncio.create_task(app(scope, receive, send))
    try:
        await asyncio.wait_for(connected.wait(), 5)
        assert await app.state.heartbeat.tick() == int(heard)
        await asyncio.sleep(0.3)
    finally:
        done.set()
        stream.cancel()
        await asyncio.gather(stream, return_exceptions=True)
    assert (b"Wasser trinken" in b"".join(body)) is heard


@pytest.mark.anyio
async def test_no_second_homework_notice_while_the_reminder_is_on(tmp_path: Path) -> None:
    """Master hörte Hausaufgaben sonst doppelt: als alten Hinweis und in der Erinnerung."""
    entry = {"id": "h1", "v": {"subject": "Mathe", "title": "Blatt", "due": "2020-01-01"}}
    with_reminder = Beat(tmp_path / "an", disziplin_stunden=2)
    with_reminder.school = _school(entry)
    await with_reminder.at(0)
    assert with_reminder.sent == [] and len(with_reminder.spoken) == 1

    without = Beat(tmp_path / "aus")
    without.school = _school(entry)
    await without.at(0)
    assert any("Mathe Blatt" in text for text in without.sent)


# Die Seite der App geht am Rechner mit auf (Masters Wunsch vom 29.12.2026), Vorgabe aus.


def test_site_opens_rarely_and_never_at_night() -> None:
    now = [NOW]
    assert not DisciplineSite(HeartbeatConfig(), lambda: now[0]).claim()  # Vorgabe aus
    site = DisciplineSite(HeartbeatConfig(disziplin_seite="Disziplin"), lambda: now[0])
    assert site.claim()
    assert not site.claim()  # gerade erst geöffnet: kein zweiter Tab
    for hours in (2, 4, 6):  # jede Erinnerung (alle 2 Stunden) öffnet
        now[0] = NOW + timedelta(hours=hours)
        assert site.claim()
    now[0] = NOW.replace(hour=23)
    assert not site.claim()


@pytest.mark.anyio
async def test_reminder_shows_the_site_only_when_it_was_spoken(tmp_path: Path) -> None:
    beat = Beat(tmp_path, disziplin_stunden=2)
    beat.goals = DONE
    assert await beat.at(0) == 0 and beat.shown == 0
    beat.goals = _goals()
    assert await beat.at(0.25) == 1 and beat.shown == 1


def _opened(service: ChatService, monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, Any]]:
    opened: list[tuple[str, Any]] = []

    async def call(tool: str, args: dict[str, Any]) -> Any:
        opened.append((tool, args))
        return {"ok": True}

    monkeypatch.setattr(service.hub, "call_internal_args", call)
    return opened


def _site_service(tmp_path: Path) -> ChatService:
    # ganztägig wach, damit der Test zu jeder Uhrzeit läuft
    config = HeartbeatConfig(disziplin_seite="Disziplin", ruhe_von="00:00", ruhe_bis="00:00")
    return _service(tmp_path, heartbeat=config)


async def _ask(service: ChatService, text: str, channel: str = "voice", local: bool = True) -> str:
    said = ""
    async for event in service.stream(text, channel=channel, local=local):
        said += getattr(event, "text", "")
    return said


@pytest.mark.anyio
async def test_status_opens_the_site_once(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    service = _site_service(tmp_path)
    _fake_app(service, monkeypatch, _goals())
    opened = _opened(service, monkeypatch)
    assert "Wasser" in await _ask(service, "Status")
    await _ask(service, "Status")
    assert opened == [("open_site", {"name": "Disziplin"})]


@pytest.mark.anyio
async def test_status_opens_nothing_from_afar_or_after_the_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _site_service(tmp_path)
    _fake_app(service, monkeypatch, _goals())
    opened = _opened(service, monkeypatch)
    await _ask(service, "Status", channel="telegram", local=False)
    await _ask(service, "Status", channel="api", local=False)  # iPhone
    service.emergency_stop("api")
    await _ask(service, "Status")
    await service.show_discipline()
    assert opened == []


@pytest.mark.anyio
async def test_every_reminder_opens_the_site(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _site_service(tmp_path)
    opened = _opened(service, monkeypatch)
    now = [NOW]
    monkeypatch.setattr(service._discipline_site, "_now", lambda: now[0])  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    for hours in (0, 2, 4):
        now[0] = NOW + timedelta(hours=hours)
        await service.show_discipline()
    assert opened == [("open_site", {"name": "Disziplin"})] * 3


@pytest.mark.anyio
async def test_status_opens_nothing_by_default(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path)
    _fake_app(service, monkeypatch, _goals())
    opened = _opened(service, monkeypatch)
    assert "Wasser" in await _ask(service, "Status")
    assert opened == []
