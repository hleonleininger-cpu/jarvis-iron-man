"""M7.12 Nachtschicht: Aufträge über Nacht, unbeaufsichtigt, Bericht am Morgen."""

from datetime import datetime
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import befehle, build_service
from jarvis_core.agent.befehle import Befehl, Request
from jarvis_core.agent.nachtschicht import MAX_JOBS, TZ, NightQueue, NightShift
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import NightConfig
from jarvis_core.evals.runner import eval_servers

NIGHT = datetime(2026, 12, 7, 2, 0, tzinfo=TZ)
MORNING = datetime(2026, 12, 7, 7, 30, tzinfo=TZ)


def test_commands_are_parsed() -> None:
    add = befehle.parse_befehl("Nachtschicht: Fasse meine Notizen zusammen")
    assert add == Request(Befehl.NIGHT_ADD, text="Fasse meine Notizen zusammen")
    assert befehle.parse_befehl("/nachtschicht: Wetter prüfen") == Request(
        Befehl.NIGHT_ADD, text="Wetter prüfen"
    )
    assert befehle.parse_befehl("Nachtschicht") == Request(Befehl.NIGHT_LIST)
    assert befehle.parse_befehl("nachtschicht leeren") == Request(Befehl.NIGHT_CLEAR)
    assert befehle.parse_befehl("Nachtbericht") == Request(Befehl.NIGHT_REPORT)
    assert befehle.parse_befehl("Nachtschicht: ") == Request(Befehl.NIGHT_LIST)  # leer = anzeigen
    assert befehle.parse_befehl("Wie war die Nachtschicht gestern?") is None


def test_queue_persists_and_limits(tmp_path: Path) -> None:
    path = tmp_path / "n.json"
    queue = NightQueue(path)
    first = queue.add("Aufgabe   eins\n")
    assert first is not None and first.text == "Aufgabe eins"
    assert NightQueue(path).jobs == [first]
    for n in range(MAX_JOBS - 1):
        assert queue.add(f"x{n}") is not None
    assert queue.add("zu viel") is None
    assert queue.clear() == MAX_JOBS and NightQueue(path).jobs == []
    broken = tmp_path / "kaputt.json"
    broken.write_text("{", encoding="utf-8")
    assert NightQueue(broken).jobs == []


class Shift:
    def __init__(self, tmp_path: Path, now: datetime, outcome: tuple[str, str] | None) -> None:
        self.now = now
        self.outcome = outcome
        self.ran: list[str] = []
        self.sent: list[str] = []
        self.listening = True
        self.queue = NightQueue(tmp_path / "n.json")
        self.shift = NightShift(
            NightConfig(aktiv=True),
            self.queue,
            self.run_job,
            self.sent.append,
            lambda: self.listening,
            now=lambda: self.now,
        )

    async def run_job(self, text: str) -> tuple[str, str] | None:
        self.ran.append(text)
        return self.outcome


@pytest.mark.anyio
async def test_jobs_run_only_at_night_then_report_in_the_morning(tmp_path: Path) -> None:
    h = Shift(tmp_path, MORNING.replace(hour=12), ("ok", "Fertig: 3 Notizen."))
    h.queue.add("Notizen zusammenfassen")
    assert await h.shift.tick() is False and h.ran == []  # tagsüber ruht die Nachtschicht
    h.now = NIGHT
    assert await h.shift.tick() is True
    assert h.ran == ["Notizen zusammenfassen"] and h.queue.jobs == []
    assert await h.shift.tick() is False  # nichts mehr zu tun
    assert h.sent == []  # mitten in der Nacht wird nicht gestört
    h.now = MORNING
    assert await h.shift.tick() is True
    assert h.sent == [
        "Nachtbericht: 1 von 1 Aufträgen erledigt. Alles Weitere mit dem Befehl „Nachtbericht“."
    ]
    assert await h.shift.tick() is False  # nur einmal
    report = h.queue.report_text()
    assert "Notizen zusammenfassen — erledigt" in report and "Fertig: 3 Notizen." in report


@pytest.mark.anyio
async def test_report_waits_for_a_listener_and_busy_jobs_wait(tmp_path: Path) -> None:
    h = Shift(tmp_path, NIGHT, None)  # Rechner belegt: None
    h.queue.add("A")
    assert await h.shift.tick() is False and [j.text for j in h.queue.jobs] == ["A"]
    h.outcome = ("Rückfrage verneint", "")
    await h.shift.tick()
    h.now, h.listening = MORNING, False
    assert await h.shift.tick() is False and h.sent == []
    h.listening = True
    assert await h.shift.tick() is True
    assert "nicht erledigt (Rückfrage verneint)" in h.queue.report_text()


@pytest.mark.anyio
async def test_night_job_denies_confirmations_and_commands_work(tmp_path: Path) -> None:
    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"notes": servers["notes"]},
        ollama_base_url="http://127.0.0.1:9/v1",
    )
    model = TestModel(call_tools=["add_note"], custom_output_text="Erledigt.")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")

    async def reply(text: str) -> str:
        from jarvis_core.agent import TextDelta

        events = [e async for e in service.stream(text, channel="cli")]
        return "".join(e.text for e in events if isinstance(e, TextDelta))

    assert "Vorgemerkt: Notiz anlegen" in await reply("Nachtschicht: Notiz anlegen")
    assert "1 Auftrag vorgemerkt" in await reply("Nachtschicht")
    outcome = await service.night_job("Notiz anlegen")
    assert outcome is not None
    status, answer = outcome
    assert status in ("ok", "Rückfrage verneint") and "Erledigt." in answer
    assert "Nachtschicht geleert" in await reply("nachtschicht leeren")
    assert "Nachtbericht" in await reply("Nachtbericht")


@pytest.mark.anyio
async def test_night_channel_runs_only_allowed_local_tools(tmp_path: Path) -> None:
    """Im Kanal "nacht" laufen nur lesende und lokal schreibende Werkzeuge der erlaubten Server;
    Netz-Server und Schreiben mit Rückfrage werden abgelehnt (nicht erst gefragt)."""
    from jarvis_core.mcp_hub import current_channel
    from jarvis_core.mcp_hub.hub import DENY_MESSAGE
    from jarvis_core.policy import RiskClass

    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"notes": servers["notes"], "weather": servers["weather"]},
        ollama_base_url="http://127.0.0.1:9/v1",
    )
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "test")
    assert service.hub.night_servers == frozenset({"notes", "memory", "projekte"})
    calls: list[str] = []

    async def fake(name: str, _args: dict[str, object]) -> dict[str, object]:
        calls.append(name)
        return {"ok": True}

    hub = service.hub
    token = current_channel.set("nacht")
    try:
        assert await hub._gate("weather", fake, "get_weather", {}) == DENY_MESSAGE  # Netz  # pyright: ignore[reportPrivateUsage]
        assert calls == []
        assert await hub._gate("notes", fake, "list_notes", {}) == {"ok": True}  # erlaubt  # pyright: ignore[reportPrivateUsage]
        assert calls == ["list_notes"]
    finally:
        current_channel.reset(token)
    token = current_channel.set("cli")  # andere Kanäle sind unberührt
    try:
        assert await hub._gate("weather", fake, "get_weather", {}) == {"ok": True}  # pyright: ignore[reportPrivateUsage]
    finally:
        current_channel.reset(token)
    assert settings.mcp_servers["notes"].tools["add_note"] is RiskClass.WRITE_LOCAL


@pytest.mark.anyio
async def test_failed_night_job_is_finished_not_repeated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = Settings(data_dir=tmp_path / "data", ollama_base_url="http://127.0.0.1:9/v1")
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "test")

    def boom(*_args: object, **_kwargs: object) -> object:
        raise RuntimeError("Modell aus")

    monkeypatch.setattr(service, "stream", boom)
    assert await service.night_job("A") == ("Fehler", "")


@pytest.mark.anyio
async def test_voice_cannot_queue_night_jobs(tmp_path: Path) -> None:
    from jarvis_core.agent import TextDelta

    settings = Settings(data_dir=tmp_path / "data", ollama_base_url="http://127.0.0.1:9/v1")
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "test")
    events = [e async for e in service.stream("Nachtschicht: Mail senden", channel="voice")]
    text = "".join(e.text for e in events if isinstance(e, TextDelta))
    assert "nur per Tastatur" in text and service.night.jobs == []


@pytest.mark.anyio
async def test_emergency_stop_halts_the_night_shift_until_morning(tmp_path: Path) -> None:
    h = Shift(tmp_path, NIGHT, ("Not-Aus", ""))
    h.queue.add("A")
    h.queue.add("B")
    assert await h.shift.tick() is True
    h.outcome = ("ok", "x")
    assert await h.shift.tick() is False and h.ran == ["A"]  # B wartet bis zum nächsten Fenster
    h.now = MORNING
    await h.shift.tick()
    h.now = NIGHT
    assert await h.shift.tick() is True and h.ran == ["A", "B"]


@pytest.mark.anyio
@pytest.mark.parametrize(("night", "opened"), [(frozenset[str](), False), ({"pc"}, True)])
async def test_a_fixed_command_at_night_obeys_the_same_limit(
    tmp_path: Path, night: frozenset[str], opened: bool
) -> None:
    """ "Nachtschicht: Öffne Spotify" ging ohne Modell an der Grenze für die Nacht vorbei."""
    from jarvis_core.config.settings import McpServerConfig
    from jarvis_core.mcp_hub import current_channel
    from jarvis_core.policy import RiskClass

    pc = McpServerConfig(
        command="python",
        args=[str(Path(__file__).parent / "fake_mcp_server.py")],
        tools={"open_app": RiskClass.WRITE_LOCAL, "app_usage": RiskClass.READ},
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"pc": pc})
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "test")
    hub = service.hub
    hub.night_servers = frozenset(night)
    async with hub:
        token = current_channel.set("nacht")
        try:
            done = await hub.call_internal_args("open_app", {"name": "Spotify"})
            read = await hub.read_tool("app_usage", {})
        finally:
            current_channel.reset(token)
        assert (done is not None, read is not None) == (opened, opened)
        assert await hub.call_internal_args("open_app", {"name": "Spotify"}) is not None


@pytest.mark.anyio
async def test_the_screen_switch_also_counts_for_fixed_commands(tmp_path: Path) -> None:
    from jarvis_core.config.settings import McpServerConfig
    from jarvis_core.policy import RiskClass

    screen = McpServerConfig(
        command="python",
        args=[str(Path(__file__).parent / "fake_mcp_server.py")],
        tools={"app_usage": RiskClass.READ},
        requires="screen",
    )
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"screen": screen})
    hub = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "test").hub
    async with hub:
        assert await hub.call_internal_args("app_usage", {}) is None
        hub.screen_enabled = True
        assert await hub.call_internal_args("app_usage", {}) is not None
