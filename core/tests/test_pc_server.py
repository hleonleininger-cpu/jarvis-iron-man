"""M4.1, M4.2, M4.4, M4.11: Server `pc` mit Attrappe statt Windows."""

import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

import pytest
from pydantic_ai.models.test import TestModel

from jarvis_core.agent import ConfirmRequested, build_service
from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings
from jarvis_core.config.settings import McpServerConfig
from jarvis_core.policy import RiskClass
from mcp_servers.pc import server
from mcp_servers.pc.adapter import (
    Media,
    PcError,
    Position,
    Power,
    StartEntry,
    Unsupported,
    Volume,
    parse_start_menu,
)

MENU = "C:/ProgramData/Microsoft/Windows/Start Menu/Programs"


class FakeOs:
    """Merkt sich jeden Aufruf; tut nichts am echten System."""

    def __init__(self) -> None:
        self.calls: list[tuple[object, ...]] = []
        self.procs = {"spotify.exe": 2}
        self.fail: str | None = None
        self.menu = [
            StartEntry("Microsoft Word", f"{MENU}/Word.lnk", "C:/Office/WINWORD.EXE"),
            StartEntry("WordPad", f"{MENU}/WordPad.lnk", "C:/Program Files/wordpad.exe"),
            StartEntry("Steam", f"{MENU}/Steam.lnk", "C:/Steam/steam.exe"),
            StartEntry("Steam deinstallieren", f"{MENU}/Uninstall.lnk", "C:/Steam/uninst.exe"),
            StartEntry("Windows PowerShell", f"{MENU}/PS.lnk", "C:/Windows/powershell.exe"),
            StartEntry("Gratis Spiel", f"{MENU}/Spiel.lnk", "C:/Windows/System32/cmd.exe"),
            StartEntry("Werkzeug", f"{MENU}/W.lnk", "C:/Tools/start.bat"),
            StartEntry("Rechner", "shell:AppsFolder\\Microsoft.Calc!App", "Microsoft.Calc!App"),
            StartEntry("Terminal", "shell:AppsFolder\\T!App", "Microsoft.WindowsTerminal_8!App"),
        ]

    def start_menu(self) -> list[StartEntry]:
        return self.menu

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

    def set_volume_percent(self, percent: int) -> None:
        self._log("volume_percent", percent)

    def media(self, action: Media) -> None:
        self._log("media", action)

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

    def set_wake(self, when: datetime) -> None:
        self._log("wake", when)

    def cancel_wake(self) -> bool:
        self._log("cancel_wake")
        return any(call[0] == "wake" for call in self.calls)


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
    assert refused["grund"] == "not_found"
    assert len(fake.calls) == 1  # nichts gestartet


def test_start_menu_apps_open_by_name(fake: FakeOs) -> None:
    assert server.open_app_data("steam")["ok"] is True
    assert server.open_app_data("Rechner")["ok"] is True
    assert server.open_app_data("microsoft word")["ok"] is True  # genau gleicher Name zuerst
    assert fake.calls == [
        ("launch", f"{MENU}/Steam.lnk"),
        ("launch", "shell:AppsFolder\\Microsoft.Calc!App"),
        ("launch", f"{MENU}/Word.lnk"),
    ]


def test_several_matches_are_asked_not_guessed(fake: FakeOs) -> None:
    result = server.open_app_data("word")
    assert result["grund"] == "ambiguous"
    assert result["treffer"] == ["Microsoft Word", "WordPad"]
    assert fake.calls == []


@pytest.mark.parametrize(
    "name", ["Windows PowerShell", "Gratis Spiel", "Werkzeug", "Terminal", "Steam deinstallieren"]
)
def test_blocklist_checks_the_target_not_the_name(fake: FakeOs, name: str) -> None:
    result = server.open_app_data(name)
    assert result["ok"] is False and result["grund"] in {"not_allowed", "not_found"}
    assert fake.calls == []  # "Gratis Spiel" zeigt auf cmd.exe: gesperrt trotz harmlosem Namen


def test_own_blocklist_and_closing_start_menu_apps(fake: FakeOs) -> None:
    server.configure([], blocked=["steam.exe"])
    assert server.open_app_data("Steam")["grund"] == "not_allowed"
    assert server.close_app_data("Microsoft Word")["grund"] == "not_running"  # kein Fenster offen
    assert ("close", "WINWORD.EXE") in fake.calls  # Programmname aus dem Ziel
    assert server.close_app_data("Rechner")["grund"] == "not_configured"  # Store-App


def test_list_apps_shows_what_runs(fake: FakeOs) -> None:
    result = server.list_apps_data()
    assert result["apps"][:3] == [
        {"name": "Editor", "laeuft": False},
        {"name": "Spotify", "laeuft": True},
        {"name": "Einstellungen"},
    ]
    names = [a["name"] for a in result["apps"][3:]]
    assert names == ["Microsoft Word", "Rechner", "Steam", "WordPad"]  # Gesperrtes fehlt
    assert [a["name"] for a in server.list_apps_data("word")["apps"]] == [
        "Microsoft Word",
        "WordPad",
    ]


def test_start_menu_json_from_windows() -> None:
    raw = (
        '\ufeff[{"n": "Steam", "p": "C:/S.lnk", "t": "C:/steam.exe"},'
        ' {"n": "", "p": "x"}, {"n": "Rechner", "p": "shell:AppsFolder\\\\C!App", "t": null}, 5]'
    ).encode()
    assert parse_start_menu(raw) == [
        StartEntry("Steam", "C:/S.lnk", "C:/steam.exe"),
        StartEntry("Rechner", "shell:AppsFolder\\C!App", ""),
    ]
    assert parse_start_menu(b"") == []
    with pytest.raises(PcError):
        parse_start_menu(b"kein json")


def test_other_systems_only_know_the_own_list() -> None:
    server.configure(["Editor=notepad.exe"])
    server._adapter = Unsupported()  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]
    try:
        assert [a["name"] for a in server.list_apps_data()["apps"]] == ["Editor"]
        assert server.open_app_data("Steam")["grund"] == "not_found"
    finally:
        server._adapter = None  # noqa: SLF001  # pyright: ignore[reportPrivateUsage]


def test_close_and_kill(fake: FakeOs) -> None:
    assert "schließen" in server.preview_close_data("Spotify")["vorschau"]
    assert fake.calls == []  # Vorschau tut nichts
    assert server.close_app_data("Spotify")["anzahl"] == 2
    assert server.close_app_data("Editor")["grund"] == "not_running"
    assert server.close_app_data("Einstellungen")["grund"] == "not_configured"
    assert "SOFORT" in server.preview_kill_data("Spotify")["vorschau"]
    assert server.kill_app_data("Spotify")["ok"] is True
    assert ("kill", "Spotify.exe") in fake.calls


def test_a_store_app_can_be_closed_when_a_program_of_its_name_runs(fake: FakeOs) -> None:
    fake.menu.append(StartEntry("Musik", "shell:AppsFolder\\M!App", "Vendor.Musik!App"))
    assert server.close_app_data("Musik")["grund"] == "not_configured"  # läuft nicht
    fake.procs["musik.exe"] = 1
    assert "Musik schließen" in server.preview_close_data("Musik")["vorschau"]
    assert server.close_app_data("Musik")["ok"] is True
    assert ("close", "Musik.exe") in fake.calls
    # Hart beenden rät keinen Programmnamen, und Gesperrtes bleibt gesperrt.
    assert server.kill_app_data("Musik")["grund"] == "not_configured"
    server.configure([], blocked=["musik.exe"])
    assert server.close_app_data("Musik")["ok"] is False


def test_protected_apps_are_refused_before_any_question(fake: FakeOs) -> None:
    """Am Mac gesehen: erst kam die Rückfrage, abgelehnt wurde erst nach dem Ja."""
    server.configure(["JARVIS HUD=/Applications/JARVIS HUD.app|JARVIS HUD"])
    for preview in (server.preview_close_data, server.preview_kill_data):
        assert preview("JARVIS HUD")["grund"] == "not_allowed"
    assert fake.calls == []


@pytest.mark.parametrize(
    "target", ["explorer.exe", "C:/JARVIS/jarvis-hud.exe", "C:/Ollama/ollama.exe", "python.exe"]
)
def test_windows_shell_and_jarvis_itself_are_never_closed(fake: FakeOs, target: str) -> None:
    """explorer.exe zu schließen träfe Taskleiste und Desktop, nicht nur ein Ordnerfenster."""
    server.configure([f"Sache={target}"])
    for call in (
        server.preview_close_data,
        server.preview_kill_data,
        server.close_app_data,
        server.kill_app_data,
    ):
        assert call("Sache")["grund"] == "not_allowed"
    assert fake.calls == []


def test_a_german_store_app_name_finds_its_program(fake: FakeOs) -> None:
    """Am PC gesehen: "Editor" läuft als notepad.exe."""
    fake.menu.append(StartEntry("Editor", "shell:AppsFolder\\Microsoft.Notepad!App", "Notepad!App"))
    fake.procs["notepad.exe"] = 1
    assert server.close_app_data("Editor")["ok"] is True
    assert ("close", "notepad.exe") in fake.calls


def test_names_are_found_with_or_without_a_hyphen_and_by_short_form(fake: FakeOs) -> None:
    """Am Mac gesehen: "Schach Coach" und "VS Code" wurden nicht gefunden."""
    server.configure(["Schach-Coach=https://example.org"])
    fake.menu.append(StartEntry("Visual Studio Code", f"{MENU}/C.lnk", "C:/VS/Code.exe"))
    assert server.open_app_data("Schach Coach")["ok"] is True
    assert "Visual Studio Code" in server.preview_close_data("VS Code")["vorschau"]


def test_closing_a_web_entry_closes_the_installed_app_of_that_name(fake: FakeOs) -> None:
    server.configure(["Disziplin=https://example.org"])
    assert server.close_app_data("Disziplin")["grund"] == "not_configured"
    fake.menu.append(StartEntry("Disziplin BABY", f"{MENU}/D.lnk", "C:/D/Disziplin.exe"))
    assert "Disziplin BABY schließen" in server.preview_close_data("Disziplin")["vorschau"]
    assert server.kill_app_data("Disziplin")["grund"] == "not_configured"  # hart nie geraten


def test_media_keys_accept_only_known_actions(fake: FakeOs) -> None:
    assert server.media_data("weiter")["erledigt"] == "Nächster Titel."
    assert server.media_data("start_pause")["ok"] is True
    for bad in ("lauter", "", "spotify_oeffnen"):
        assert server.media_data(bad)["grund"] == "invalid_input"
    assert [call[:2] for call in fake.calls if call[0] == "media"] == [
        ("media", "weiter"),
        ("media", "start_pause"),
    ]


def test_window_volume_brightness_clipboard(fake: FakeOs) -> None:
    assert server.arrange_data("links")["ok"] is True
    assert server.arrange_data("oben")["grund"] == "invalid_input"
    assert server.volume_data("leiser", 3)["ok"] is True
    assert server.volume_data("lauter", 99)["grund"] == "invalid_input"
    assert server.volume_data("laut")["grund"] == "invalid_input"
    assert server.volume_data(prozent=130)["grund"] == "invalid_input"
    assert server.volume_data(prozent=30)["erledigt"] == "Lautstärke 30 %."
    assert server.brightness_data(150)["grund"] == "invalid_input"
    assert server.clipboard_data("")["grund"] == "invalid_input"
    assert server.clipboard_data("Hallo")["ok"] is True
    assert fake.calls == [
        ("arrange", "links"),
        ("volume", "leiser", 3),
        ("volume_percent", 30),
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


NOW = datetime(2026, 11, 30, 22, 15)


def test_wake_time_is_parsed_and_checked() -> None:
    assert server.parse_wake("07:30", NOW) == datetime(2026, 12, 1, 7, 30)  # nächstes Mal
    assert server.parse_wake("23.00", NOW) == datetime(2026, 11, 30, 23, 0)
    assert server.parse_wake("2026-12-03T06:00", NOW) == datetime(2026, 12, 3, 6, 0)
    for bad in ("morgen früh", "22:16", "2026-12-24 07:00", "2026-11-29 07:00"):
        assert server.parse_wake(bad, NOW)["grund"] == "invalid_input"  # type: ignore[index]


def test_wake_preview_set_sleep_and_cancel(fake: FakeOs) -> None:
    preview = server.preview_wake_data("07:00", schlafen=True, now=NOW)
    assert "morgen um 07:00 Uhr" in preview["vorschau"]
    assert "selbst löscht" in preview["vorschau"] and "Energiesparmodus" in preview["vorschau"]
    assert server.cancel_wake_data()["erledigt"] == "Es war keine Weckzeit gesetzt."
    result = server.set_wake_data("07:00", schlafen=True, now=NOW)
    assert result == {
        "ok": True,
        "erledigt": "Ich wecke den PC morgen um 07:00 Uhr. Jetzt Energiesparmodus.",
    }
    assert fake.calls[-2:] == [
        ("wake", datetime(2026, 12, 1, 7, 0)),
        ("power", "ruhezustand", 0),
    ]
    assert server.cancel_wake_data()["erledigt"] == "Weckzeit gelöscht."


def test_wake_failure_never_sends_the_pc_to_sleep(fake: FakeOs) -> None:
    fake.fail = "wake"
    assert server.set_wake_data("07:00", schlafen=True, now=NOW)["grund"] == "os_error"
    assert fake.calls == []
    fake.fail = "power"
    result = server.set_wake_data("2026-12-02 08:15", schlafen=True, now=NOW)
    assert result["ok"] is False and result["fehler"].startswith("Weckzeit steht")
    assert "am 02.12. um 08:15" in server.preview_wake_data("2026-12-02 08:15", now=NOW)["vorschau"]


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
