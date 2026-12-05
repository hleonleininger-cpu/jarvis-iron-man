"""M4.10: Systemwarnungen kommen aktiv, je Warnung einmal (Masters Entscheidung 29.11.)."""

from typing import Any

import pytest

from mcp_servers.system import server

FULL: dict[str, Any] = {
    "festplatten": [{"laufwerk": "C:", "frei_gb": 2.0, "belegt_prozent": 99.0}],
    "ram": {"belegt_prozent": 95},
}
FINE: dict[str, Any] = {"festplatten": [], "ram": {"belegt_prozent": 40}}


@pytest.fixture(autouse=True)
def fresh_state(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_reported", {})
    monkeypatch.setattr(server, "_last_check", None)


def texts(status: dict[str, Any], now: float) -> list[str]:
    result = server.take_warnings_data(lambda: status, now)
    return [entry["text"] for entry in result["erinnerungen"]]


def test_each_warning_once_until_it_was_gone_for_a_while() -> None:
    assert texts(FULL, 0) == [
        "Warnung: Laufwerk C: ist fast voll (2.0 GB frei).",
        "Warnung: Arbeitsspeicher zu 95 % belegt.",
    ]
    assert texts(FULL, 60) == []  # besteht noch: nicht wiederholen
    assert texts(FINE, 120) == []
    assert texts(FULL, 180) == []  # kurz weg und wieder da: kein Flattern
    for minute in range(4, 16):
        assert texts(FINE, minute * 60) == []
    assert len(texts(FULL, 16 * 60)) == 2  # zehn Minuten weg: darf wieder kommen


def test_measures_at_most_once_a_minute_and_survives_errors() -> None:
    assert len(texts(FULL, 0)) == 2
    server._reported.clear()  # pyright: ignore[reportPrivateUsage]
    assert texts(FULL, 30) == []  # zu früh: nicht gemessen

    def broken() -> dict[str, Any]:
        raise OSError("kaputt")

    assert server.take_warnings_data(broken, 100) == {"ok": True, "erinnerungen": []}


def test_entries_match_the_reminder_format() -> None:
    from jarvis_core.agent.reminders import parse_reminders

    data = server.take_warnings_data(lambda: FULL, 0)
    assert [r.text for r in parse_reminders(data)] == [e["text"] for e in data["erinnerungen"]]
