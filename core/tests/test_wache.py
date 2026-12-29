"""Neustart nach Absturz (J-023): nur nach einem Absturz, begrenzt, mit Pausen und Audit."""

import os
import shutil
import signal
import socket
import sqlite3
import subprocess
import sys
import threading
import time as time_module
from datetime import datetime, time
from pathlib import Path
from types import SimpleNamespace

import pytest
import typer
from typer.testing import CliRunner

from jarvis_core.audit import AuditLog
from jarvis_core.cli import main as cli_main
from jarvis_core.cli import wache
from jarvis_core.config import Settings
from jarvis_core.hardware import power
from jarvis_voice import run as voice_run
from jarvis_voice.engines import MissingPackage, audio_sounddevice
from jarvis_voice.models import ModelError
from jarvis_voice.protocols import DeviceMissing

SCRIPTS = Path(__file__).parents[2] / "scripts"
WINDOW = (time(14, 0), time(22, 30))


class Rig:
    """Echte Kindprozesse, aber gestellte Uhr und keine echten Pausen."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.slept = 0.0
        self.now = datetime(2026, 12, 25, 18, 0)
        self.told: list[str] = []
        self.audit = AuditLog(folder / "audit.sqlite3")
        self.stop_while_waiting = False

    def sleep(self, seconds: float) -> None:
        self.slept += seconds
        if self.stop_while_waiting:
            power.write_stop_marker()

    def run(self, body: str, window: tuple[time, time] | None = WINDOW) -> bool:
        code = f"import os,sys; open('starts','a').write('x'); n=os.path.getsize('starts'); {body}"
        return wache.supervise(
            [sys.executable, "-c", code], "core", self.audit, window,
            sleep=self.sleep, clock=lambda: self.now, tell=self.told.append,
        )  # fmt: skip

    @property
    def starts(self) -> int:
        return (self.folder / "starts").stat().st_size

    def rows(self) -> list[tuple[str, str]]:
        with sqlite3.connect(self.folder / "audit.sqlite3") as conn:
            rows = conn.execute("SELECT channel, tool, decision, status FROM audit").fetchall()
        assert all(row[:2] == ("system", "core_neustart") for row in rows)
        return [(row[2], row[3]) for row in rows]


@pytest.fixture
def rig(tmp_path: Path) -> Rig:
    return Rig(tmp_path)


def test_a_crash_is_followed_by_a_restart_after_a_pause(rig: Rig) -> None:
    assert rig.run("sys.exit(3 if n < 3 else 0)")
    assert rig.starts == 3 and rig.slept == 10 + 30
    assert rig.rows() == [("RESTART_1", "error"), ("RESTART_2", "error"), ("STAY_OFF", "beendet")]
    assert rig.told == [] and rig.audit.verify_chain().ok


def test_endless_crashes_are_given_up_and_said(rig: Rig) -> None:
    assert not rig.run("sys.exit(1)")
    assert rig.starts == 6 and rig.slept == sum(wache.WAITS)
    assert rig.rows()[-1] == ("GIVE_UP", "error")
    assert len(rig.told) == 1 and "bleibt aus" in rig.told[0]


@pytest.mark.parametrize("code", [0, 130, 0xC000013A, 0x40010004])
def test_a_deliberate_end_stays_off(rig: Rig, code: int) -> None:
    if os.name != "nt" and code > 255:
        assert code in wache.DELIBERATE  # solche Codes kann nur Windows liefern
        return
    signed = code - 2**32 if code >= 2**31 else code  # os._exit nimmt nur ein C-int
    assert rig.run(f"os._exit({signed})")
    assert rig.starts == 1 and rig.slept == 0 and rig.told == []


def test_a_start_that_cannot_work_is_not_retried(rig: Rig) -> None:
    assert not rig.run("sys.exit(2)")
    assert rig.starts == 1 and rig.rows() == [("GIVE_UP", "error")]
    assert "startet nicht" in rig.told[0] and "serve.err.log" in rig.told[0]
    assert "abgestürzt" not in rig.told[0] and "jarvis.toml" not in rig.told[0]


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (ValueError("Der Sprachclient ist aus."), wache.CANNOT_START),
        (ModelError("fehlt"), wache.CANNOT_START),
        (MissingPackage("fehlt"), wache.CANNOT_START),
        (DeviceMissing("AirPods nicht verbunden"), 1),  # kann gleich wieder da sein
    ],
)
def test_voice_start_errors_say_whether_a_retry_helps(
    monkeypatch: pytest.MonkeyPatch, error: Exception, code: int
) -> None:
    async def broken(_settings: Settings, _echo: object) -> None:
        raise error

    monkeypatch.setattr(voice_run, "run", broken)
    with pytest.raises(SystemExit) as end:
        voice_run.main(Settings())
    assert end.value.code == code


def test_a_missing_device_is_told_apart_from_a_wrong_setting() -> None:
    devices = [{"name": "Mikrofon", "max_input_channels": 1, "hostapi": 0}]
    sd = SimpleNamespace(query_devices=lambda: devices)
    with pytest.raises(DeviceMissing):
        audio_sounddevice.find_device(sd, "Airpods", "input")


def test_serve_without_its_token_is_not_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "jarvis.toml").write_text("require_api_token = true\n", encoding="utf-8")

    def none(*_args: object) -> None:
        return None

    monkeypatch.setattr(cli_main, "read_secret_field", none)
    result = CliRunner().invoke(cli_main.app, ["serve"])
    assert result.exit_code == wache.CANNOT_START and "Zugangstoken" in result.output


def test_serve_retries_a_missing_address_but_not_a_busy_port() -> None:
    check = cli_main._ensure_port_free  # pyright: ignore[reportPrivateUsage]
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()
        with pytest.raises(typer.Exit) as taken:
            check("127.0.0.1", busy.getsockname()[1])
    assert taken.value.exit_code == wache.CANNOT_START
    with pytest.raises(typer.Exit) as missing:  # wie Tailscale, das noch nicht verbunden ist
        check("192.0.2.1", 8765)
    assert missing.value.exit_code == 1


def test_killed_after_an_emergency_stop_stays_off(rig: Rig) -> None:
    power.write_stop_marker()
    assert rig.run("sys.exit(1)")
    assert rig.starts == 1 and rig.rows() == [("STAY_OFF", "beendet")] and rig.told == []


def test_an_old_emergency_stop_does_not_block_the_restart(rig: Rig) -> None:
    power.write_stop_marker()
    os.utime(power.STOP_MARKER, (time_module.time() - 60, time_module.time() - 60))
    assert rig.run("sys.exit(1 if n < 2 else 0)")
    assert rig.starts == 2


def test_an_emergency_stop_while_waiting_ends_the_wait(rig: Rig) -> None:
    rig.stop_while_waiting = True
    assert rig.run("sys.exit(1)")
    assert rig.starts == 1 and rig.slept == 1
    assert rig.rows() == [("RESTART_1", "error"), ("STAY_OFF", "beendet")]


@pytest.mark.parametrize(("hour", "minute"), [(22, 30), (23, 0), (2, 0), (13, 59)])
def test_no_restart_outside_the_window(rig: Rig, hour: int, minute: int) -> None:
    rig.now = rig.now.replace(hour=hour, minute=minute)
    assert rig.run("sys.exit(1)")
    assert rig.starts == 1 and rig.rows() == [("STAY_OFF", "zeitfenster")]


def test_the_window_can_close_while_waiting(rig: Rig, monkeypatch: pytest.MonkeyPatch) -> None:
    def late(_seconds: float) -> None:
        rig.now = rig.now.replace(hour=22, minute=30)

    monkeypatch.setattr(rig, "sleep", late)
    assert rig.run("sys.exit(1)")
    assert rig.starts == 1 and rig.rows()[-1] == ("STAY_OFF", "zeitfenster")


def test_without_a_usable_audit_log_there_is_no_restart(rig: Rig) -> None:
    with sqlite3.connect(rig.folder / "audit.sqlite3") as conn:
        conn.execute("DROP TABLE audit")
    assert not rig.run("sys.exit(1)")
    assert rig.starts == 1 and "Audit" in rig.told[0]


# --------------------------------------------------------------------------- Befehle
def test_command_checks_its_arguments(tmp_path: Path) -> None:
    (tmp_path / "jarvis.toml").write_text('data_dir = "d"\n', encoding="utf-8")
    for args in (["chat"], ["voice"], ["serve", "--fenster", "abends"]):
        assert CliRunner().invoke(cli_main.app, ["wache", *args]).exit_code == 2


def test_command_starts_the_part_and_passes_the_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "jarvis.toml").write_text('data_dir = "d"\n', encoding="utf-8")
    seen: list[tuple[list[str], str, object]] = []

    def fake(command: list[str], name: str, _audit: AuditLog, window: object) -> bool:
        seen.append((command[-2:], name, window))
        return len(seen) == 1

    monkeypatch.setattr(wache, "supervise", fake)
    runner = CliRunner()
    window = ["--fenster", "14:00-22:30"]
    assert runner.invoke(cli_main.app, ["wache", "voice", "run", *window]).exit_code == 0
    assert seen == [(["voice", "run"], "stimme", WINDOW)]
    assert runner.invoke(cli_main.app, ["wache", "serve"]).exit_code == 1  # aufgegeben
    assert seen[1][1:] == ("core", None)


@pytest.mark.parametrize("args", [["stop"], ["stop", "--hart"]])
def test_jarvis_stop_marks_the_end_as_deliberate(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, args: list[str]
) -> None:
    (tmp_path / "jarvis.toml").write_text('data_dir = "d"\n', encoding="utf-8")

    def down(*_args: object) -> tuple[str, int]:
        return "down", 0

    monkeypatch.setattr(cli_main, "_post_stop", down)
    CliRunner().invoke(cli_main.app, args)
    assert power.STOP_MARKER.exists()


def test_the_real_core_comes_back_after_a_kill_but_not_after_jarvis_stop(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    (tmp_path / "jarvis.toml").write_text(f'data_dir = "d"\nport = {port}\n', encoding="utf-8")
    monkeypatch.setattr(wache, "WAITS", (1, 1))
    audit = AuditLog(tmp_path / "d" / "audit.sqlite3")
    done: list[bool] = []
    thread = threading.Thread(
        target=lambda: done.append(wache.supervise(wache.command_for(["serve"]), "core", audit)),
        daemon=True,
    )
    pid_file = tmp_path / "d" / "jarvis.pid"

    def next_pid(old: int) -> int:
        deadline = time_module.monotonic() + 90
        while time_module.monotonic() < deadline:
            text = pid_file.read_text(encoding="utf-8") if pid_file.exists() else ""
            if text and int(text) != old:
                return int(text)
            time_module.sleep(0.1)
        raise AssertionError("Der Core ist nicht (wieder) gestartet")

    thread.start()
    first = next_pid(0)
    os.kill(first, getattr(signal, "SIGKILL", signal.SIGTERM))
    next_pid(first)
    stopped = CliRunner().invoke(cli_main.app, ["stop", "--hart"])
    assert stopped.exit_code == 0, stopped.output
    thread.join(30)
    assert done == [True] and not pid_file.exists()


# --------------------------------------------------------------------------- Skripte am PC
def test_pc_scripts_use_the_watch_and_mark_the_stop() -> None:
    start = (SCRIPTS / "jarvis-start-pc.ps1").read_text(encoding="utf-8-sig")
    stop = (SCRIPTS / "jarvis-stop-pc.ps1").read_text(encoding="utf-8-sig")
    assert '"jarvis", "wache", "serve" `' in start
    assert '"jarvis", "wache", "voice", "run" `' in start
    # Startet mit dem PC, egal wann (Master, 30.12.2026): kein Zeitfenster und keine festen Zeiten,
    # ein verpasster Stopp um 22:30 würde einen späten Start gleich wieder beenden.
    for gone in ("--fenster", "NurImFenster", "New-ScheduledTaskTrigger", "StartWhenAvailable"):
        assert gone not in start
    assert '"JARVIS Start"' in start and '"JARVIS Stop"' in start  # von Hand und für "Gute Nacht"
    # Erst die Marke, dann beenden: sonst hielte die Wache das Beenden für einen Absturz.
    assert 0 < stop.index(r".jarvis\not-aus") < stop.index("& taskkill")


@pytest.mark.parametrize("name", ["jarvis-start-pc.ps1", "jarvis-stop-pc.ps1"])
def test_pc_scripts_are_valid_powershell(name: str) -> None:
    shell = shutil.which("powershell") or shutil.which("pwsh")
    if shell is None:
        pytest.skip("braucht PowerShell")
    check = (
        "$e = $null; [void][Management.Automation.Language.Parser]::ParseFile("
        f"'{SCRIPTS / name}', [ref]$null, [ref]$e); $e | Out-String; exit $e.Count"
    )
    done = subprocess.run([shell, "-NoProfile", "-Command", check], capture_output=True, timeout=60)  # noqa: S603
    assert done.returncode == 0, done.stdout
