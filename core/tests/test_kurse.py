"""Wechselkurse der EZB (J-013): Werkzeug, feste Sätze ohne Modell, ehrliche Fehler."""

from pathlib import Path
from typing import Any

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import TextDelta, befehle, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass
from mcp_servers.kurse import server
from mcp_servers.kurse.server import KursError, exchange_data

XML = b"""<?xml version="1.0" encoding="UTF-8"?>
<gesmes:Envelope><Cube><Cube time='2026-12-23'>
<Cube currency='USD' rate='1.0678'/><Cube currency='JPY' rate='172.73'/>
<Cube currency='GBP' rate='0.8400'/><Cube currency='DKK' rate='7.4756'/>
</Cube></Cube></gesmes:Envelope>"""


@pytest.fixture(autouse=True)
def ecb(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "fetch", lambda: XML)


@pytest.mark.parametrize(
    ("amount", "source", "target", "result"),
    [
        (50, "Dollar", "Euro", 46.83),
        (1, "EUR", "usd", 1.0678),
        (100, "€", "Yen", 17273),
        (10, "Pfund", "Dollar", 12.71),  # über den Euro
        (5, "Euro", "Euro", 5),
        (1000, "Yen", "Euro", 5.79),
        (1, "Yen", "Euro", 0.0058),  # Kleines nicht auf 0,01 runden
        (100, "dänische Kronen", "Euro", 13.38),
    ],
)
def test_amounts_are_converted(amount: float, source: str, target: str, result: float) -> None:
    found = exchange_data(amount, source, target)
    assert found["ok"] is True and found["ergebnis"] == result
    assert found["stand"] == "2026-12-23" and "EZB" in found["quelle"]


@pytest.mark.parametrize(
    ("amount", "source", "target", "word"),
    [
        (1, "Bitcoin", "Euro", "Bitcoin"),
        (1, "Kronen", "Euro", "welche"),  # dänische, schwedische, norwegische ...
        (1, "DAX", "Euro", "DAX"),
        (-3, "Dollar", "Euro", "Betrag"),
        (float("nan"), "Dollar", "Euro", "Betrag"),
        (float("inf"), "Dollar", "Euro", "Betrag"),
        (1, "schwedische Kronen", "Euro", "SEK"),  # bekannt, aber heute nicht in der Liste
    ],
)
def test_unclear_wishes_are_said(amount: float, source: str, target: str, word: str) -> None:
    found = exchange_data(amount, source, target)
    assert found["ok"] is False and word in found["fehler"]


@pytest.mark.parametrize(
    "body",
    [
        b"",
        b"<html>Wartung</html>",
        XML.replace(b"1.0678", b"0"),
        XML.replace(b"1.0678", b"abc"),
        XML.replace(b"2026-12-23", b"heute"),
    ],
)
def test_a_broken_answer_never_becomes_a_rate(monkeypatch: pytest.MonkeyPatch, body: bytes) -> None:
    monkeypatch.setattr(server, "fetch", lambda: body)
    assert exchange_data(1, "Dollar", "Euro")["ok"] is False


def test_no_network_is_said(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken() -> bytes:
        raise KursError("Die EZB ist gerade nicht erreichbar.")

    monkeypatch.setattr(server, "fetch", broken)
    assert "nicht erreichbar" in exchange_data(1, "Dollar", "Euro")["fehler"]


@pytest.mark.parametrize(
    ("message", "amount", "source", "target"),
    [
        ("Wie steht der Dollar?", "", "dollar", "euro"),
        ("Jarvis, wie steht das Pfund gerade?", "", "pfund", "euro"),
        ("Wie ist der Dollarkurs?", "", "dollar", "euro"),
        ("Wechselkurs Yen", "", "yen", "euro"),
        ("Wie viel sind 50 Dollar in Euro?", "50", "dollar", "euro"),
        ("Was sind 20 Euro in Pfund?", "20", "euro", "pfund"),
        ("Wie viel Euro sind 12,50 Dollar?", "12.50", "dollar", "euro"),
        ("Rechne 1.500 Dollar in Euro um", "1500", "dollar", "euro"),
        ("Wie viel sind 50 Dollar?", "50", "dollar", "euro"),
        ("Wie viel sind 100 schwedische Kronen in Euro", "100", "schwedische kronen", "euro"),
        ("Wie viel ist ein Dollar in Euro?", "1", "dollar", "euro"),
        ("20 € in Dollar", "20", "euro", "dollar"),
    ],
)
def test_sentences(message: str, amount: str, source: str, target: str) -> None:
    found = befehle.parse_befehl(message)
    assert found is not None and found.befehl is befehle.Befehl.RATE
    assert (found.limit, found.text, found.to) == (amount, source, target)


@pytest.mark.parametrize(
    "message",
    [
        "Wie viel sind 3 Pfund in Kilo?",  # Gewicht
        "Wie viel sind 3 Pfund?",
        "Was kostet ein Pfund Kaffee?",
        "Soll ich jetzt Dollar kaufen?",  # Rat gibt es keinen festen
        "Wie steht der Dollar in fünf Jahren?",
        "Such mir Autos bis 5000 Euro",
        "Wie steht der DAX?",
        "Schreib 50 Dollar in die Notiz",
    ],
)
def test_other_sentences_stay_with_the_model(message: str) -> None:
    found = befehle.parse_befehl(message)
    assert found is None or found.befehl is not befehle.Befehl.RATE


def test_texts() -> None:
    asked = exchange_data(50, "Dollar", "Euro")
    text = befehle.rate_text(asked, amount=True)
    assert text == "50 US-Dollar sind 46,83 Euro (Kurs der EZB vom 23.12.2026)."
    text = befehle.rate_text(exchange_data(1, "Dollar", "Euro"), amount=False)
    assert text is not None
    assert "1 Euro sind 1,0678 US-Dollar" in text and "0,9365 Euro" in text
    big = befehle.rate_text(exchange_data(1500, "Euro", "Yen"), amount=True)
    assert big == "1.500 Euro sind 259.095 Yen (Kurs der EZB vom 23.12.2026)."
    failed = befehle.rate_text({"ok": False, "fehler": "Die EZB schweigt."}, amount=True)
    assert failed == "Die EZB schweigt."
    assert befehle.rate_text(None, amount=True) is None


def _service(tmp_path: Path, *, broken: bool = False, with_server: bool = True) -> Any:
    answer = "b''" if broken else repr(XML)
    fake = f"from mcp_servers.kurse import server; server.fetch = lambda: {answer}; server.main()"
    kurse = McpServerConfig(
        command="python", args=["-c", fake], tools={"exchange_rate": RiskClass.READ}
    )
    settings = Settings(
        data_dir=tmp_path / "data", mcp_servers={"kurse": kurse} if with_server else {}
    )
    model = TestModel(call_tools=[], custom_output_text="MODELL")
    return build_service(settings, AuditLog(settings.audit_db_path), model, "test")


async def _ask(service: Any, message: str) -> str:
    events = [e async for e in service.stream(message, channel="cli")]
    return "".join(e.text for e in events if isinstance(e, TextDelta))


@pytest.mark.anyio
async def test_the_sentence_is_answered_without_the_model(tmp_path: Path) -> None:
    reply = await _ask(_service(tmp_path), "Wie viel sind 50 Dollar in Euro?")
    assert reply == "50 US-Dollar sind 46,83 Euro (Kurs der EZB vom 23.12.2026)."


@pytest.mark.anyio
async def test_a_failure_is_said_and_never_guessed_by_the_model(tmp_path: Path) -> None:
    reply = await _ask(_service(tmp_path, broken=True), "Wie steht der Dollar?")
    assert "EZB" in reply and "MODELL" not in reply


@pytest.mark.anyio
async def test_without_the_server_the_model_answers(tmp_path: Path) -> None:
    assert await _ask(_service(tmp_path, with_server=False), "Wie steht der Dollar?") == "MODELL"
