"""M15.4: Mac-Teil des Servers `pc` mit Attrappe statt osascript (läuft auf jedem System)."""

from pathlib import Path

import pytest

from mcp_servers.pc import server
from mcp_servers.pc.adapter import PcError
from mcp_servers.pc.mac import MacAdapter


class Recorder:
    def __init__(self, answers: dict[str, str] | None = None) -> None:
        self.calls: list[tuple[list[str], str | None]] = []
        self.answers = answers or {}

    def __call__(self, args: list[str], stdin: str | None = None) -> str:
        self.calls.append((args, stdin))
        joined = " ".join(args)
        return next((v for k, v in self.answers.items() if k in joined), "")

    def last_script(self) -> str:
        args = self.calls[-1][0]
        return "\n".join(args[i + 1] for i, a in enumerate(args) if a == "-e")

    def last_argv(self) -> list[str]:
        args = self.calls[-1][0]
        last_e = max(i for i, a in enumerate(args) if a == "-e")
        assert args[last_e + 2] == "--"  # Optionen enden vor den Werten (negative Zahlen)
        return args[last_e + 3 :]


def mac(answers: dict[str, str] | None = None) -> tuple[MacAdapter, Recorder]:
    recorder = Recorder(answers)
    return MacAdapter(folders=(), runner=recorder), recorder


def test_names_travel_as_arguments_never_inside_the_script() -> None:
    adapter, rec = mac({"count": "1"})
    assert adapter.close('Safari" to quit --') == 1
    quit_call = rec.calls[-1]
    assert quit_call[0][0] == "/usr/bin/osascript"
    assert "Safari" not in rec.last_script()
    assert rec.last_argv() == ['Safari" to quit --']


def test_close_skips_the_quit_when_the_app_is_not_running() -> None:
    adapter, rec = mac({"count": "0"})
    assert adapter.close("Notizen") == 0
    assert all("quit" not in " ".join(c[0]) for c in rec.calls)


def test_system_and_own_ui_are_protected() -> None:
    adapter, rec = mac()
    for name in ("Finder", "JARVIS HUD", "loginwindow"):
        with pytest.raises(PcError):
            adapter.close(name)
        with pytest.raises(PcError):
            adapter.kill(name)
    assert rec.calls == []


def test_kill_uses_killall_with_one_argument() -> None:
    adapter, rec = mac({"count": "2"})
    assert adapter.kill("Spotify") == 2
    assert rec.calls[-1] == (["/usr/bin/killall", "Spotify"], None)


def test_volume_steps_and_percent_are_clamped() -> None:
    adapter, rec = mac()
    adapter.volume("lauter", 2)
    assert rec.last_argv() == ["12"]
    adapter.volume("leiser", 1)
    assert rec.last_argv() == ["-6"]
    adapter.set_volume_percent(250)
    assert rec.last_argv() == ["100"]
    adapter.set_volume_percent(-5)
    assert rec.last_argv() == ["0"]
    adapter.volume("stumm", 1)
    assert "muted" in rec.last_script()


def test_volume_script_avoids_the_invalid_max_min_form() -> None:
    """Am echten Mac (15.12.) ein Syntaxfehler: `max 0 of min 100 of level` gibt es nicht."""
    adapter, rec = mac()
    adapter.volume("lauter", 1)
    script = rec.last_script()
    assert "max 0 of min" not in script
    assert "if level > 100 then set level to 100" in script


def test_media_goes_to_the_running_player_or_says_so() -> None:
    adapter, rec = mac({"count": "0"})
    with pytest.raises(PcError):
        adapter.media("start_pause")
    adapter, rec = mac({"count": "1"})
    adapter.media("weiter")
    assert rec.last_argv() == ["Spotify"] and "next track" in rec.last_script()


def test_arrange_halves_the_screen() -> None:
    adapter, rec = mac({"bounds": "0, 0, 1440, 900"})
    adapter.arrange("links")
    assert rec.last_argv() == ["0", "720", "900"]
    adapter.arrange("rechts")
    assert rec.last_argv() == ["720", "720", "900"]
    adapter.arrange("maximieren")
    assert rec.last_argv() == ["0", "1440", "900"]
    adapter.arrange("minimieren")
    assert "AXMinimized" in rec.last_script() and "to true" in rec.last_script()


def test_clipboard_text_goes_through_stdin_not_the_command_line() -> None:
    adapter, rec = mac()
    adapter.set_clipboard("geheim; rm -rf")
    assert rec.calls[-1] == (["/usr/bin/pbcopy"], "geheim; rm -rf")


def test_only_sleep_is_possible_and_the_rest_says_so() -> None:
    adapter, rec = mac()
    adapter.power("ruhezustand", 0)
    assert rec.calls[-1][0] == ["/usr/bin/pmset", "sleepnow"]
    for action in ("herunterfahren", "neustart"):
        with pytest.raises(PcError):
            adapter.power(action, 30)  # pyright: ignore[reportArgumentType]
    with pytest.raises(PcError, match="Mac"):
        adapter.brightness(50)


def test_server_knows_the_process_name_of_a_mac_app(tmp_path: Path) -> None:
    (tmp_path / "Safari.app").mkdir()
    recorder = Recorder({"count": "1"})
    server._adapter = MacAdapter(folders=(tmp_path,), runner=recorder)  # pyright: ignore[reportPrivateUsage]
    try:
        server.configure([])
        found = server._find("Safari")  # pyright: ignore[reportPrivateUsage]
        assert not isinstance(found, dict) and found.exe == "Safari"
        result = server.close_app_data("Safari")
        assert result["ok"] is True and result["anzahl"] == 1
        assert recorder.last_argv() == ["Safari"] and "quit" in recorder.last_script()
    finally:
        server._adapter = None  # pyright: ignore[reportPrivateUsage]


@pytest.mark.parametrize(
    ("stem", "said"),
    [
        ("Calculator", "Taschenrechner"),
        ("System Settings", "Systemeinstellungen"),
        ("Shortcuts", "Kurzbefehle"),
        ("Contacts", "Kontakte"),
        ("Mail", "E-Mail"),
    ],
)
def test_german_names_of_mac_apps(tmp_path: Path, stem: str, said: str) -> None:
    (tmp_path / f"{stem}.app").mkdir()
    names = [entry.name for entry in MacAdapter(folders=(tmp_path,)).start_menu()]
    assert said in names and stem in names
