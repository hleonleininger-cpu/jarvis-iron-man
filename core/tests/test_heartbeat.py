"""M7.3 Wecken, M7.4 Heartbeat, M7.9 Warnungen, M7.11 Anstupser."""

import platform
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from pydantic import ValidationError
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import build_service
from jarvis_core.agent.heartbeat import (
    TZ,
    Data,
    Finding,
    Heartbeat,
    HeartbeatState,
    collisions,
    deadlines,
    in_quiet_hours,
    nudge,
    weather_warnings,
)
from jarvis_core.agent.routinen import Routine, RoutineScheduler, RoutineState, next_at
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import HeartbeatConfig, McpServerConfig
from jarvis_core.policy import RiskClass

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=TZ)


def span(title: str, start: str, end: str, whole_day: bool = False):
    return (
        title,
        datetime.fromisoformat(start).replace(tzinfo=TZ),
        datetime.fromisoformat(end).replace(tzinfo=TZ),
        whole_day,
    )


def test_quiet_hours_wrap_midnight() -> None:
    assert in_quiet_hours(NOW.replace(hour=23), "22:00", "07:00")
    assert in_quiet_hours(NOW.replace(hour=3), "22:00", "07:00")
    assert not in_quiet_hours(NOW.replace(hour=7), "22:00", "07:00")
    assert not in_quiet_hours(NOW, "22:00", "07:00")
    assert in_quiet_hours(NOW, "09:00", "11:00")


def test_collision_found_once_per_pair() -> None:
    data = Data(
        now=NOW,
        spans=[
            span("Zahnarzt", "2026-12-07T14:00", "2026-12-07T15:00"),
            span("Training", "2026-12-07T14:30", "2026-12-07T16:00"),
            span("Abendessen", "2026-12-07T19:00", "2026-12-07T20:00"),
            span("Geburtstag", "2026-12-07T00:00", "2026-12-08T00:00", True),
        ],
    )
    found = collisions(data)
    assert len(found) == 1
    assert "Zahnarzt (14:00) und Training (14:30)" in found[0].text
    assert found[0].text.startswith("Warnung:")


def test_back_to_back_is_no_collision() -> None:
    data = Data(
        now=NOW,
        spans=[
            span("A", "2026-12-07T14:00", "2026-12-07T15:00"),
            span("B", "2026-12-07T15:00", "2026-12-07T16:00"),
        ],
    )
    assert collisions(data) == []


def test_same_event_in_two_calendars_is_no_collision() -> None:
    twice = [span("Zahnarzt", "2026-12-07T14:00", "2026-12-07T15:00")] * 2
    assert collisions(Data(now=NOW, spans=twice)) == []


TASKS: dict[str, Any] = {
    "ok": True,
    "eintraege": [
        {"id": 1, "text": "Steuer", "faellig": "2026-12-07"},
        {"id": 2, "text": "Bericht", "faellig": "2026-12-04", "ueberfaellig": True},
        {"id": 3, "text": "später", "faellig": "2026-12-20"},
        {"id": 4, "text": "ohne Datum"},
    ],
}


def test_deadlines_today_and_overdue_only() -> None:
    found = deadlines(Data(now=NOW, tasks=TASKS))
    assert [f.key for f in found] == ["frist:1:2026-12-07", "frist:2:2026-12-04"]
    assert "„Steuer“ ist heute fällig" in found[0].text
    assert "war am 04.12. fällig" in found[1].text


def test_weather_warnings() -> None:
    calm = {"ok": True, "zustand": "teilweise bewölkt", "temperatur_c": 8, "wind_kmh": 12}
    assert weather_warnings(Data(now=NOW, weather=calm)) == []
    storm = {**calm, "zustand": "Gewitter"}
    found = weather_warnings(Data(now=NOW, weather=storm, home="Dortmund"))
    assert found[0].text == "Warnung: Wetter in Dortmund: Gewitter."
    assert weather_warnings(Data(now=NOW, weather={**calm, "temperatur_c": -8}))
    assert weather_warnings(Data(now=NOW, weather={**calm, "wind_kmh": 80}))
    assert weather_warnings(Data(now=NOW, weather={"ok": False})) == []


def test_nudge_needs_idle_time_and_pending_tasks() -> None:
    data = Data(now=NOW, tasks=TASKS)
    assert nudge(data, 0, NOW - timedelta(hours=9)) is None  # aus
    assert nudge(data, 4, NOW - timedelta(hours=1)) is None  # zu kurz
    assert nudge(data, 4, None) is None
    found = nudge(data, 4, NOW - timedelta(hours=5))
    assert found is not None and "2 fällige Aufgaben warten seit" in found.text
    assert (
        nudge(Data(now=NOW, tasks={"ok": True, "eintraege": []}), 4, NOW - timedelta(hours=9))
        is None
    )


def test_changing_degrees_or_wind_do_not_warn_again() -> None:
    def key(**weather: Any) -> str:
        return weather_warnings(Data(now=NOW, weather={"ok": True, **weather}))[0].key

    assert key(temperatur_c=-6) == key(temperatur_c=-7)
    assert key(wind_kmh=62) == key(wind_kmh=71)
    assert key(temperatur_c=-6) != key(temperatur_c=33)


class Beat:
    def __init__(self, tmp_path: Path, data: Data | None, **config: Any) -> None:
        self.now = NOW
        self.sent: list[str] = []
        self.listening = True
        self.quiet = False
        self.data = data
        self.state = HeartbeatState(tmp_path / "h.json")
        self.heartbeat = Heartbeat(
            HeartbeatConfig(aktiv=True, **config),
            self.state,
            self.collect,
            self.sent.append,
            lambda: self.listening,
            quiet=lambda: self.quiet,
            now=lambda: self.now,
        )

    async def collect(self) -> Data | None:
        return self.data


@pytest.mark.anyio
async def test_heartbeat_reports_once_and_stays_silent_otherwise(tmp_path: Path) -> None:
    beat = Beat(tmp_path, Data(now=NOW, tasks=TASKS))
    assert await beat.heartbeat.tick() == 2
    assert await beat.heartbeat.tick() == 0  # nichts Neues: still
    assert len(beat.sent) == 2
    again = HeartbeatState(tmp_path / "h.json")  # auch nach Neustart nicht noch einmal
    assert again.seen("frist:1:2026-12-07")
    quiet = Beat(tmp_path / "x", Data(now=NOW))
    assert await quiet.heartbeat.tick() == 0 and quiet.sent == []


@pytest.mark.anyio
async def test_heartbeat_silent_in_quiet_hours_mode_or_without_listener(tmp_path: Path) -> None:
    beat = Beat(tmp_path, Data(now=NOW, tasks=TASKS))
    beat.now = NOW.replace(hour=23)
    assert await beat.heartbeat.tick() == 0
    beat.now = NOW
    beat.quiet = True
    assert await beat.heartbeat.tick() == 0
    beat.quiet, beat.listening = False, False
    assert await beat.heartbeat.tick() == 0
    beat.listening = True
    assert await beat.heartbeat.tick() == 2  # später nachgeholt, nichts ging verloren


@pytest.mark.anyio
async def test_heartbeat_limits_and_switches(tmp_path: Path) -> None:
    many = {
        "ok": True,
        "eintraege": [{"id": n, "text": "x", "faellig": "2026-12-07"} for n in range(5)],
    }
    beat = Beat(tmp_path, Data(now=NOW, tasks=many))
    assert await beat.heartbeat.tick() == 3  # höchstens drei je Takt
    assert await beat.heartbeat.tick() == 2
    off = Beat(tmp_path / "y", Data(now=NOW, tasks=TASKS), fristen=False)
    assert await off.heartbeat.tick() == 0
    busy = Beat(tmp_path / "z", None)
    assert await busy.heartbeat.tick() == 0


@pytest.mark.anyio
async def test_pattern_found_once_a_day_is_not_lost_behind_other_warnings(tmp_path: Path) -> None:
    many = {
        "ok": True,
        "eintraege": [{"id": n, "text": "x", "faellig": "2026-12-07"} for n in range(3)],
    }
    beat = Beat(tmp_path, Data(now=NOW, tasks=many), muster=True)

    def patterns(_now: datetime) -> list[Finding]:
        return [Finding("muster:x", "Mir fällt auf")]

    beat.heartbeat._patterns = patterns  # pyright: ignore[reportPrivateUsage]
    assert await beat.heartbeat.tick() == 3
    assert await beat.heartbeat.tick() == 1
    assert beat.sent[-1] == "Mir fällt auf"


def test_heartbeat_config_is_off_by_default_and_validated() -> None:
    assert Settings().heartbeat.aktiv is False
    with pytest.raises(ValidationError):
        HeartbeatConfig(ruhe_von="25:00")
    with pytest.raises(ValidationError):
        HeartbeatConfig(minuten=1)


# ---------------------------------------------------------------- Wecken (M7.3)
def test_next_at() -> None:
    routine = Routine("m", "morgen", "07:30")
    assert next_at(routine, NOW) == datetime(2026, 12, 8, 7, 30, tzinfo=TZ)
    assert next_at(routine, NOW.replace(hour=6)) == datetime(2026, 12, 7, 7, 30, tzinfo=TZ)


class Waker:
    def __init__(self, tmp_path: Path, routines: list[Routine], now: datetime = NOW) -> None:
        self.now = now
        self.armed: list[datetime] = []
        self.ok = True
        self.scheduler = RoutineScheduler(
            routines,
            RoutineState(tmp_path / "r.json"),
            self.produce,
            lambda routine, text: None,
            lambda: False,
            now=lambda: self.now,
            arm=self.arm,
        )

    async def produce(self, routine: Routine) -> str | None:
        return None

    async def arm(self, when: datetime) -> bool:
        self.armed.append(when)
        return self.ok


@pytest.mark.anyio
async def test_wake_is_armed_once_before_the_routine(tmp_path: Path) -> None:
    waker = Waker(tmp_path, [Routine("m", "morgen", "07:30", wecken=True, vorher=10)])
    await waker.scheduler.tick()
    await waker.scheduler.tick()
    assert waker.armed == [datetime(2026, 12, 8, 7, 20, tzinfo=TZ)]  # nicht doppelt


@pytest.mark.anyio
async def test_wake_only_for_routines_that_ask_for_it(tmp_path: Path) -> None:
    waker = Waker(tmp_path, [Routine("m", "morgen", "07:30")])
    await waker.scheduler.tick()
    assert waker.armed == []


@pytest.mark.anyio
async def test_wake_picks_the_earliest_and_ignores_too_far_or_too_close(tmp_path: Path) -> None:
    routines = [
        Routine("a", "morgen", "09:00", wecken=True),
        Routine("b", "abend", "21:00", wecken=True),
        Routine("c", "woche", "18:00", ("so",), wecken=True),  # erst am Sonntag
    ]
    waker = Waker(tmp_path, routines)
    assert waker.scheduler.wake_target(NOW) == datetime(2026, 12, 7, 20, 50, tzinfo=TZ)
    near = NOW.replace(hour=20, minute=49)  # Weckzeit 20:50 zu nah: nächste ist morgen 8:50
    assert waker.scheduler.wake_target(near) == datetime(2026, 12, 8, 8, 50, tzinfo=TZ)


@pytest.mark.anyio
async def test_wake_failure_retries_not_before_ten_minutes(tmp_path: Path) -> None:
    waker = Waker(tmp_path, [Routine("m", "morgen", "07:30", wecken=True)])
    waker.ok = False
    await waker.scheduler.tick()
    await waker.scheduler.tick()
    assert len(waker.armed) == 1
    waker.now += timedelta(minutes=11)
    waker.ok = True
    await waker.scheduler.tick()
    assert len(waker.armed) == 2
    await waker.scheduler.tick()
    assert len(waker.armed) == 2


def _service(tmp_path: Path, servers: dict[str, McpServerConfig]):
    settings = Settings(
        data_dir=tmp_path / "data", mcp_servers=servers, ollama_base_url="http://127.0.0.1:9/v1"
    )
    return build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "test")


@pytest.mark.anyio
async def test_arm_wake_without_declared_tool_does_nothing(tmp_path: Path) -> None:
    assert await _service(tmp_path, {}).arm_wake(NOW) is False


@pytest.mark.anyio
async def test_arm_wake_calls_set_wake_with_fixed_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    pc = McpServerConfig(
        command="python",
        args=["-m", "mcp_servers.pc"],
        tools={"set_wake": RiskClass.WRITE_REVERSIBLE},
    )
    service = _service(tmp_path, {"pc": pc})
    calls: list[tuple[str, str, RiskClass, dict[str, Any] | None]] = []

    async def fake(
        server: str,
        tool: str,
        risk: RiskClass,
        worth_recording: object = None,
        args: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        calls.append((server, tool, risk, args))
        return {"ok": True}

    monkeypatch.setattr(service.hub, "call_internal", fake)
    # Der Hub startet den echten pc-Server nur als Prozess; hier zählt der Aufruf.
    monkeypatch.setattr(service.hub, "__aenter__", _noop_enter(service.hub), raising=False)
    monkeypatch.setattr(service.hub, "__aexit__", _noop_exit, raising=False)
    assert await service.arm_wake(datetime(2026, 12, 8, 7, 20, tzinfo=TZ)) is True
    assert calls == [
        ("pc", "set_wake", RiskClass.WRITE_REVERSIBLE, {"uhrzeit": "2026-12-08 07:20"})
    ]


def _noop_enter(hub: object):
    async def enter(*_args: object) -> object:
        return hub

    return enter


async def _noop_exit(*_args: object) -> None:
    return None


@pytest.mark.skipif(platform.system() == "Windows", reason="set_wake wirkt nur unter Windows")
@pytest.mark.anyio
async def test_arm_wake_on_linux_reports_failure_without_crashing(tmp_path: Path) -> None:
    pc = McpServerConfig(
        command="python",
        args=["-m", "mcp_servers.pc"],
        tools={"set_wake": RiskClass.WRITE_REVERSIBLE},
    )
    service = _service(tmp_path, {"pc": pc})
    assert await service.arm_wake(NOW + timedelta(days=1)) is False


@pytest.mark.anyio
async def test_interrupted_work_does_not_end_the_loop(tmp_path: Path) -> None:
    import asyncio

    from jarvis_core.agent.routinen import guarded

    async def interrupted() -> None:
        task = asyncio.current_task()
        assert task is not None
        task.cancel()  # wie idle_turn bei einer echten Anfrage
        await asyncio.sleep(1)

    assert await guarded(interrupted()) is False

    async def outer() -> None:
        await guarded(asyncio.sleep(5))

    running = asyncio.create_task(outer())
    await asyncio.sleep(0.05)
    running.cancel()  # Abbruch der Schleife selbst bleibt ein Abbruch
    with pytest.raises(asyncio.CancelledError):
        await running


@pytest.mark.anyio
async def test_wake_exception_does_not_block_routines(tmp_path: Path) -> None:
    delivered: list[str] = []

    async def boom(when: datetime) -> bool:
        raise RuntimeError("pc nicht verbunden")

    async def produce(routine: Routine) -> str | None:
        return "Text"

    routine = Routine("m", "morgen", "10:00", wecken=True)
    scheduler = RoutineScheduler(
        [routine],
        RoutineState(tmp_path / "r.json"),
        produce,
        lambda r, text: delivered.append(text),
        lambda: True,
        now=lambda: NOW,
        arm=boom,
    )
    await scheduler.tick()
    await scheduler.tick()
    assert delivered == ["Text"]  # fällige Routine kommt trotz Fehler beim Wecken


@pytest.mark.anyio
async def test_arm_wake_refuses_other_servers_wrong_class_and_after_emergency_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    other = McpServerConfig(
        command="python", args=["-m", "x"], tools={"set_wake": RiskClass.WRITE_REVERSIBLE}
    )
    assert await _service(tmp_path / "a", {"fremd": other}).arm_wake(NOW) is False
    local = McpServerConfig(command="python", args=["-m", "x"], tools={"set_wake": RiskClass.READ})
    assert await _service(tmp_path / "b", {"pc": local}).arm_wake(NOW) is False
    pc = McpServerConfig(
        command="python", args=["-m", "x"], tools={"set_wake": RiskClass.WRITE_REVERSIBLE}
    )
    stopped = _service(tmp_path / "c", {"pc": pc})
    stopped.emergency_stop()
    assert await stopped.arm_wake(NOW) is False


def test_titles_are_cleaned_and_overdue_keys_are_stable() -> None:
    nasty = {"ok": True, "eintraege": [{"text": "Zeile1\nZeile2\x07", "faellig": "2026-12-01"}]}
    found = deadlines(Data(now=NOW, tasks=nasty))
    assert "\n" not in found[0].text and "\x07" not in found[0].text
    assert found[0].key == "frist:Zeile1 Zeile2:2026-12-01"  # ohne id: Titel statt "None"
    storm = Data(now=NOW, weather={"ok": True, "zustand": "Gewitter\nmit Hagel " + "x" * 200})
    assert "\n" not in weather_warnings(storm)[0].text


def _disziplin(*entries: dict[str, Any]) -> dict[str, Any]:
    return {"ok": True, "hausaufgaben": list(entries)}


def test_homework_fields_under_v_as_the_app_stores_them() -> None:
    from jarvis_core.agent.heartbeat import homework

    entry = {"id": "a1", "v": {"id": "a1", "subject": "Informatik", "title": "Test", "due": "2026-12-07", "done": False}}  # fmt: skip
    finished = {"id": "b2", "v": {"id": "b2", "subject": "Alt", "title": "Fertig", "done": True}}
    deleted = {"id": "c3", "v": None}  # in der App gelöscht
    found = homework(Data(now=NOW, disziplin=_disziplin(entry, finished, deleted)))
    assert [f.key for f in found] == ["hausaufgabe-frist:a1:2026-12-07"]
    assert "Informatik Test" in found[0].text


def test_homework_new_and_due() -> None:
    from jarvis_core.agent.heartbeat import homework

    data = Data(
        now=NOW,
        disziplin=_disziplin(
            {"id": 1, "subject": "Mathe", "title": "Blatt 3", "due": "2026-12-07"},
            {"id": 2, "subject": "Bio", "title": "Zelle"},
            {"id": 3, "subject": "Alt", "title": "Fertig", "done": True},
        ),
    )
    found = homework(data)
    assert [f.key for f in found] == ["hausaufgabe-frist:1:2026-12-07", "hausaufgabe-neu:2"]
    assert "Mathe Blatt 3" in found[0].text and "heute fällig" in found[0].text
    assert homework(Data(now=NOW, disziplin={"ok": False})) == []


@pytest.mark.anyio
async def test_heartbeat_pushes_without_listener(tmp_path: Path) -> None:
    pushed: list[str] = []
    spoken: list[str] = []

    async def collect() -> Data:
        return Data(now=NOW, disziplin=_disziplin({"id": 9, "title": "Lesen"}))

    beat = Heartbeat(
        HeartbeatConfig(aktiv=True),
        HeartbeatState(tmp_path / "hb.json"),
        collect,
        spoken.append,
        lambda: False,
        push=pushed.append,
        now=lambda: NOW,
    )
    assert await beat.tick() == 1
    assert spoken == [] and len(pushed) == 1
    assert await beat.tick() == 0  # nur einmal je Anlass
