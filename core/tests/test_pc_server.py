"""M4.1, M4.2, M4.4, M4.11: Server `pc` mit Attrappe statt Windows."""

import sqlite3
from contextlib import closing
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass
from mcp_servers.pc import server
from mcp_servers.pc.adapter import PcError, Position, Power, Unsupported, Volume


class FakeOs:
    """Merkt sich jeden Aufruf; tut nichts am echten System."""

    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.procs = {"spotify.exe": 2}
        self.fail: str | None = None

    def _log(self, *call: object) -> None:
        if self.fail == call[0]:
            raise PcError("geht nicht")
        self.calls.append(call)

    def running(self, exe: str) -> int:
        return self.procs.get(exe.casefold(), 0)

    def launch(self, target: str) -> None:
        self._log("launch", target)

    def close(self, exe: str) -> int:
        self._log("close", exe)
        return self.running(exe)

    def kill(self, exe: str) -> int:
        self._log("kill", exe)
        return self.running(exe)

    def arrange(self, position: Position) -> None:
        self._log("arrange", position)

    def volume(self, action: Volume, steps: int) -> None:
        self._log("volume", action, steps)

    def brightness(self, percent: int) -> None:
        self._log("brightness", percent)

    def set_clipboard(self, text: str) -> None:
        self._log("clipboard", text)

    def lock(self) -> None:
        self._log("lock")

    def power(self, action: Power, seconds: int) -> None:
        self._log("power", action, seconds)

    def cancel_shutdown(self) -> None:
        self._log("cancel")


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> FakeOs:
    os_fake = FakeOs()
    monkeypatch.setattr(server, "adapter", lambda: os_fake)
    server.configure(
        [
            "Editor=notepad.exe",
            "Spotify=C:/Users/x/Spotify.lnk|Spotify.exe",
            "Einstellungen=ms-settings:",
        ]
    )
    return os_fake


def test_app_list_entries() -> None:
    assert server.parse_app("Editor=C:\\Windows\\notepad.exe").exe == "notepad.exe"
    assert server.parse_app("Spotify = a.lnk | Spotify.exe").exe == "Spotify.exe"
    assert server.parse_app("Einstellungen=ms-settings:").exe is None
    for bad in ["ohne Gleichheitszeichen", "=leer.exe", "Name="]:
        with pytest.raises(ValueError, match="ungültig"):
            server.parse_app(bad)


def test_only_listed_apps_open(fake: FakeOs) -> None:
    assert server.open_app_data("spotify")["ok"] is True
    assert fake.calls == [("launch", "C:/Users/x/Spotify.lnk")]
    refused = server.open_app_data("cmd.exe /c del *")
    assert refused["grund"] == "not_allowed" and "Editor" in refused["fehler"]
    assert len(fake.calls) == 1  # nichts gestartet


def test_list_apps_shows_what_runs(fake: FakeOs) -> None:
    apps = server.list_apps_data()["apps"]
    assert apps == [
        {"name": "Editor", "laeuft": False},
        {"name": "Spotify", "laeuft": True},
        {"name": "Einstellungen"},
    ]


def test_close_and_kill(fake: FakeOs) -> None:
    assert "schließen" in server.preview_close_data("Spotify")["vorschau"]
    assert fake.calls == []  # Vorschau tut nichts
    assert server.close_app_data("Spotify")["anzahl"] == 2
    assert server.close_app_data("Editor")["grund"] == "not_running"
    assert server.close_app_data("Einstellungen")["grund"] == "not_configured"
    assert "SOFORT" in server.preview_kill_data("Spotify")["vorschau"]
    assert server.kill_app_data("Spotify")["ok"] is True
    assert ("kill", "Spotify.exe") in fake.calls


def test_window_volume_brightness_clipboard(fake: FakeOs) -> None:
    assert server.arrange_data("links")["ok"] is True
    assert server.arrange_data("oben")["grund"] == "invalid_input"
    assert server.volume_data("leiser", 3)["ok"] is True
    assert server.volume_data("lauter", 99)["grund"] == "invalid_input"
    assert server.volume_data("laut")["grund"] == "invalid_input"
    assert server.brightness_data(150)["grund"] == "invalid_input"
    assert server.clipboard_data("")["grund"] == "invalid_input"
    assert server.clipboard_data("Hallo")["ok"] is True
    assert fake.calls == [
        ("arrange", "links"),
        ("volume", "leiser", 3),
        ("clipboard", "Hallo"),
    ]


def test_os_errors_become_honest_messages(fake: FakeOs) -> None:
    fake.fail = "brightness"
    result = server.brightness_data(50)
    assert result == {"ok": False, "fehler": "geht nicht", "grund": "os_error"}


def test_shutdown_always_has_a_grace_period(fake: FakeOs) -> None:
    preview = server.preview_shutdown_data(neustart=True, sekunden=120)
    assert "120 Sekunden neu starten" in preview["vorschau"]
    assert server.shutdown_data(sekunden=5)["grund"] == "invalid_input"  # zu kurz zum Abbrechen
    assert server.shutdown_data()["ok"] is True
    assert server.cancel_shutdown_data()["ok"] is True
    assert server.sleep_data()["ok"] is True
    assert server.lock_data()["ok"] is True
    assert fake.calls == [
        ("power", "herunterfahren", 60),
        ("cancel",),
        ("power", "ruhezustand", 0),
        ("lock",),
    ]


def test_other_systems_say_windows_only() -> None:
    with pytest.raises(PcError, match="Windows"):
        Unsupported().lock()


# ------------------------------------------------------------------- über die Policy
PC = McpServerConfig(
    command="python",
    args=["-m", "mcp_servers.pc", "--app", "Editor=notepad.exe"],
    tools={
        "list_apps": RiskClass.READ,
        "open_app": RiskClass.WRITE_LOCAL,
        "close_app": RiskClass.WRITE_REVERSIBLE,
        "kill_app": RiskClass.IRREVERSIBLE,
        "sleep_pc": RiskClass.WRITE_REVERSIBLE,
        "shutdown_pc": RiskClass.IRREVERSIBLE,
    },
    previews={
        "close_app": "preview_close_app",
        "kill_app": "preview_kill_app",
        "sleep_pc": "preview_sleep_pc",
        "shutdown_pc": "preview_shutdown_pc",
    },
)


@pytest.mark.anyio
@pytest.mark.parametrize("tool", ["sleep_pc", "list_apps"])
async def test_policy_asks_before_sleep_but_not_for_reading(tmp_path: Path, tool: str) -> None:
    settings = Settings(data_dir=tmp_path / "data", mcp_servers={"pc": PC})
    service = build_service(
        settings, AuditLog(settings.audit_db_path), TestModel(call_tools=[tool]), "test"
    )
    async for event in service.stream("Ruhezustand", channel="cli"):
        if isinstance(event, ConfirmRequested):
            assert event.preview == "PC in den Energiesparmodus schicken."
            service.broker.resolve(event.id, False)  # Nein: nichts passiert
    with closing(sqlite3.connect(settings.audit_db_path)) as conn:
        rows = conn.execute(
            "SELECT tool, decision FROM audit WHERE tool IS NOT NULL ORDER BY id"
        ).fetchall()
    assert rows[0] == (tool, "CONFIRM" if tool == "sleep_pc" else "ALLOW")


def test_emergency_stop_aborts_a_pending_shutdown(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess

    from jarvis_core.hardware import power

    started: list[list[str]] = []

    def fake_popen(args: list[str], **_kwargs: object) -> None:
        started.append(args)

    monkeypatch.setattr(subprocess, "Popen", fake_popen)
    assert power.abort_pending_shutdown("linux") is False and started == []
    assert power.abort_pending_shutdown("win32") is True
    assert started == [["shutdown.exe", "/a"]]
