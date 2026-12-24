"""Forge-Server (M10.1): Git lesen, Tests starten, Stand merken. Echtes Git im Wegwerf-Ordner."""

import subprocess
import sys
from pathlib import Path

import psutil
import pytest

from mcp_servers.forge import server


def _git(path: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=T", "-c", "user.email=t@example.org", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "proj"
    path.mkdir()
    _git(path, "init", "-q", "-b", "main")
    (path / "a.txt").write_text("eins\n", encoding="utf-8")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "Erster Stand")
    monkeypatch.setattr(server, "_repos", {"proj": path})
    monkeypatch.setattr(server, "_tests", {})
    monkeypatch.setattr(server, "_stand_file", tmp_path / "forge.json")
    return path


def test_status_log_and_diff(repo: Path) -> None:
    status = server.git_status_data("Proj")
    assert status["ok"] and status["sauber"] and status["zweig"].startswith("main")
    (repo / "a.txt").write_text("eins\nzwei\n", encoding="utf-8")
    (repo / "neu.txt").write_text("x", encoding="utf-8")
    dirty = server.git_status_data("proj")
    assert dirty["geaendert"] == 2 and not dirty["sauber"]
    log = server.git_log_data("proj", 3)
    assert log["commits"][0]["titel"] == "Erster Stand"
    assert "a.txt" in server.git_diff_data("proj")["text"]
    full = server.git_diff_data("proj", zusammenfassung=False)
    assert "+zwei" in full["text"] and full["gekuerzt"] is False


def test_only_configured_projects_and_no_paths(repo: Path) -> None:
    for name in ("../etc", "/tmp", "anderes"):
        result = server.git_status_data(name)
        assert result["ok"] is False and "Unbekanntes Projekt" in result["fehler"]
    assert server.git_log_data("proj", 999)["ok"]  # gedeckelt, kein Fehler


def test_nothing_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_repos", {})
    assert server.git_status_data("x")["grund"] == "not_configured"


def test_run_tests_reports_result_and_remembers_it(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert server.run_tests_data("proj")["grund"] == "not_configured"
    ok = [sys.executable, "-c", "print('3 passed')"]
    bad = [sys.executable, "-c", "import sys; print('1 failed'); sys.exit(1)"]
    monkeypatch.setattr(server, "_tests", {"proj": ok})
    first = server.run_tests_data("proj")
    assert first["bestanden"] is True and "3 passed" in first["ende"]
    assert server.build_status_data("proj")["letzter_testlauf"]["bestanden"] is True
    monkeypatch.setattr(server, "_tests", {"proj": bad})
    second = server.run_tests_data("proj")
    assert second["bestanden"] is False and second["code"] == 1
    status = server.build_status_data("proj")
    assert status["letzter_testlauf"]["bestanden"] is False and status["zweig"].startswith("main")


def test_missing_test_binary_and_timeout_do_not_crash(
    repo: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(server, "_tests", {"proj": ["gibt-es-nicht-xyz"]})
    assert server.run_tests_data("proj")["bestanden"] is False
    monkeypatch.setattr(server, "TEST_SECONDS", 1)
    monkeypatch.setattr(
        server, "_tests", {"proj": [sys.executable, "-c", "import time; time.sleep(5)"]}
    )
    assert "Abgebrochen" in server.run_tests_data("proj")["ende"]


def test_build_status_without_a_test_run(repo: Path) -> None:
    assert server.build_status_data("proj")["letzter_testlauf"] is None


def test_example_config_wires_forge_with_confirmation_for_tests() -> None:
    import tomllib

    text = (Path(__file__).parent.parent / "jarvis.example.toml").read_text(encoding="utf-8")
    forge = tomllib.loads(text)["mcp_servers"]["forge"]
    assert forge["args"][:2] == ["-m", "mcp_servers.forge"]
    assert forge["tools"]["run_tests"] == "WRITE_REVERSIBLE"
    assert forge["tools"]["claude_task"] == "EXTERNAL_COMMUNICATION"
    assert forge["tools"]["claude_push"] == "EXTERNAL_COMMUNICATION"
    assert forge["fremdinhalt"] is True
    assert {k for k, v in forge["tools"].items() if v == "READ"} == {
        "git_status",
        "git_log",
        "git_diff",
        "build_status",
        "claude_list",
        "claude_merge_preview",
        "list_skills",
        "show_skill",
        "claude_status",
    }
    assert forge["previews"] == {
        "test_skill": "preview_test_skill",
        "activate_skill": "preview_activate_skill",
        "claude_task": "preview_claude_task",
        "claude_push": "preview_claude_push",
    }
    assert forge["tools"]["activate_skill"] == "WRITE_REVERSIBLE"


def test_git_runs_without_repo_hooks_or_external_diff(repo: Path) -> None:
    marker = repo.parent / "hook-ran"
    hook = repo / ".git" / "hooks" / "post-checkout"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\n", encoding="utf-8")
    hook.chmod(0o755)
    _git(repo, "config", "core.fsmonitor", f"touch {marker}; echo")
    (repo / "a.txt").write_text("geändert\n", encoding="utf-8")
    assert server.git_status_data("proj")["ok"]
    assert server.git_diff_data("proj")["ok"]
    assert not marker.exists()  # weder fsmonitor noch Hook wurden ausgeführt


def test_example_config_has_a_longer_timeout_and_no_voice_confirmation_for_foreign_code() -> None:
    import tomllib

    text = (Path(__file__).parent.parent / "jarvis.example.toml").read_text(encoding="utf-8")
    forge = tomllib.loads(text)["mcp_servers"]["forge"]
    assert forge["tool_timeout"] >= 600
    assert forge["voice_confirm"] == {
        "test_skill": False,
        "activate_skill": False,
        "run_tests": False,
        "claude_task": False,
        "claude_push": False,
    }


def test_duplicate_names_in_the_arguments_are_refused() -> None:
    with pytest.raises(SystemExit):
        server._pairs(["a=/x", "A=/y"], "--repo")  # pyright: ignore[reportPrivateUsage]


def test_file_names_with_umlauts_are_readable(repo: Path) -> None:
    (repo / "Übung.md").write_text("x", encoding="utf-8")
    assert server.git_status_data("proj")["dateien"] == ["Übung.md"]


def test_a_test_run_over_the_limit_leaves_no_process_behind(
    repo: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """ "uv run pytest" startet die Tests als Unterprozess: auch der muss enden."""
    pid_file = tmp_path / "kind.txt"
    child = (
        "import os, pathlib, time; "
        f"pathlib.Path({str(pid_file)!r}).write_text(str(os.getpid())); time.sleep(60)"
    )
    parent = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
    monkeypatch.setattr(server, "TEST_SECONDS", 3)
    monkeypatch.setattr(server, "_tests", {"proj": [sys.executable, "-c", parent]})
    result = server.run_tests_data("proj")
    assert result["bestanden"] is False and "Abgebrochen" in result["ende"]
    child_pid = int(pid_file.read_text())
    alive = psutil.pid_exists(child_pid) and (
        psutil.Process(child_pid).status() != psutil.STATUS_ZOMBIE
    )
    assert not alive
