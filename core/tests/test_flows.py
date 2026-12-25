"""M4.14 Vormachen: Aufnahme ohne Buchstaben, Ablage, Wiedergabe über run_steps, Start nur vom PC
und Not-Aus."""

import asyncio
import json
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ChatService, build_service
from jarvis_core.agent import recording as recording_module
from jarvis_core.api import create_app
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass
from jarvis_core.status import StatusEvent
from mcp_servers.input import flows, server
from mcp_servers.input.adapter import Window
from mcp_servers.input.record import FlowRecorder, finish
from tests.test_input_server import FakeInput

FAKE_RECORDER = str(Path(__file__).parent / "fake_recorder.py")
NOTE = Window(2, "Editor - Notiz.txt", "notepad.exe")
RECT = (100, 50, 900, 650)
NOW = datetime(2026, 11, 30, 23, 5)


def _type(recorder: FlowRecorder, text: str) -> None:
    for char in text.upper():
        recorder.key(NOTE, ord(char) if char != " " else 0x20, False, False, False, False)


def test_recorder_keeps_clicks_and_keys_but_never_letters() -> None:
    rec = FlowRecorder()
    rec.click(Window(1, "JARVIS HUD", "jarvis-hud.exe"), RECT, 300, 300, False, 0.0)  # eigenes
    rec.click(NOTE, RECT, 150, 90, False, 1.0)
    rec.click(NOTE, RECT, 151, 91, False, 1.2)  # zweimal schnell: Doppelklick
    _type(rec, "Geheim 123")
    rec.key(NOTE, 0x08, False, False, False, False)  # Korrektur gehört zum Text
    rec.key(NOTE, 0x51, True, True, False, False)  # AltGr+Q (@): Tippen, keine Kombination
    rec.key(NOTE, 0x53, True, False, False, False)  # Strg+S
    rec.key(NOTE, 0x09, False, False, True, False)  # Umschalt+Tab
    rec.key(NOTE, 0x52, False, False, False, True)  # Win+R: nie
    rec.key(NOTE, 0x52, True, True, False, False)  # Strg+Alt+R beendet die Aufnahme
    rec.wheel(NOTE, -1)
    rec.wheel(NOTE, -2)
    rec.click(Window(9, "Firefox", "firefox.exe"), RECT, 400, 400, True, 5.0)  # anderes Fenster
    rec.click(NOTE, RECT, 500, 500, True, 6.0)
    assert rec.steps == [
        {"aktion": "doppelklick", "x": 50, "y": 40},
        {"aktion": "tippen", "text": None},
        {"aktion": "tasten", "tasten": "strg+s"},
        {"aktion": "tasten", "tasten": "umschalt+tab"},
        {"aktion": "scrollen", "menge": -3},
        {"aktion": "rechtsklick", "x": 400, "y": 450},
    ]
    assert rec.skipped == 2 and rec.window == NOTE


def test_recording_stops_at_ten_steps(tmp_path: Path) -> None:
    rec = FlowRecorder()
    for n in range(12):
        rec.key(NOTE, 0x0D, False, False, False, False)
        assert rec.full == (n >= 9)
    assert len(rec.steps) == 10
    result = finish(rec, tmp_path, "", NOW)
    assert result == {
        "ok": True,
        "name": "Ablauf 2026-11-30 23-05",
        "schritte": 10,
        "nicht_aufgenommen": 2,
    }
    again = finish(rec, tmp_path, "", NOW)
    assert again["name"] == "Ablauf 2026-11-30 23-05 2"  # nie überschreiben
    assert finish(FlowRecorder(), tmp_path, "", NOW)["ok"] is False  # nichts aufgenommen


def test_flow_file_holds_no_typed_text(tmp_path: Path) -> None:
    rec = FlowRecorder()
    rec.click(NOTE, RECT, 150, 90, False, 0.0)
    _type(rec, "Passwort1")
    finish(rec, tmp_path, "Brief: speichern!", NOW)
    path = tmp_path / "Brief speichern.json"
    raw = path.read_text(encoding="utf-8")
    assert "PASSWORT" not in raw.upper() and json.loads(raw)["fenster"] == "Editor - Notiz.txt"
    assert flows.load(tmp_path, "brief speichern").placeholders == 1
    assert flows.rename(tmp_path, "Brief speichern", "Bericht") == "Bericht"
    with pytest.raises(flows.FlowError):
        flows.load(tmp_path, "Brief speichern")
    (tmp_path / "kaputt.json").write_text("{", encoding="utf-8")
    assert [f.name for f in flows.listing(tmp_path)] == ["Bericht"]


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> FakeInput:
    fake_input = FakeInput()
    fake_input.wins.insert(1, Window(6, "Neu.txt - Editor", "notepad.exe"))
    monkeypatch.setattr(server, "adapter", lambda: fake_input)
    monkeypatch.setattr(server, "STEP_PAUSE", 0.0)
    server.configure(marker=tmp_path / "not-aus", flow_dir=tmp_path / "ablaeufe")
    flow = flows.Flow(
        name="Brief",
        fenster="Alt.txt - Editor",  # anderes Dokument, gleiches Programm
        erstellt=NOW.isoformat(),
        schritte=[
            {"aktion": "klick", "x": 10, "y": 20},
            {"aktion": "tippen", "text": None},
            {"aktion": "tasten", "tasten": "strg+s"},
        ],
    )
    flows.save(tmp_path / "ablaeufe", flow)
    return fake_input


def test_play_asks_for_texts_and_runs_through_run_steps(fake: FakeInput) -> None:
    assert server.list_flows_data()["ablaeufe"] == [
        {"name": "Brief", "fenster": "Alt.txt - Editor", "schritte": 3, "texte": 1}
    ]
    missing = server.play_flow_data("Brief")
    assert missing["grund"] == "invalid_input" and "braucht 1 Text" in missing["fehler"]
    preview = server.preview_flow_data("", ["Hallo"])["vorschau"]
    assert preview.startswith("Ablauf „Brief“. Im Fenster „Neu.txt - Editor“")
    assert "Hallo" not in preview
    assert server.play_flow_data("brief", ["Hallo"])["ok"] is True
    assert fake.calls[0] == ("activate", 6)
    assert fake.calls[1:] == [
        ("click", 110, 70, "links", False),
        ("type", "Hallo"),
        ("press", [0x11, 0x53]),
    ]
    assert server.play_flow_data("Gibt es nicht")["grund"] == "not_found"
    assert server.rename_flow_data("Brief", "Brief")["ok"] is False


@pytest.mark.skipif(sys.platform == "win32", reason="unter Windows startet die Aufnahme wirklich")
def test_recorder_says_windows_only_elsewhere() -> None:
    import subprocess

    done = subprocess.run(
        [sys.executable, "-m", "mcp_servers.input.record"], capture_output=True, check=False
    )
    assert done.returncode == 2 and "Windows" in json.loads(done.stdout)["fehler"]


# ------------------------------------------------------------------ Core und API
def _settings(tmp_path: Path, with_input: bool = True) -> Settings:
    servers: dict[str, McpServerConfig] = {}
    if with_input:
        servers["input"] = McpServerConfig(
            command="python",
            args=["-m", "mcp_servers.input", "--ablaeufe", str(tmp_path / "ab")],
            tools={"run_steps": RiskClass.IRREVERSIBLE},
            eingabe=True,
        )
    return Settings(data_dir=tmp_path / "data", mcp_servers=servers)


def _audit(settings: Settings) -> list[str]:
    with sqlite3.connect(settings.audit_db_path) as conn:
        rows = conn.execute("SELECT status FROM audit WHERE tool = 'recording' ORDER BY id")
        return [row[0] for row in rows.fetchall()]


@pytest.fixture
def fake_recorder(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    monkeypatch.setattr(recording_module, "RECORD_COMMAND", [sys.executable, FAKE_RECORDER])
    monkeypatch.setenv("JARVIS_TEST_ARGS", str(tmp_path / "args.txt"))
    return tmp_path / "args.txt"


@pytest.mark.anyio
async def test_recording_start_stop_and_emergency_stop(tmp_path: Path, fake_recorder: Path) -> None:
    settings = _settings(tmp_path)
    service = build_service(settings, AuditLog(settings.audit_db_path), TestModel(), "t")
    with service.status.listen() as queue:
        await service.set_recording(True, "api")
        assert service.recording.running
        last = await service.set_recording(False, "api")
        assert last == {"ok": True, "name": "Ablauf Test", "schritte": 3, "nicht_aufgenommen": 1}
        args = await asyncio.to_thread(fake_recorder.read_text)
        assert args == f"--sekunden 120 --ordner {tmp_path / 'ab'}"
        await service.set_recording(True, "api")
        service.emergency_stop("api")
        for _ in range(100):
            if not service.recording.running and _audit(settings)[-1] != "on":
                break
            await asyncio.sleep(0.05)
        events: list[StatusEvent] = []
        while not queue.empty():
            events.append(queue.get_nowait())
    assert _audit(settings) == ["on", "saved", "on", "aborted"]
    assert [e.data["on"] for e in events if e.kind == "recording"] == [True, False, True, False]


def test_api_starts_only_on_the_pc_and_only_with_input_server(
    tmp_path: Path, fake_recorder: Path
) -> None:
    del fake_recorder
    app = create_app(_settings(tmp_path), TestModel(), "t")
    service: ChatService = app.state.service
    remote = TestClient(app, base_url="http://127.0.0.1", client=("100.64.0.7", 4000))
    assert remote.post("/v1/recording", json={"on": True}).status_code == 403
    with TestClient(app, base_url="http://127.0.0.1") as client:
        assert client.post("/v1/recording", json={"on": True}).json()["an"] is True
        assert client.post("/v1/recording", json={"on": True}).status_code == 409  # läuft schon
        answer = client.post("/v1/recording", json={"on": False}).json()
        assert answer["an"] is False and answer["letzte"]["schritte"] == 3
        assert not service.recording.running
    bare = create_app(_settings(tmp_path / "x", with_input=False), TestModel(), "t")
    with TestClient(bare, base_url="http://127.0.0.1") as client:
        response = client.post("/v1/recording", json={"on": True})
        assert response.status_code == 409 and "mcp_servers.input" in response.json()["detail"]


def test_other_devices_never_learn_the_window_title_of_a_flow(fake: FakeInput) -> None:
    afar = server.preview_flow_data("Brief", ["Hallo"])["vorschau_fern"]
    assert afar == "Ablauf „Brief“ mit 3 Schritten."
    fake.wins.clear()
    for failed in (server.preview_flow_data("Brief", ["x"]), server.play_flow_data("Brief", ["x"])):
        assert "Editor" in failed["fehler"] and "Editor" not in failed["fehler_fern"]
