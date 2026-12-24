"""M6.7: feste Befehle ohne Modell (Status, Now, Focus, Suit Up, Arc Reactor)."""

from datetime import date, datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic_ai.messages import (
    ModelMessage,
    ModelRequest,
    ModelRequestPart,
    ModelResponse,
    ModelResponsePart,
    TextPart,
    ToolCallPart,
    ToolReturnPart,
)
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import (
    ChatService,
    Notice,
    StreamEvent,
    TextDelta,
    ToolUsed,
    befehle,
    build_service,
)
from jarvis_core.agent.befehle import Befehl, Check, Data, Request, parse_befehl
from jarvis_core.agent.service import (
    claims_unbacked_change,
    claims_unbacked_lookup,
    failed_change_reason,
)
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.evals.runner import eval_servers
from mcp_servers.notes.store import NoteStore

NOW = datetime(2026, 12, 3, 9, 0, tzinfo=ZoneInfo("Europe/Berlin"))


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/status", Befehl.STATUS),
        ("Jarvis, Status!", Befehl.STATUS),
        ("Hey Jarvis Statusbericht", Befehl.STATUS),
        ("now", Befehl.NOW),
        ("Was steht jetzt an?", Befehl.NOW),
        ("Suit up", Befehl.SUIT_UP),
        ("/suitup", Befehl.SUIT_UP),
        ("Jarvis Arc Reactor bitte", Befehl.ARC_REACTOR),
        ("/arcreactor", Befehl.ARC_REACTOR),
        ("Fokus beenden", Befehl.FOCUS_END),
        ("focus stop", Befehl.FOCUS_END),
    ],
)
def test_phrases(text: str, expected: Befehl) -> None:
    assert befehle.parse_befehl(text) == Request(expected)


@pytest.mark.parametrize(
    ("text", "minutes"),
    [
        ("focus", 25),
        ("Fokus starten", 25),
        ("Starte den Fokus", 25),
        ("/focus 45", 45),
        ("Focus 90 Minuten", 90),
        ("fokus 999", 180),
        ("fokus 0", 1),
    ],
)
def test_focus_with_minutes(text: str, minutes: int) -> None:
    assert befehle.parse_befehl(text) == Request(Befehl.FOCUS, minutes)


@pytest.mark.parametrize(
    "text",
    [
        "Wie ist der Status der Bahn?",
        "Was ist der Status von Projekt X",
        "Ich brauche Fokus beim Lernen",
        "Suit up Anleitung",
        "/statusbericht2",
        "Was machen wir jetzt",
        "",
    ],
)
def test_other_sentences_are_no_commands(text: str) -> None:
    assert befehle.parse_befehl(text) is None


def _data(**kw: object) -> Data:
    base = Data(
        now=NOW,
        system={"ok": True, "cpu": 12, "ram": 41, "akku": {"prozent": 80}, "warnungen": []},
        events=[
            {"titel": "Zahnarzt", "start": "2026-12-03T14:00:00+01:00", "ganztaegig": False},
            {"titel": "Training", "start": "2026-12-04T18:00:00+01:00", "ganztaegig": False},
        ],
        tasks={
            "ok": True,
            "eintraege": [
                {"text": "Steuer", "faellig": "2026-12-01", "ueberfaellig": True},
                {"text": "Milch", "faellig": "2026-12-03"},
            ],
        },
        timers={"ok": True, "timer": [{"text": "Nudeln", "restzeit": "4 Min."}]},
        habits={"ok": True, "offen_heute": ["Lesen"]},
        mode="normal",
        home="Dortmund",
    )
    for key, value in kw.items():
        setattr(base, key, value)
    return base


def test_status_lists_real_values() -> None:
    text = befehle.status_text(_data())
    assert "- System: CPU 12 %, RAM 41 %, Akku 80 %" in text
    assert "- Termine: 14:00 Zahnarzt; 04.12. 18:00 Training" in text
    assert "- Aufgaben: 2 offen, 1 überfällig" in text
    assert "- Timer: Nudeln (4 Min.)" in text
    assert "- Gewohnheiten offen: Lesen" in text and "- Modus: normal" in text


def test_missing_sources_say_no_data_instead_of_inventing() -> None:
    text = befehle.status_text(
        _data(system=None, events=None, tasks=None, timers=None, habits=None)
    )
    assert text.count("keine Daten") == 5
    assert befehle.now_text(_data(events=None, tasks=None, habits=None)).startswith("Dazu fehlen")
    suit = befehle.suit_up_text(_data(events=None, tasks=None, habits=None, system=None))
    assert "Termine: keine Daten." in suit and "Aufgaben: keine Daten." in suit


def test_now_priority_order() -> None:
    running = _data(
        events=[{"titel": "Vorlesung", "start": "2026-12-03T08:30:00+01:00", "ganztaegig": False}]
    )
    assert befehle.now_text(running) == "Jetzt läuft: Vorlesung."
    assert befehle.now_text(_data()) == "Überfällig: Steuer."
    no_late = _data(tasks={"ok": True, "eintraege": [{"text": "Milch", "faellig": "2026-12-03"}]})
    assert befehle.now_text(no_late) == "Als Nächstes: Zahnarzt um 14:00."
    later = _data(
        tasks={"ok": True, "eintraege": [{"text": "Milch", "faellig": "2026-12-03"}]},
        events=[{"titel": "Training", "start": "2026-12-05T18:00:00+01:00"}],
    )
    assert befehle.now_text(later) == "Heute fällig: Milch."
    only_habit = _data(tasks={"ok": True, "eintraege": []}, events=[])
    assert befehle.now_text(only_habit) == "Heute noch offen: Lesen."
    nothing = _data(tasks={"ok": True, "eintraege": []}, events=[], habits={"ok": True})
    assert befehle.now_text(nothing) == "Gerade steht nichts an."


def test_suit_up_has_at_most_five_sentences() -> None:
    weather = {"ok": True, "temperatur_c": 7.5, "zustand": "bewölkt"}
    text = befehle.suit_up_text(_data(weather=weather))
    assert text.startswith("Wetter in Dortmund: 7.5 Grad, bewölkt.")
    assert "Heute 1 Termin, zuerst Zahnarzt (14:00)." in text
    assert "2 offene Aufgaben, davon 1 überfällig." in text
    assert "Gewohnheiten offen: Lesen." in text
    assert text.count(". ") + 1 <= 5


def test_suit_up_system_warning_has_a_single_period() -> None:
    system = {"ok": True, "warnungen": ["Arbeitsspeicher zu 90 % belegt."]}
    text = befehle.suit_up_text(_data(system=system))
    assert text.endswith("Systemwarnung: Arbeitsspeicher zu 90 % belegt.")
    assert ".." not in text


def test_arc_reactor_is_one_short_sentence() -> None:
    assert "stabil" in befehle.arc_reactor_text([Check("CPU", True, "ok")])
    bad = befehle.arc_reactor_text(
        [Check("Ollama", False, "nicht erreichbar"), Check("Netz", False, "weg")]
    )
    assert bad.startswith("Arc Reactor instabil: Ollama, nicht erreichbar.")
    assert "Dazu 1 weitere" in bad and "\n" not in bad


async def _reply(service: ChatService, text: str) -> tuple[str, list[StreamEvent]]:
    events = [e async for e in service.stream(text, channel="cli")]
    return "".join(e.text for e in events if isinstance(e, TextDelta)), events


@pytest.mark.anyio
async def test_commands_run_without_the_model_and_focus_uses_the_timer(tmp_path: Path) -> None:
    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"notes": servers["notes"], "system": servers["system"]},
        ollama_base_url="http://127.0.0.1:9/v1",
    )
    model = TestModel(call_tools=["list_notes"], custom_output_text="MODELL")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")

    status, events = await _reply(service, "/status")
    assert "MODELL" not in status and not any(isinstance(e, ToolUsed) for e in events)
    assert "- System: CPU" in status and "- Aufgaben: keine offenen" in status
    assert "- Termine: keine Daten" in status  # kein Kalender-Server eingerichtet

    started, _ = await _reply(service, "Fokus 30")
    assert started.startswith("Fokus läuft: 30 Minuten")
    assert "Fokus (" in (await _reply(service, "status"))[0]
    assert (await _reply(service, "focus"))[0] == befehle.FOCUS_RUNNING

    assert (await _reply(service, "Fokus beenden"))[0] == befehle.FOCUS_ENDED
    assert (await _reply(service, "Fokus beenden"))[0] == befehle.FOCUS_NONE
    assert "- Timer: keine laufenden" in (await _reply(service, "status"))[0]

    assert (await _reply(service, "now"))[0] == "Gerade steht nichts an."
    assert "Systemwarnung" in (await _reply(service, "suit up"))[0] or (
        "ohne Auffälligkeit" in (await _reply(service, "suit up"))[0]
    )


@pytest.mark.anyio
async def test_internal_call_with_args_respects_the_declared_risk(tmp_path: Path) -> None:
    from jarvis_core.mcp_hub import current_channel
    from jarvis_core.policy import RiskClass

    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    notes = servers["notes"]
    notes.tools["add_note"] = RiskClass.WRITE_REVERSIBLE  # braucht Rückfrage: nie "intern"
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"notes": notes})
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "test")
    token = current_channel.set("cli")
    try:
        async with service.hub:
            assert await service.hub.call_internal_args("add_note", {"text": "x"}) is None
            assert await service.hub.call_internal_args("gibt_es_nicht", {}) is None
            added = await service.hub.call_internal_args("set_timer", {"minuten": 5})
            assert added["ok"] is True
            service.hub.confirm_local_writes = True
            assert await service.hub.call_internal_args("set_timer", {"minuten": 5}) is None
    finally:
        current_channel.reset(token)
    rows = AuditLog(settings.audit_db_path)
    assert rows.verify_chain().ok


def test_hud_command_buttons_are_recognized_commands() -> None:
    """Die Tasten im HUD (hud/src/components/ChatPanel.tsx) schicken genau diese Wörter."""
    wanted = {
        "/status": Befehl.STATUS,
        "/now": Befehl.NOW,
        "focus": Befehl.FOCUS,
        "focus beenden": Befehl.FOCUS_END,
        "/suitup": Befehl.SUIT_UP,
        "/arcreactor": Befehl.ARC_REACTOR,
        "/countdown": Befehl.COUNTDOWN,
    }
    for message, expected in wanted.items():
        request = befehle.parse_befehl(message)
        assert request is not None and request.befehl is expected


def test_countdown_lists_matching_events_with_days() -> None:
    tz = ZoneInfo("Europe/Berlin")
    spans = [
        (
            "Mathe-Klausur",
            datetime(2026, 12, 17, 9, 0, tzinfo=tz),
            datetime(2026, 12, 17, 11, 0, tzinfo=tz),
            False,
        ),
        (
            "Zahnarzt",
            datetime(2026, 12, 4, 9, 0, tzinfo=tz),
            datetime(2026, 12, 4, 10, 0, tzinfo=tz),
            False,
        ),
        (
            "Heimspiel",
            datetime(2026, 12, 4, 15, 0, tzinfo=tz),
            datetime(2026, 12, 4, 17, 0, tzinfo=tz),
            False,
        ),
        (
            "Spiel gestern",
            datetime(2026, 12, 2, 15, 0, tzinfo=tz),
            datetime(2026, 12, 2, 17, 0, tzinfo=tz),
            False,
        ),
    ]
    text = befehle.countdown_text(Data(now=NOW, spans=spans))
    assert text == (
        "Countdown:\n- Heimspiel: morgen (04.12.)\n- Mathe-Klausur: in 14 Tagen (17.12.)"
    )
    assert "Zahnarzt" not in text and "gestern" not in text
    assert "keine Termindaten" in befehle.countdown_text(Data(now=NOW))
    assert "nichts Passendes" in befehle.countdown_text(Data(now=NOW, spans=[]))


def test_countdown_phrase_is_a_command() -> None:
    assert befehle.parse_befehl("/countdown") == Request(Befehl.COUNTDOWN)
    assert befehle.parse_befehl("Countdown") == Request(Befehl.COUNTDOWN)
    assert befehle.parse_befehl("Der Countdown läuft schon") is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Was ist heute fällig?", Befehl.TASKS_TODAY),
        ("Jarvis, aufgaben heute", Befehl.TASKS_TODAY),
        ("Was ist diese Woche dran?", Befehl.TASKS_WEEK),
        ("/woche", Befehl.TASKS_WEEK),
        ("Was ist überfällig?", Befehl.TASKS_LATE),
        ("/ueberfaellig", Befehl.TASKS_LATE),
        ("Was sind meine offenen Aufgaben?", Befehl.TASKS_OPEN),
        ("/aufgaben", Befehl.TASKS_OPEN),
    ],
)
def test_task_view_phrases(text: str, expected: Befehl) -> None:
    assert befehle.parse_befehl(text) == Request(expected)
    assert befehle.parse_befehl("Was ist heute fällig, wenn ich morgen verreise?") is None


def test_task_views_list_real_entries_or_say_nothing_is_due() -> None:
    assert befehle.tasks_text(Befehl.TASKS_TODAY, {"ok": True, "eintraege": []}) == (
        "Heute ist nichts fällig."
    )
    assert befehle.tasks_text(Befehl.TASKS_LATE, None) == "Überfällig: keine Daten."
    listed = befehle.tasks_text(
        Befehl.TASKS_WEEK,
        {
            "ok": True,
            "eintraege": [
                {"text": "Zahnarzt anrufen", "faellig": "2026-12-11", "prioritaet": "hoch"},
                {"text": "Steuer", "faellig": "2026-12-01", "ueberfaellig": True},
                {"text": "Ohne Datum"},
            ],
        },
    )
    assert listed.splitlines() == [
        "Diese Woche fällig (3):",
        "- Zahnarzt anrufen (11.12., Priorität hoch)",
        "- Steuer (01.12., überfällig)",
        "- Ohne Datum",
    ]


@pytest.mark.anyio
async def test_task_view_commands_read_the_notes_without_the_model(tmp_path: Path) -> None:
    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"notes": servers["notes"]},
        ollama_base_url="http://127.0.0.1:9/v1",
    )
    model = TestModel(call_tools=[], custom_output_text="MODELL")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    reply, events = await _reply(service, "Was ist überfällig?")
    assert reply == "Nichts ist überfällig." and not any(isinstance(e, ToolUsed) for e in events)
    assert (await _reply(service, "Was ist heute fällig?"))[0] == "Heute ist nichts fällig."
    assert "MODELL" not in (await _reply(service, "was ist diese woche dran"))[0]

    NoteStore(tmp_path / "n.sqlite3").add("Zahnarzt anrufen", date(2026, 1, 5))
    late = (await _reply(service, "Was ist überfällig?"))[0]
    assert late == "Überfällig (1):\n- Zahnarzt anrufen (05.01., überfällig)"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Wie spät ist es?", Befehl.TIME),
        ("Jarvis, wie viel Uhr ist es", Befehl.TIME),
        ("/zeit", Befehl.TIME),
        ("Welcher Tag ist heute?", Befehl.DATE),
        ("/datum", Befehl.DATE),
    ],
)
def test_clock_phrases_are_commands(text: str, expected: Befehl) -> None:
    assert befehle.parse_befehl(text) == Request(expected)
    assert befehle.parse_befehl("Wie spät ist es in Tokio?") is None


def test_clock_text_uses_the_given_time() -> None:
    now = datetime(2026, 12, 9, 7, 5, tzinfo=ZoneInfo("Europe/Berlin"))
    assert befehle.clock_text(Befehl.TIME, now) == "Es ist 07:05 Uhr."
    assert befehle.clock_text(Befehl.DATE, now) == "Heute ist Mittwoch, der 09.12.2026."


def test_open_tasks_list_everything_even_without_due_date() -> None:
    text = befehle.tasks_text(
        Befehl.TASKS_OPEN,
        {
            "ok": True,
            "eintraege": [{"text": "Steuer abgeben"}, {"text": "Lesen", "faellig": "2026-12-11"}],
        },
    )
    assert text == "Offene Aufgaben (2):\n- Steuer abgeben\n- Lesen (11.12.)"
    assert befehle.tasks_text(Befehl.TASKS_OPEN, {"ok": True, "eintraege": []}) == (
        "Es ist nichts offen."
    )


@pytest.mark.parametrize(
    "text",
    ["Wie steht es um demo?", "Git-Status von demo", "Wie ist der Stand von demo"],
)
def test_project_phrases_carry_the_name(text: str) -> None:
    assert befehle.parse_befehl(text) == Request(Befehl.PROJECT, text="demo")
    assert befehle.parse_befehl("Wie steht es um die Lage in Bayern?") is None


def test_project_named_jarvis_is_not_mistaken_for_the_address() -> None:
    for text in ("Wie steht es um jarvis?", "Git-Status von jarvis", "Jarvis, stand von jarvis"):
        assert befehle.parse_befehl(text) == Request(Befehl.PROJECT, text="jarvis")


def test_project_text_reports_branch_changes_and_last_test_run() -> None:
    built: dict[str, object] = {
        "ok": True,
        "projekt": "demo",
        "zweig": "master",
        "geaendert": 1,
        "letzter_testlauf": None,
    }
    assert befehle.project_text("demo", built) == (
        "Projekt demo: Zweig master, 1 geänderte Dateien; letzter Testlauf: noch keiner."
    )
    built["geaendert"] = 0
    built["letzter_testlauf"] = {"bestanden": True, "zeit": "2026-12-09T10:00"}
    assert "keine offenen Änderungen; letzter Testlauf bestanden (2026-12-09T10:00)" in (
        befehle.project_text("demo", built)
    )
    assert befehle.project_text("x", {"ok": False, "fehler": "Unbekanntes Projekt 'x'."}) == (
        "Unbekanntes Projekt 'x'."
    )
    assert befehle.project_text("x", None) == "Projekt x: keine Daten."


@pytest.mark.anyio
async def test_project_command_falls_back_to_the_model_without_forge(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    model = TestModel(call_tools=[], custom_output_text="MODELL")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    reply, _events = await _reply(service, "Wie steht es um demo?")
    assert reply == "MODELL"


def _messages(*, with_tool: bool) -> list[ModelMessage]:
    parts: list[ModelResponsePart] = [TextPart("x")]
    if with_tool:
        parts.append(ToolCallPart("save_lernzettel", {}))
    return [ModelResponse(parts=parts)]


@pytest.mark.parametrize(
    ("output", "with_tool", "expected"),
    [
        ("Ich habe den Lernzettel gespeichert.", False, True),
        ("Ich habe bereits einen Lernzettel erstellt und gespeichert.", False, True),
        ("Ich habe den Lernzettel gespeichert.", True, False),  # Werkzeug lief wirklich
        ("Ich habe das nicht gespeichert.", False, False),  # Verneinung
        ("Ich habe leider keinen Eintrag angelegt.", False, False),
        ("Das Wetter ist gut.", False, False),
        ("Die Hausaufgabe wurde gelöscht.", False, True),
    ],
)
def test_unbacked_change_claims_are_flagged(output: str, with_tool: bool, expected: bool) -> None:
    assert claims_unbacked_change(output, _messages(with_tool=with_tool)) is expected


@pytest.mark.parametrize(
    ("output", "with_tool", "expected"),
    [
        # Live 24.12.: so antwortete qwen3.5:4b etwa einmal von zehn, ohne Werkzeug.
        ("Ich habe die Wetterdaten für Dortmund abgerufen. Es ist regnerisch.", False, True),
        ("Ich habe in deinem Kalender nachgesehen: heute ist nichts.", False, True),
        ("Ich habe gerade deine Mails geprüft.", False, True),
        ("Ich habe die Wetterdaten für Dortmund abgerufen.", True, False),
        ("Ich habe die Wetterdaten nicht abgerufen.", False, False),
        ("Ich habe keinen Kalender geprüft.", False, False),
        ("Soll ich nachsehen, was ich abgerufen habe?", False, False),
        ("Ja, nimm einen Schirm mit.", False, False),
    ],
)
def test_unbacked_lookup_claims_are_flagged(output: str, with_tool: bool, expected: bool) -> None:
    assert claims_unbacked_lookup(output, _messages(with_tool=with_tool)) is expected


@pytest.mark.anyio
async def test_an_invented_lookup_gets_a_notice(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    model = TestModel(call_tools=[], custom_output_text="Ich habe die Wetterdaten abgerufen.")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    _reply_text, events = await _reply(service, "Wird das Wochenende in der Eifel trocken?")
    assert any(isinstance(e, Notice) and "nicht nachgesehen" in e.message for e in events)


def test_read_tools_do_not_back_a_change_claim() -> None:
    messages: list[ModelMessage] = [ModelResponse(parts=[ToolCallPart("disziplin_heute", {})])]
    assert claims_unbacked_change("Die Hausaufgabe ist gelöscht.", messages, lambda t: True)
    assert not claims_unbacked_change("Die Hausaufgabe ist gelöscht.", messages, lambda t: False)


@pytest.mark.anyio
async def test_service_adds_a_notice_when_the_model_claims_an_unbacked_change(
    tmp_path: Path,
) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    model = TestModel(call_tools=[], custom_output_text="Ich habe die Notiz gespeichert.")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    _reply_text, events = await _reply(service, "Speichere die Notiz Milch")
    assert any(isinstance(e, Notice) and "kein Werkzeug" in e.message for e in events)


@pytest.mark.parametrize(
    "phrase",
    ["Was steht heute an?", "was habe ich heute vor", "Wie sieht mein Tag aus?", "Tagesübersicht"],
)
def test_today_overview_phrases_run_suit_up(phrase: str) -> None:
    request = befehle.parse_befehl(phrase)
    assert request is not None
    assert request.befehl is befehle.Befehl.SUIT_UP


def test_entries_of_reads_tool_answers_safely() -> None:
    assert befehle.entries_of({"ok": True, "eintraege": [{"text": "a"}]}) == [{"text": "a"}]
    assert befehle.entries_of(None) == []
    assert befehle.entries_of({"ok": False}) == []


def _tool_messages(*results: object) -> list[ModelMessage]:
    parts: list[ModelRequestPart] = [ToolReturnPart("create_event", r) for r in results]
    return [ModelRequest(parts=parts)]


FAILED_CLAIM_CASES: list[tuple[str, list[object], str | None]] = [
    # Werkzeug meldete einen Fehler, das Modell behauptet Erfolg: der Grund kommt vor
    (
        "Ich habe den Termin eingetragen.",
        [{"ok": False, "fehler": "Kalender nicht erreichbar."}],
        "Kalender nicht erreichbar.",
    ),
    (
        "Erledigt, der Termin ist eingetragen.",
        ['{"ok": false, "fehler": "Zugang fehlt."}'],
        "Zugang fehlt.",
    ),
    ("Der Termin wurde angelegt.", [{"ok": False}], "Das Werkzeug meldete einen Fehler."),
    # Mindestens ein Werkzeug war erfolgreich, keine Behauptung, Verneinung, kein Ergebnis
    ("Ich habe den Termin eingetragen.", [{"ok": False, "fehler": "x"}, {"ok": True}], None),
    ("Dein Termin ist leider nicht eingetragen.", [{"ok": False, "fehler": "x"}], None),
    ("Der Kalender ist nicht erreichbar.", [{"ok": False, "fehler": "x"}], None),
    ("Ich habe den Termin eingetragen.", [], None),
    ("Ich habe den Termin eingetragen.", [{"eintraege": []}], None),
]


@pytest.mark.parametrize(("output", "results", "expected"), FAILED_CLAIM_CASES)
def test_success_claim_after_a_failed_tool_gives_the_reason(
    output: str, results: list[object], expected: str | None
) -> None:
    assert failed_change_reason(output, _tool_messages(*results)) == expected


@pytest.mark.anyio
async def test_service_adds_the_failure_reason_to_a_false_success_claim(tmp_path: Path) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    model = TestModel(call_tools=[], custom_output_text="Ich habe die Notiz gespeichert.")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    _text, events = await _reply(service, "Speichere die Notiz Milch")
    # ohne Werkzeugaufruf gilt weiter der alte Hinweis, nicht der neue
    assert not any(isinstance(e, Notice) and "nicht erfolgreich" in e.message for e in events)


@pytest.mark.parametrize(
    ("said", "view"),
    [
        ("Analysiere meinen Computer", "system"),
        ("Jarvis, zeig mir meine Termine bitte", "termine"),
        ("Zeig mir meine Aufgaben", "missionen"),
        ("Mission Control", "alles"),
        ("Schließ die Ansicht", "ruhe"),
    ],
)
def test_view_phrases_are_recognized(said: str, view: str) -> None:
    request = parse_befehl(said)
    assert request is not None and request.befehl is befehle.Befehl.VIEW
    assert request.text == view


def test_view_phrases_need_the_whole_sentence() -> None:
    assert befehle.parse_befehl("Zeig mir meine Aufgaben von gestern Abend im Detail") is None


@pytest.mark.anyio
async def test_view_command_tells_the_hud_and_answers_from_real_data(tmp_path: Path) -> None:
    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"notes": servers["notes"]},
        ollama_base_url="http://127.0.0.1:9/v1",
    )
    model = TestModel(call_tools=[], custom_output_text="MODELL")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    with service.status.listen() as queue:
        reply, _events = await _reply(service, "Zeig mir meine Aufgaben")
        kinds: list[tuple[str, dict[str, Any]]] = []
        while not queue.empty():
            event = queue.get_nowait()
            kinds.append((event.kind, dict(event.data)))
    assert reply == "Aufgaben: keine offenen." and "MODELL" not in reply
    assert ("view", {"name": "missionen"}) in kinds


@pytest.mark.anyio
async def test_weather_command_falls_back_to_the_model_without_weather_server(
    tmp_path: Path,
) -> None:
    settings = Settings(data_dir=tmp_path / "data", home_location="Berlin")
    model = TestModel(call_tools=[], custom_output_text="MODELL")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    reply, _events = await _reply(service, "Wie ist das Wetter in Berlin?")
    assert reply == "MODELL"


@pytest.mark.anyio
async def test_mail_to_self_without_a_mail_server_says_so_instead_of_inventing(
    tmp_path: Path,
) -> None:
    settings = Settings(data_dir=tmp_path / "data")
    model = TestModel(call_tools=[], custom_output_text="ERFUNDENER ENTWURF")
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    reply, _events = await _reply(service, "Schick eine Mail an mich: Test")
    assert reply == befehle.MAIL_UNAVAILABLE


@pytest.mark.anyio
async def test_weather_tomorrow_without_a_place_asks_instead_of_guessing(tmp_path: Path) -> None:
    from jarvis_core.config.settings import McpServerConfig
    from jarvis_core.policy import RiskClass

    fake = str(Path(__file__).parent / "fake_mcp_server.py")
    weather = McpServerConfig(command="python", args=[fake], tools={"get_weather": RiskClass.READ})
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"weather": weather})
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(custom_output_text="MODELL"), "t"
    )
    reply = "".join(
        [
            e.text
            async for e in service.stream("Wetter morgen", channel="cli")
            if isinstance(e, TextDelta)
        ]
    )
    assert reply == befehle.NO_PLACE_TEXT


@pytest.mark.parametrize(
    ("said", "needs"),
    [
        ("Wie viel Uhr ist es?", False),
        ("Schließ die Ansicht", False),
        ("Analysiere meinen Computer", False),
        ("Zeig mir meine Termine", True),
        ("Zeig mir meine Aufgaben", True),
        ("Mission Control", True),
    ],
)
def test_needs_hub_only_where_a_server_is_used(said: str, needs: bool) -> None:
    request = parse_befehl(said)
    assert request is not None and befehle.needs_hub(request) is needs


@pytest.mark.anyio
async def test_server_free_commands_do_not_start_the_servers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jarvis_core.mcp_hub import hub as hub_module

    servers = eval_servers(tmp_path / "w.jsonl", tmp_path / "n.sqlite3")
    settings = Settings(
        data_dir=tmp_path / "data",
        mcp_servers={"notes": servers["notes"]},
        ollama_base_url="http://127.0.0.1:9/v1",
    )
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(call_tools=[]), "test"
    )
    starts: list[int] = []
    original = hub_module.McpHub.__aenter__

    async def counting(self: hub_module.McpHub) -> hub_module.McpHub:
        starts.append(1)
        return await original(self)

    monkeypatch.setattr(hub_module.McpHub, "__aenter__", counting)
    assert (await _reply(service, "Schließ die Ansicht"))[0] == "Die Ansicht ist geschlossen."
    assert (await _reply(service, "Analysiere meinen Computer"))[0].startswith("System: CPU")
    assert (await _reply(service, "Wie viel Uhr ist es?"))[0].startswith("Es ist ")
    assert starts == []
    assert (await _reply(service, "Zeig mir meine Aufgaben"))[0] == "Aufgaben: keine offenen."
    assert starts == [1]


def test_question_about_the_other_device_is_answered_honestly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(befehle.sys, "platform", "win32")
    request = befehle.parse_befehl("Wie viel Speicher ist am Mac frei?")
    assert request is not None and request.befehl is befehle.Befehl.OTHER_DEVICE
    assert befehle.needs_hub(request) is False
    assert "dem PC" in befehle.other_device_text(request.text)
    # Das eigene Gerät und allgemeine Fragen bleiben beim Modell.
    assert befehle.parse_befehl("Wie viel Speicher ist am PC frei?") is None
    assert befehle.parse_befehl("Wie viel Speicher hat ein Mac?") is None


def test_views_with_one_source_start_only_that_server() -> None:
    termine = befehle.parse_befehl("Zeig mir meine Termine")
    aufgaben = befehle.parse_befehl("Zeig mir meine Aufgaben")
    alles = befehle.parse_befehl("Mission Control")
    assert termine and befehle.hub_tools(termine) == ("list_events",)
    assert aufgaben and befehle.hub_tools(aufgaben) == ("list_notes",)
    assert alles and befehle.hub_tools(alles) is None
    status = befehle.parse_befehl("Status")
    assert status and befehle.hub_tools(status) is None


def test_reminders_are_recognized_but_alarms_are_not() -> None:
    assert befehle.is_reminder("Erinnere mich morgen um 18 Uhr daran, den Müll rauszubringen.")
    assert befehle.is_reminder("Jarvis, erinner mich bitte an die Hausaufgaben")
    assert not befehle.is_reminder("Weck mich um 7 Uhr")
    assert not befehle.is_reminder("Wie viel Uhr ist es?")


@pytest.mark.parametrize(
    ("said", "expected"),
    [
        ("Was steht heute an? Ich bin in Dortmund.", befehle.Befehl.SUIT_UP),
        ("Was habe ich heute alles vor?", befehle.Befehl.SUIT_UP),
        ("Was steht heute an und wie wird das Wetter in Köln morgen genau?", None),
        ("Was steht heute an Bord des Schiffes im Hafen von Hamburg dann", None),
    ],
)
def test_day_overview_variants(said: str, expected: befehle.Befehl | None) -> None:
    request = parse_befehl(said)
    assert (request.befehl if request else None) is expected


@pytest.mark.parametrize(
    ("said", "talk"),
    [
        ("Hallo Jarvis, wie geht es dir?", True),
        ("Was ist die Hauptstadt von Spanien?", True),
        ("Erkläre mir kurz die Photosynthese.", True),
        ("Wie viele Beine hat eine Spinne?", True),
        ("Was ist mein nächster Termin?", False),
        ("Was ist das Wetter in Köln?", False),
        ("Wer ist der aktuelle Bundeskanzler?", False),
        ("Was kostet ein iPhone heute?", False),
        ("Trag Zahnarzt am Freitag ein.", False),
        ("Erkläre mir meine Aufgaben von heute.", False),
    ],
)
def test_small_talk_gets_no_tools(said: str, talk: bool) -> None:
    assert befehle.is_small_talk(said) is talk


@pytest.mark.parametrize(
    ("said", "memory"),
    [
        ("Was ist mein JARVIS-Testfakt?", True),
        ("Wie heißt mein Lieblingsverein?", True),
        ("Weißt du noch, was ich gestern gesagt habe?", True),
        ("Was weißt du über mich?", True),
        ("Was ist die Hauptstadt von Spanien?", False),
        ("Wie wird das Wetter morgen?", False),
    ],
)
def test_memory_question_is_detected(said: str, memory: bool) -> None:
    assert befehle.is_memory_question(said) is memory


def test_memory_topic_only_for_plain_own_facts() -> None:
    assert befehle.memory_topic("Was ist mein JARVIS-Testfakt?") == "JARVIS-Testfakt"
    assert befehle.memory_topic("Wie heißt mein Lieblingsverein?") == "Lieblingsverein"
    assert befehle.memory_topic("Was ist mein nächster Termin?") is None
    assert befehle.memory_topic("Was ist die Hauptstadt von Spanien?") is None


def test_memory_answer_reads_only_matching_own_entries() -> None:
    hit = {"quelle": "Gedächtnis", "text": "mein Lieblingsverein ist BVB"}
    file = {"quelle": "Datei", "text": "Lieblingsverein: anderer"}
    assert befehle.memory_answer("Lieblingsverein", {"treffer": [file, hit]}) == (
        "Gespeichert: mein Lieblingsverein ist BVB."
    )
    assert befehle.memory_answer("Lieblingsessen", {"treffer": [hit]}) is None
    assert befehle.memory_answer("Lieblingsverein", {"treffer": [file]}) is None


def test_hud_color_by_voice() -> None:
    for said, view in (
        ("Mach das HUD grün", "farbe-gruen"),
        ("Farbe Lila", "farbe-violett"),
        ("Stell die Farbe auf Regenbogen", "farbe-regenbogen"),
        ("Ändere die Farbe in Rot.", "farbe-rot"),
        ("Andere Farbe", "farbe-weiter"),
    ):
        request = parse_befehl(said)
        assert request is not None and request.befehl is befehle.Befehl.VIEW, said
        assert request.text == view and not befehle.needs_hub(request)
    request = befehle.parse_befehl("Welche Farbe hat der Himmel?")
    assert request is None
    assert befehle.parse_befehl("Stell die Farbe auf Karton") is None


def test_weather_asked_in_everyday_words() -> None:
    for said, day in (
        ("Wie kalt ist es draußen?", 0),
        ("Wie ist es denn draußen so", 0),
        ("Muss ich heute ne Jacke anziehen?", 0),
        ("Hey Jarvis, äh, wie kalt ist es draußen", 0),
        ("Regnet es morgen?", 1),
        ("Brauche ich morgen einen Regenschirm?", 1),
    ):
        request = parse_befehl(said)
        assert request is not None and request.befehl is befehle.Befehl.WEATHER, said
        assert request.day == day and request.text == "", said
    assert befehle.parse_befehl("Wie ist es in der Schule gelaufen?") is None
    assert befehle.parse_befehl("Wie kalt ist es im Kühlschrank?") is None


def test_everyday_sentences_need_no_model() -> None:
    def kind(said: str) -> "befehle.Befehl | None":
        request = parse_befehl(said)
        return None if request is None else request.befehl

    assert kind("Hab ich heute Termine") is befehle.Befehl.CALENDAR_LIST
    assert kind("Was habe ich morgen vor?") is befehle.Befehl.CALENDAR_LIST
    assert kind("Was steht auf meiner Liste?") is befehle.Befehl.TASKS_OPEN
    assert kind("Notiere: Hefte kaufen gehen") is befehle.Befehl.NOTE
    assert kind("Wie viel Akku habe ich?") is befehle.Befehl.MACHINE
    assert kind("Wie voll ist mein Speicher?") is befehle.Befehl.MACHINE
    for said, answer in (
        ("Danke dir", "Gern."),
        ("Was ist 17 mal 23?", "17 mal 23 ist 391."),
        ("Was ist 10 geteilt durch 4", "10 geteilt durch 4 ist 2,5."),
    ):
        request = parse_befehl(said)
        assert request is not None and request.text == answer
        assert not befehle.needs_hub(request)
    assert kind("Was ist 17 mal so schwer wie ein Auto?") is None
    status: dict[str, Any] = {"akku": None, "ram": {"belegt_prozent": 90}, "festplatten": []}
    assert befehle.machine_text("akku", status) == "Dieser Rechner hat keinen Akku."
    assert (
        befehle.machine_text("speicher", status) == "Der Arbeitsspeicher ist zu 90 Prozent belegt."
    )


def test_every_daily_command_runs_in_the_quick_branch() -> None:
    assert set(befehle.DAILY_COMMANDS) <= set(befehle.QUICK_COMMANDS)


def test_small_talk_date_and_timer_need_no_model() -> None:
    for said, kind in (
        ("Wie geht es dir?", befehle.Befehl.DIRECT),
        ("Wie heißt du?", befehle.Befehl.WHO),
        ("Was ist heute für ein Tag", befehle.Befehl.DATE),
        ("Wie lange noch auf dem Timer", befehle.Befehl.TIMER_LIST),
    ):
        request = parse_befehl(said)
        assert request is not None and request.befehl is kind, said
    assert befehle.parse_befehl("Wie geht es dir mit Mathe?") is None
    assert set(befehle.NOT_SET_UP) <= set(befehle.LOOKUPS)


def test_more_everyday_commands() -> None:
    for said, kind, text in (
        ("Ton aus", befehle.Befehl.VOLUME, "aus"),
        ("Musik weiter", befehle.Befehl.RESUME, ""),
        ("Stopp den Timer", befehle.Befehl.TIMER_STOP, ""),
        ("Setz Milch auf die Einkaufsliste", befehle.Befehl.SHOPPING, "Milch kaufen"),
        ("Was steht auf der Einkaufsliste?", befehle.Befehl.SHOPPING_LIST, ""),
        ("Erinnere mich in 10 Minuten an die Wäsche", befehle.Befehl.REMIND, "die Wäsche"),
    ):
        request = parse_befehl(said)
        assert request is not None and request.befehl is kind, said
        assert request.text == text, said
    listed = {"ok": True, "eintraege": [{"text": "Milch kaufen"}, {"text": "Oma anrufen"}]}
    assert befehle.shopping_text(listed) == "Auf der Einkaufsliste: Milch."
    assert befehle.shopping_text({"ok": True, "eintraege": []}) == "Die Einkaufsliste ist leer."


def test_spotify_sentences() -> None:
    for said, kind, text, art in (
        ("Spiele Sauvage von Luciano", befehle.Befehl.SONG, "Sauvage Luciano", "track"),
        ("Spiel das Lied Blinding Lights ab", befehle.Befehl.SONG, "Blinding Lights", "track"),
        ("Spiele etwas von Luciano", befehle.Befehl.SONG, "Luciano", "artist"),
        ("Spiele davon das Radio", befehle.Befehl.RADIO, "", ""),
        ("Spiele das Radio von Apache 207", befehle.Befehl.RADIO, "Apache 207", ""),
        ("Pack das auf meine Playlist", befehle.Befehl.PLAYLIST, "JARVIS", ""),
        ("Packe das Lied in meine Sommer Playlist", befehle.Befehl.PLAYLIST, "Sommer", ""),
    ):
        request = parse_befehl(said)
        assert request is not None and request.befehl is kind, said
        assert (request.text, request.answers) == (text, art), said
    for said in ("Spiele das Video weiter", "Spiel Musik", "Spiel weiter", "Spiele Schach"):
        request = parse_befehl(said)
        assert request is None or request.befehl not in befehle.SPOTIFY_COMMANDS, said


def test_declined_spotify_answers_briefly() -> None:
    request = befehle.Request(befehle.Befehl.SONG, text="x", answers="track")
    assert befehle.spotify_reply(request, "nein", "nein") == "Gut, ich lasse es."


@pytest.mark.parametrize(
    "said",
    [
        "Was ist auf meinem Bildschirm?",
        "Hey Jarvis, was siehst du auf meinem Bildschirm",
        "Was steht da auf dem Bildschirm",
        "Beschreib mir meinen Bildschirm",
        "Schau auf meinen Bildschirm",
    ],
)
def test_the_screen_question_is_a_fixed_command(said: str) -> None:
    request = parse_befehl(said)
    assert request is not None and request.befehl is Befehl.SCREEN


@pytest.mark.parametrize(
    "said", ["Wie repariere ich meinen Bildschirm?", "Was ist ein guter Bildschirm?"]
)
def test_talking_about_screens_is_no_screen_question(said: str) -> None:
    request = parse_befehl(said)
    assert request is None or request.befehl is not Befehl.SCREEN
