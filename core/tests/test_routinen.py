"""Geplante Routinen (M7.1, M7.2, M7.5 bis M7.7): Fälligkeit, Nachholen, Zustellung, Texte."""

from datetime import datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from jarvis_core.agent import befehle
from jarvis_core.agent.routinen import (
    TZ,
    Routine,
    RoutineScheduler,
    RoutineState,
    due_at,
)
from jarvis_core.config import Settings


def at(text: str) -> datetime:
    return datetime.fromisoformat(text).replace(tzinfo=TZ)


MORGEN = Routine("morgen", "morgen", "07:00")


def test_not_due_before_time() -> None:
    assert due_at(MORGEN, at("2026-12-07T06:59"), None) is None


def test_due_at_time_and_only_once() -> None:
    now = at("2026-12-07T07:00")
    assert due_at(MORGEN, now, None) == now
    assert due_at(MORGEN, at("2026-12-07T07:05"), now) is None


def test_missed_run_is_caught_up_within_window() -> None:
    # Rechner war um 7 Uhr aus, startet um 10 Uhr: Briefing kommt noch.
    assert due_at(MORGEN, at("2026-12-07T10:00"), at("2026-12-06T07:00")) == at("2026-12-07T07:00")
    # Nach 20 Uhr ist der Morgen vorbei.
    assert due_at(MORGEN, at("2026-12-07T20:00"), at("2026-12-06T07:00")) is None


def test_weekdays_and_defaults() -> None:
    montag = Routine("m", "morgen", "07:00", ("mo",))
    assert due_at(montag, at("2026-12-07T08:00"), None) is not None  # Montag
    assert due_at(montag, at("2026-12-08T08:00"), None) is None  # Dienstag
    woche = Routine("w", "woche", "18:00")
    assert due_at(woche, at("2026-12-06T18:30"), None) is not None  # Sonntag
    assert due_at(woche, at("2026-12-05T18:30"), None) is None  # Samstag


def test_month_and_year_run_on_first_day() -> None:
    monat = Routine("mo", "monat", "09:00")
    assert due_at(monat, at("2027-01-01T09:10"), None) is not None
    assert due_at(monat, at("2027-01-02T09:10"), None) is not None  # noch im 48-h-Fenster
    assert due_at(monat, at("2027-01-04T09:10"), None) is None
    jahr = Routine("j", "jahr", "10:00")
    assert due_at(jahr, at("2027-01-01T10:00"), None) is not None
    assert due_at(jahr, at("2027-03-01T10:00"), None) is None


def test_state_roundtrip_and_broken_file(tmp_path: Path) -> None:
    path = tmp_path / "routinen.json"
    state = RoutineState(path)
    assert state.last("a") is None
    state.mark("a", at("2026-12-07T07:00"))
    assert RoutineState(path).last("a") == at("2026-12-07T07:00")
    path.write_text("kaputt", encoding="utf-8")
    assert RoutineState(path).last("a") is None


class Harness:
    def __init__(self, tmp_path: Path, now: str, listening: bool = True, quiet: bool = False):
        self.now = at(now)
        self.delivered: list[tuple[str, str]] = []
        self.texts: list[str | None] = ["Text"]
        self.listening = listening
        self.quiet = quiet
        self.state = RoutineState(tmp_path / "r.json")
        self.scheduler = RoutineScheduler(
            [MORGEN],
            self.state,
            self.produce,
            lambda routine, text: self.delivered.append((routine.name, text)),
            lambda: self.listening,
            quiet=lambda: self.quiet,
            now=lambda: self.now,
        )

    async def produce(self, routine: Routine) -> str | None:
        return self.texts.pop(0) if self.texts else None


@pytest.mark.anyio
async def test_tick_delivers_once(tmp_path: Path) -> None:
    h = Harness(tmp_path, "2026-12-07T07:00")
    await h.scheduler.tick()
    await h.scheduler.tick()
    assert h.delivered == [("morgen", "Text")]
    assert h.state.last("morgen") == h.now


@pytest.mark.anyio
async def test_no_listener_or_quiet_keeps_run_open(tmp_path: Path) -> None:
    h = Harness(tmp_path, "2026-12-07T07:00", listening=False)
    await h.scheduler.tick()
    assert h.delivered == []
    h.listening, h.quiet = True, True
    await h.scheduler.tick()
    assert h.delivered == []
    h.quiet = False
    await h.scheduler.tick()  # nachgeholt
    assert len(h.delivered) == 1


@pytest.mark.anyio
async def test_busy_source_retries(tmp_path: Path) -> None:
    h = Harness(tmp_path, "2026-12-07T07:00")
    h.texts = [None, "Text"]
    await h.scheduler.tick()
    assert h.delivered == []
    await h.scheduler.tick()
    assert h.delivered == [("morgen", "Text")]


@pytest.mark.anyio
async def test_a_failing_routine_does_not_block_the_others(tmp_path: Path) -> None:
    delivered: list[str] = []

    async def produce(routine: Routine) -> str | None:
        if routine.name == "kaputt":
            raise RuntimeError("Quelle kaputt")
        return "Guten Morgen"

    scheduler = RoutineScheduler(
        [Routine("kaputt", "morgen", "07:00"), Routine("heil", "morgen", "07:00")],
        RoutineState(tmp_path / "r.json"),
        produce,
        lambda routine, _text: delivered.append(routine.name),
        lambda: True,
        now=lambda: at("2026-12-07 07:01"),
    )
    await scheduler.tick()
    assert delivered == ["heil"]


def data(**kw: object) -> befehle.Data:
    return befehle.Data(now=at("2026-12-07T21:00"), **kw)  # type: ignore[arg-type]


def test_evening_text() -> None:
    text = befehle.evening_text(
        data(
            events=[
                {"titel": "Training", "start": "2026-12-08T18:00:00+01:00", "ganztaegig": False}
            ],
            tasks={"ok": True, "eintraege": [{"ueberfaellig": True}, {}]},
        )
    )
    assert text.startswith("Abendrückblick:")
    assert "2 offene Aufgaben, davon 1 überfällig" in text
    assert "Morgen 1 Termin, zuerst Training" in text


def test_evening_text_without_data_is_honest() -> None:
    text = befehle.evening_text(data())
    assert "Aufgaben: keine Daten" in text
    assert "keine Termindaten" in text


def test_period_text() -> None:
    text = befehle.period_text(data(events=[], tasks={"ok": True, "eintraege": []}), "monat")
    assert text.startswith("Monatsrückblick:")
    assert "0 Termine" in text
    assert "0 offene Aufgaben" in text


def test_config_validates_routines() -> None:
    ok = Settings(routinen=[{"name": "a", "art": "morgen", "zeit": "07:00", "tage": ["mo"]}])  # type: ignore[list-item]
    assert ok.routinen[0].zeit == "07:00"
    for bad in (
        {"name": "a", "art": "morgen", "zeit": "7:00"},
        {"name": "a", "art": "unbekannt", "zeit": "07:00"},
        {"name": "a", "art": "morgen", "zeit": "07:00", "tage": ["xx"]},
    ):
        with pytest.raises(ValidationError):
            Settings(routinen=[bad])  # type: ignore[list-item]
    twice = {"name": "a", "art": "morgen", "zeit": "07:00"}
    with pytest.raises(ValidationError):
        Settings(routinen=[twice, twice])  # type: ignore[list-item]


@pytest.mark.anyio
async def test_service_builds_routine_texts_without_model(tmp_path: Path) -> None:
    from pydantic_ai.models.test import TestModel

    from jarvis_core.agent import build_service
    from jarvis_core.audit import AuditLog
    from jarvis_core.evals.runner import eval_servers

    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"notes": servers["notes"], "system": servers["system"]},
        ollama_base_url="http://127.0.0.1:9/v1",
        anrede="Master",
    )
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "test")
    morning = await service.routine_text("morgen")
    assert morning is not None and morning.startswith("Guten Morgen, Master. ")
    evening = await service.routine_text("abend")
    assert evening is not None and "Abendrückblick: 0 offene Aufgaben." in evening
    week = await service.routine_text("woche")
    assert week is not None and week.startswith("Wochenrückblick:")


def test_example_routinen_block_is_valid_once_uncommented(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import re

    from jarvis_core.cli.main import EXAMPLE_CONFIG
    from jarvis_core.config import load_settings

    text = EXAMPLE_CONFIG.read_text(encoding="utf-8")
    block = text[text.index("# [[routinen]]") : text.index("## PC-Steuerung")]
    (tmp_path / "jarvis.toml").write_text(re.sub(r"(?m)^# ?", "", block), encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("JARVIS_CONFIG", raising=False)
    routinen = load_settings().routinen
    assert [r.art for r in routinen] == ["morgen", "abend", "woche"]
    assert routinen[0].tage == ["mo", "di", "mi", "do", "fr"]
    assert routinen[0].wecken is True
    assert load_settings().heartbeat.aktiv is True
    assert load_settings().nachtschicht.aktiv is True
