"""Bau-Aufträge an Claude Code (M10.4): mit einem Ersatz-Befehl statt des echten Claude Code."""

import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from mcp_servers.forge import claude_tasks, server

FAKE = """\
import os, sys, pathlib
args = sys.argv[1:]
pathlib.Path('gebaut.txt').write_text('Seite\\n' + sys.stdin.read())
pathlib.Path('args.txt').write_text('\\n'.join(args))
pathlib.Path('env.txt').write_text(os.environ.get('PYTHONPATH', ''))
print('fertig gebaut')
sys.exit(int(pathlib.Path(__file__).with_name('code.txt').read_text()))
"""


def _git(path: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(path), "-c", "user.name=T", "-c", "user.email=t@example.org", *args],
        check=True,
        capture_output=True,
    )


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    repo = tmp_path / "proj"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "a.txt").write_text("eins\n", encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "Start")
    fake = tmp_path / "fake_claude.py"
    fake.write_text(FAKE, encoding="utf-8")
    (tmp_path / "code.txt").write_text("0", encoding="utf-8")
    monkeypatch.setattr(server, "_repos", {"proj": repo})
    monkeypatch.setattr(server, "_tasks_dir", tmp_path / "auftraege")
    monkeypatch.setattr(server, "_claude_command", [sys.executable, str(fake)])
    monkeypatch.setattr(server, "_claude_tools", {"proj": ["Bash(npm test:*)"]})
    return repo


def _wait(task_id: str) -> dict[str, Any]:
    for _ in range(100):
        state = claude_tasks.status(server._tasks_dir, task_id)  # pyright: ignore[reportPrivateUsage]
        if state.get("zustand") not in ("laeuft", None):
            return state
        time.sleep(0.2)
    raise AssertionError("Auftrag wurde nicht fertig")


def test_preview_shows_the_full_task_the_cloud_notice_and_the_tools(setup: Path) -> None:
    shown = server.preview_claude_task("proj", "Baue eine Seite " + "x" * 3000)
    assert "Anthropic" in shown["vorschau"] and "x" * 3000 in shown["vorschau"]
    assert "Bash(npm test:*)" in shown["vorschau"] and "Push und Netz sind" in shown["vorschau"]


def test_task_runs_in_its_own_worktree_and_branch_and_reports_the_result(setup: Path) -> None:
    started = server.claude_task("proj", "Baue eine Seite")
    assert started["ok"] and started["zweig"].startswith("jarvis/")
    state = _wait(started["auftrag_id"])
    assert state["zustand"] == "fertig" and state["code"] == 0
    assert state["geaendert"] >= 1 and "fertig gebaut" in state["ausgabe_ende"]
    work = Path(str(state["ordner"]))
    assert (work / "gebaut.txt").read_text(encoding="utf-8").endswith("Baue eine Seite")
    assert (work / "env.txt").read_text(encoding="utf-8") == ""  # kein PYTHONPATH für Claude
    assert "Baue eine Seite" not in (work / "args.txt").read_text(encoding="utf-8")  # nur stdin
    log = subprocess.run(
        ["git", "-C", str(work), "log", "--format=%s", "-1"], capture_output=True, text=True
    ).stdout
    assert "Jarvis Bau-Auftrag" in log  # der Läufer hat das Ergebnis festgehalten
    assert not (setup / "gebaut.txt").exists()  # Masters Ordner bleibt unberührt
    branch = subprocess.run(
        ["git", "-C", str(setup), "branch", "--show-current"], capture_output=True, text=True
    ).stdout.strip()
    assert branch == "main"
    args = (work / "args.txt").read_text(encoding="utf-8").splitlines()
    assert "acceptEdits" in args and "Bash(git push:*)" in ",".join(args)  # gesperrt
    allowed = args[args.index("--allowedTools") + 1]
    assert "Bash(npm test:*)" in allowed and "Bash(git push" not in allowed
    assert "git commit" not in allowed and "git add" not in allowed and "git diff" not in allowed
    assert "Edit(./**)" in allowed and "--strict-mcp-config" in args


def test_failing_run_is_reported_and_status_without_id_shows_the_last_task(
    setup: Path, tmp_path: Path
) -> None:
    (tmp_path / "code.txt").write_text("3", encoding="utf-8")
    task_id = server.claude_task("proj", "Baue etwas")["auftrag_id"]
    assert _wait(task_id)["zustand"] == "fehlgeschlagen"
    assert server.claude_status()["auftrag_id"] == task_id


def test_input_checks(setup: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert server.claude_task("proj", "  ")["ok"] is False
    assert server.claude_task("proj", "x" * 4001)["ok"] is False
    assert server.claude_task("proj", "a\x00b")["ok"] is False
    assert server.claude_task("../etc", "Baue")["ok"] is False
    assert server.claude_status("../x")["ok"] is False
    assert server.claude_status("deadbeef")["grund"] == "not_found"
    assert server.claude_stop("../x")["ok"] is False
    monkeypatch.setattr(server, "_claude_command", [])
    assert server.claude_task("proj", "Baue")["grund"] == "not_configured"
    assert not (server._tasks_dir).exists() or not any(server._tasks_dir.iterdir())  # pyright: ignore[reportPrivateUsage]


def test_stop_ends_claude_and_its_children(
    setup: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import psutil

    pidfile = tmp_path / "kind.pid"
    slow = tmp_path / "slow.py"
    slow.write_text(
        "import subprocess, sys, time, pathlib\n"
        "kid = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])\n"
        f"pathlib.Path({str(pidfile)!r}).write_text(str(kid.pid))\n"
        "time.sleep(60)\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(server, "_claude_command", [sys.executable, str(slow)])
    task_id = server.claude_task("proj", "Langsam")["auftrag_id"]
    for _ in range(100):
        if pidfile.exists() and pidfile.read_text(encoding="utf-8"):
            break
        time.sleep(0.1)
    kid = int(pidfile.read_text(encoding="utf-8"))
    assert psutil.pid_exists(kid)
    assert server.claude_stop(task_id)["ok"] is True
    for _ in range(50):
        if not psutil.pid_exists(kid):
            break
        time.sleep(0.1)
    assert not psutil.pid_exists(kid)  # keine verwaisten Nachfahren
    assert claude_tasks.status(server._tasks_dir, task_id)["zustand"] == "gestoppt"  # pyright: ignore[reportPrivateUsage]
    assert server.claude_stop(task_id)["grund"] == "not_running"


def test_a_task_can_be_stopped_right_after_its_start(
    setup: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Der Läufer trägt seine Prozessnummer erst nach dem Hochfahren ein."""
    slow = tmp_path / "slow.py"
    slow.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    monkeypatch.setattr(server, "_claude_command", [sys.executable, str(slow)])
    task_id = server.claude_task("proj", "HUD ändern")["auftrag_id"]
    assert server.claude_stop(task_id) == {"ok": True, "gestoppt": task_id}
    assert server.claude_list()["laufend"] == 0


def test_one_task_per_area_and_the_list_shows_what_runs(
    setup: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slow = tmp_path / "slow.py"
    slow.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    monkeypatch.setattr(server, "_claude_command", [sys.executable, str(slow)])
    first = server.claude_task("proj", "HUD ändern", "hud")
    assert first["ok"] is True
    # derselbe Bereich und ein Unterbereich sind besetzt, ein anderer Bereich nicht
    busy = server.claude_task("proj", "Noch etwas am HUD", "hud")
    assert (
        busy["ok"] is False
        and busy["grund"] == "area_busy"
        and first["auftrag_id"] in busy["fehler"]
    )
    assert server.claude_task("proj", "HUD-Kachel", "hud/src")["grund"] == "area_busy"
    second = server.claude_task("proj", "Doku", "docs")
    assert second["ok"] is True
    # ohne Bereich gibt es keine Sperre (bisheriges Verhalten)
    assert server.claude_task("proj", "Irgendwas")["ok"] is True
    listed = server.claude_list()
    assert listed["ok"] is True and listed["laufend"] == 3
    by_id = {e["auftrag_id"]: e for e in listed["auftraege"]}
    assert by_id[first["auftrag_id"]]["bereich"] == "hud"
    assert by_id[first["auftrag_id"]]["zustand"] == "laeuft"
    assert "auftrag" not in by_id[first["auftrag_id"]]  # nie der Auftragstext
    for entry in listed["auftraege"]:
        server.claude_stop(entry["auftrag_id"])
    # nach dem Beenden ist der Bereich wieder frei
    assert server.claude_task("proj", "HUD nochmal", "hud")["ok"] is True
    for entry in server.claude_list()["auftraege"]:
        server.claude_stop(entry["auftrag_id"])


@pytest.mark.parametrize("area", ["../x", "a b", "hud/../core", "x" * 80])
def test_invalid_areas_are_refused(setup: Path, area: str) -> None:
    assert server.claude_task("proj", "Baue etwas", area)["ok"] is False
    assert server.preview_claude_task("proj", "Baue etwas", area)["ok"] is False


def test_the_list_is_empty_without_tasks(setup: Path) -> None:
    assert server.claude_list() == {"ok": True, "laufend": 0, "auftraege": []}


def test_a_task_with_a_leading_dash_goes_through_stdin(setup: Path) -> None:
    task_id = server.claude_task("proj", "- eine Aufzählung\n--version")["auftrag_id"]
    state = _wait(task_id)
    assert state["zustand"] == "fertig"
    text = (Path(str(state["ordner"])) / "gebaut.txt").read_text(encoding="utf-8")
    assert "--version" in text


def test_hidden_characters_are_refused_in_preview_and_start(setup: Path) -> None:
    for bad in ("a\rb", "a\u202eb", "a\u200bb"):
        assert server.preview_claude_task("proj", bad)["ok"] is False
        assert server.claude_task("proj", bad)["ok"] is False


def test_preview_is_honest_about_test_commands(
    setup: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert "ACHTUNG" in server.preview_claude_task("proj", "Baue")["vorschau"]
    monkeypatch.setattr(server, "_claude_tools", {})
    assert "nichts ausführen" in server.preview_claude_task("proj", "Baue")["vorschau"]


def test_a_dead_runner_is_reported_as_aborted_and_a_recycled_pid_is_not_killed(setup: Path) -> None:
    task_id = server.claude_task("proj", "Baue")["auftrag_id"]
    _wait(task_id)
    folder = server._tasks_dir / task_id  # pyright: ignore[reportPrivateUsage]
    folder_status = folder / "status.json"
    import json
    import os

    folder_status.write_text(
        json.dumps(
            {"zustand": "laeuft", "start": time.time() - 100, "pid": os.getpid(), "pid_zeit": 1.0}
        ),
        encoding="utf-8",
    )  # PID lebt, aber die Startzeit passt nicht: ein anderer Prozess
    assert claude_tasks.status(server._tasks_dir, task_id)["zustand"] == "abgebrochen"  # pyright: ignore[reportPrivateUsage]
    assert server.claude_stop(task_id)["grund"] == "not_running"  # tötet nichts Fremdes


def test_private_files_and_cleanup_after_a_failed_worktree(
    setup: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    task_id = server.claude_task("proj", "Baue")["auftrag_id"]
    _wait(task_id)
    folder = server._tasks_dir / task_id  # pyright: ignore[reportPrivateUsage]
    if sys.platform != "win32":
        assert (folder / "auftrag.json").stat().st_mode & 0o077 == 0
        assert (folder / "ausgabe.txt").stat().st_mode & 0o077 == 0
        assert folder.stat().st_mode & 0o077 == 0

    def fake_git(_repo: Path, *args: str) -> tuple[int, str]:
        return (1, "kaputt") if "worktree" in args else (0, "")

    monkeypatch.setattr(claude_tasks, "_git", fake_git)
    before = {p.name for p in server._tasks_dir.iterdir()}  # pyright: ignore[reportPrivateUsage]
    assert server.claude_task("proj", "Nochmal")["grund"] == "git_failed"
    assert {p.name for p in server._tasks_dir.iterdir()} == before  # pyright: ignore[reportPrivateUsage]


def _remote(setup: Path, tmp_path: Path) -> Path:
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(bare)], check=True, capture_output=True)
    _git(setup, "remote", "add", "origin", str(bare))
    _git(setup, "push", "-q", "origin", "main")
    return bare


def _branches(bare: Path) -> list[str]:
    out = subprocess.run(
        ["git", "-C", str(bare), "for-each-ref", "--format=%(refname:short)", "refs/heads"],
        check=True, capture_output=True, text=True,
    ).stdout  # fmt: skip
    return sorted(out.split())


def test_push_uploads_only_the_task_branch_after_it_is_finished(
    setup: Path, tmp_path: Path
) -> None:
    bare = _remote(setup, tmp_path)
    started = server.claude_task("proj", "Baue eine Seite")
    task_id = started["auftrag_id"]
    early = server.claude_push(task_id)
    assert early["ok"] is False  # solange er läuft oder nicht fertig ist, wird nichts hochgeladen
    assert _wait(task_id)["zustand"] == "fertig"
    shown = server.preview_claude_push(task_id)
    assert shown["ok"] is True
    assert f"jarvis/{task_id}" in shown["vorschau"]
    assert "nie main" in shown["vorschau"]
    assert _branches(bare) == ["main"]  # die Vorschau lädt nichts hoch
    done = server.claude_push(task_id)
    assert done["ok"] is True
    assert _branches(bare) == ["jarvis/" + task_id, "main"]


def test_push_refuses_unknown_failed_and_empty_tasks(setup: Path, tmp_path: Path) -> None:
    _remote(setup, tmp_path)
    assert server.claude_push("../../etc")["ok"] is False
    assert server.claude_push("deadbeef")["grund"] == "not_found"
    (tmp_path / "code.txt").write_text("1", encoding="utf-8")
    failed = server.claude_task("proj", "Baue etwas")["auftrag_id"]
    assert _wait(failed)["zustand"] == "fehlgeschlagen"
    assert server.claude_push(failed)["grund"] == "not_done"


def test_push_failure_is_reported_without_leaking_the_remote_credentials(
    setup: Path, tmp_path: Path
) -> None:
    _git(setup, "remote", "add", "origin", "https://user:geheim@invalid.invalid/x.git")
    task_id = server.claude_task("proj", "Baue eine Seite")["auftrag_id"]
    assert _wait(task_id)["zustand"] == "fertig"
    assert "geheim" not in server.preview_claude_push(task_id)["vorschau"]


def test_merge_preview_lists_shared_files_and_changes_nothing(setup: Path) -> None:
    first = server.claude_task("proj", "Erste Seite")
    _wait(first["auftrag_id"])
    second = server.claude_task("proj", "Zweite Seite")
    _wait(second["auftrag_id"])
    shown = server.claude_merge_preview(first["auftrag_id"], second["auftrag_id"])
    assert shown["ok"] and shown["projekt"] == "proj"
    assert "gebaut.txt" in shown["gemeinsam"] and shown["gemeinsam_anzahl"] >= 1
    assert "Konflikte" in shown["hinweis"]
    assert "Erste Seite" not in str(shown) and "Zweite Seite" not in str(shown)
    assert not (setup / "gebaut.txt").exists()


def test_merge_preview_refuses_bad_input(setup: Path) -> None:
    task = server.claude_task("proj", "Seite")
    _wait(task["auftrag_id"])
    number = task["auftrag_id"]
    assert server.claude_merge_preview(number, number)["ok"] is False
    assert server.claude_merge_preview(number, "../etc")["ok"] is False
    assert server.claude_merge_preview(number, "00000000")["grund"] == "not_found"
