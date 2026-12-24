"""J-019: nächster Termin, Einkauf streichen und Wasser eintragen, ohne Modell."""

from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import befehle
from jarvis_core.agent.befehle import Befehl, parse_befehl
from jarvis_core.agent.service import ChatService, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.mcp_hub.hub import USER_DECLINED_MESSAGE

NOW = datetime(2026, 12, 24, 12, 0, tzinfo=ZoneInfo("Europe/Berlin"))


@pytest.mark.parametrize(
    "said",
    ["Was ist mein nächster Termin?", "Wann ist mein nächster Termin", "Nächster Termin",
     "Wann habe ich den nächsten Termin?", "Jarvis, was ist der nächste Termin?"],
)  # fmt: skip
def test_next_event_is_a_fixed_command(said: str) -> None:
    request = parse_befehl(said)
    assert request is not None and request.befehl is Befehl.NEXT_EVENT


@pytest.mark.parametrize(
    ("said", "item"),
    [("Streich Milch von der Einkaufsliste", "Milch"),
     ("Streiche bitte die Milch von meiner Einkaufsliste.", "Milch"),
     ("Nimm Brot von der Einkaufsliste", "Brot"),
     ("Lösch die Eier von der Einkaufsliste", "Eier")],
)  # fmt: skip
def test_striking_an_item_is_a_fixed_command(said: str, item: str) -> None:
    request = parse_befehl(said)
    assert request is not None
    assert (request.befehl, request.text) == (Befehl.SHOPPING_DONE, item)


@pytest.mark.parametrize(
    ("said", "ml"),
    [("Trag ein Glas Wasser ein", 250), ("Trag zwei Gläser Wasser ein", 500),
     ("Trage 300 ml Wasser ein", 300), ("Trag einen halben Liter Wasser ein", 500),
     ("Trag einen Liter Wasser ein", 1000), ("Ich habe ein Glas Wasser getrunken", 250),
     ("Ich hab 500 Milliliter Wasser getrunken.", 500)],
)  # fmt: skip
def test_water_is_a_fixed_command(said: str, ml: int) -> None:
    request = parse_befehl(said)
    assert request is not None
    assert (request.befehl, request.count) == (Befehl.WATER_ADD, ml)


@pytest.mark.parametrize(
    "said",
    ["Was ist mein nächster Termin mit Ben?", "Streich alles von der Einkaufsliste",
     "Ich habe heute kein Glas Wasser getrunken", "Trag 5000 ml Wasser ein",
     "Trag morgen ein Glas Wasser ein"],
)  # fmt: skip
def test_unclear_sentences_stay_with_the_model(said: str) -> None:
    request = parse_befehl(said)
    kinds = (Befehl.NEXT_EVENT, Befehl.SHOPPING_DONE, Befehl.WATER_ADD)
    assert request is None or request.befehl not in kinds


def _event(title: str, start: str, whole_day: bool = False) -> dict[str, Any]:
    return {"titel": title, "start": start, "ganztaegig": whole_day}


def test_next_event_skips_what_has_begun() -> None:
    listed = {"ok": True, "termine": [
        _event("Ferien", "2026-12-21", True),
        _event("Frühstück", "2026-12-24T09:00:00+01:00"),
        _event("Zahnarzt", "2026-12-25T15:00:00+01:00"),
        _event("Kino", "2026-12-24T18:30:00+01:00"),
    ]}  # fmt: skip
    assert befehle.next_event_reply(listed, NOW) == "Als Nächstes: Kino, heute um 18 Uhr 30."
    whole_day = {"ok": True, "termine": [_event("Ausflug", "2026-12-26", True)]}
    assert befehle.next_event_reply(whole_day, NOW) == "Als Nächstes: Ausflug, übermorgen."
    nothing = "In den nächsten zwei Wochen hast du keine Termine."
    assert befehle.next_event_reply({"ok": True, "termine": []}, NOW) == nothing
    assert befehle.next_event_reply({"ok": False, "fehler": "iCloud weg."}, NOW) == "iCloud weg."


def _service(tmp_path: Path) -> ChatService:
    settings = Settings(data_dir=tmp_path)
    model = TestModel(call_tools=[], custom_output_text="Modell")
    return build_service(settings, AuditLog(settings.audit_db_path), model, "test")


async def _say(service: ChatService, text: str) -> str:
    events = [e async for e in service.stream(text, channel="cli")]
    return "".join(str(getattr(e, "text", "")) for e in events)


@pytest.mark.anyio
async def test_only_one_matching_item_is_struck(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    service = _service(tmp_path)
    done: list[object] = []
    entries = [
        {"id": 1, "text": "Milch kaufen"}, {"id": 2, "text": "Milchreis kaufen"},
        {"id": 3, "text": "Brot und Butter kaufen"}, {"id": 4, "text": "Brötchen kaufen"},
        {"id": 5, "text": "Käse holen wir morgen"},
    ]  # fmt: skip

    async def read(_tool: str, _args: dict[str, Any], *_rest: object) -> Any:
        return {"ok": True, "eintraege": entries}

    async def write(tool: str, args: dict[str, Any]) -> Any:
        done.append((tool, args["id"]))
        return {"ok": True}

    monkeypatch.setattr(service.hub, "read_tool", read)
    monkeypatch.setattr(service.hub, "call_internal_args", write)
    assert await _say(service, "Streich Milch von der Einkaufsliste") == (
        "Milch ist von der Einkaufsliste gestrichen."
    )
    assert await _say(service, "Streich Br von der Einkaufsliste") == (
        "Dazu stehen mehrere Sachen auf der Einkaufsliste. Sag es genauer."
    )
    assert await _say(service, "Streich Käse von der Einkaufsliste") == (
        "Käse steht nicht auf der Einkaufsliste."
    )
    assert done == [("complete_note", 1)]


@pytest.mark.anyio
@pytest.mark.parametrize(
    ("answer", "said"),
    [({"ok": True}, "250 ml Wasser sind eingetragen."),
     (USER_DECLINED_MESSAGE, "Abgebrochen, es wurde nichts eingetragen."),
     ({"ok": False, "fehler": "App weg."}, "App weg."),
     (None, "Die Disziplin-App ist hier nicht eingerichtet oder gerade nicht erreichbar.")],
)  # fmt: skip
async def test_water_goes_through_the_question(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, answer: object, said: str
) -> None:
    service = _service(tmp_path)
    calls: list[object] = []

    async def confirmed(tool: str, args: dict[str, Any]) -> Any:
        calls.append((tool, args))
        return answer

    monkeypatch.setattr(service.hub, "call_confirmed", confirmed)
    assert await _say(service, "Trag ein Glas Wasser ein") == said
    assert calls == [("disziplin_wasser", {"ml": 250})]
