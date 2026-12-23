"""M4.9, M4.10, M4.13: Systemmonitor, Warnungen und Umrechnungen (Server `system`)."""

from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import TextDelta, ToolUsed, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.evals.runner import eval_servers
from mcp_servers.system import monitor, server
from mcp_servers.system.convert import convert


# ------------------------------------------------------------------------------ Umrechnungen
@pytest.mark.parametrize(
    ("value", "source", "target", "expected"),
    [
        (5, "Meilen", "km", 8.047),
        (1, "km", "m", 1000.0),
        (100, "°C", "°F", 212.0),
        (32, "Fahrenheit", "Celsius", 0.0),
        (0, "C", "K", 273.15),
        (1, "kg", "Pfund", 2.0),
        (1, "lb", "g", 453.6),
        (2.5, "Liter", "ml", 2500.0),
        (100, "km/h", "mph", 62.14),
        (90, "Minuten", "Stunden", 1.5),
        (1, "GiB", "MB", 1074.0),
        (1, "ha", "m²", 10000.0),
        (12, "Zoll", "cm", 30.48),
    ],
)
def test_convert(value: float, source: str, target: str, expected: float) -> None:
    assert convert(value, source, target) == pytest.approx(expected, rel=1e-3)  # pyright: ignore[reportUnknownMemberType]


def test_convert_refuses_nonsense() -> None:
    with pytest.raises(ValueError, match="nicht in"):
        convert(1, "km", "kg")
    with pytest.raises(ValueError, match="kenne ich nicht"):
        convert(1, "Ellen", "m")
    with pytest.raises(ValueError, match="passen nicht"):
        convert(1, "°C", "m")
    result = server.convert_data(3, "Furlong", "m")
    assert result["ok"] is False and "Furlong" in result["fehler"]


def test_convert_data_has_readable_text() -> None:
    result = server.convert_data(5, "Meilen", "km")
    assert result == {"ok": True, "ergebnis": 8.047, "text": "5 Meilen = 8.047 km"}


# ------------------------------------------------------------------------ Monitor, Warnungen
def test_status_has_all_parts_and_only_plain_values() -> None:
    status = server.status_data()
    assert status["ok"] is True
    assert 0 <= status["cpu"]["last_prozent"] <= 100
    assert status["ram"]["gesamt_gb"] > 0
    assert isinstance(status["festplatten"], list) and isinstance(status["warnungen"], list)
    assert "aktive_verbindungen" in status["netz"]
    assert status["akku"] is None or set(status["akku"]) == {"prozent", "laedt"}


def test_missing_values_are_explained_not_guessed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(monitor, "_battery", lambda: None)
    monkeypatch.setattr(monitor, "_cpu_temperature", lambda: None)
    status = server.status_data()
    assert status["akku"] is None and status["cpu_temperatur"] is None
    assert any("keine Daten" in hint for hint in status["hinweise"])


def _status(**parts: object) -> dict[str, object]:
    base: dict[str, object] = {
        "festplatten": [{"laufwerk": "C:\\", "frei_gb": 200.0, "belegt_prozent": 60}],
        "ram": {"belegt_prozent": 50},
        "akku": None,
        "cpu_temperatur": None,
    }
    return base | parts


def test_no_warnings_when_all_is_fine() -> None:
    assert monitor.warnings_for(_status()) == []


def test_warnings_for_each_problem() -> None:
    status = _status(
        festplatten=[
            {"laufwerk": "C:\\", "frei_gb": 2.1, "belegt_prozent": 98},
            # große Platte mit wenig Prozent, aber noch vielen GB frei: keine Warnung
            {"laufwerk": "D:\\", "frei_gb": 150.0, "belegt_prozent": 96},
        ],
        ram={"belegt_prozent": 95},
        akku={"prozent": 9, "laedt": False},
        cpu_temperatur=95.0,
    )
    kinds = [w.kind for w in monitor.warnings_for(status)]
    assert kinds == ["speicher", "ram", "akku", "temperatur"]
    assert "C:\\" in monitor.warnings_for(status)[0].text


def test_charging_battery_is_no_warning() -> None:
    assert monitor.warnings_for(_status(akku={"prozent": 5, "laedt": True})) == []


def test_unreadable_drive_is_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(_path: str) -> None:
        raise PermissionError("Laufwerk nicht bereit")

    monkeypatch.setattr(monitor.psutil, "disk_usage", broken)
    assert monitor.read_status(cpu_interval=None)["festplatten"] == []


# ------------------------------------------------------------- über Agent, Policy und Audit
@pytest.mark.anyio
async def test_status_and_convert_run_without_asking(tmp_path: Path) -> None:
    servers = {"system": eval_servers(tmp_path / "w.jsonl")["system"]}
    settings = Settings(data_dir=tmp_path / "data", mcp_servers=servers)
    model = TestModel(call_tools=["system_status", "convert_units"])
    service = build_service(settings, AuditLog(settings.audit_db_path), model, "test")
    events = [e async for e in service.stream("Wie geht es dem System?", channel="cli")]
    used = [e.name for e in events if isinstance(e, ToolUsed)]
    assert used == ["system_status", "convert_units"]
    assert any(isinstance(e, TextDelta) for e in events)


def test_status_names_the_device_and_its_scope() -> None:
    status = server.status_data()
    assert status["geraet"] in status["gilt_fuer"] and "anderen Rechner" in status["gilt_fuer"]
