"""Bau-Aufträge an Claude Code (M10.4): mit einem Ersatz-Befehl statt des echten Claude Code."""

import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

from mcp_servers.forge import claude_tasks, server

FAKE = """\
import sys, pathlib
args = sys.argv[1:]
pathlib.Path('gebaut.txt').write_text('Seite\\n' + args[args.index('-p') + 1])
pathlib.Path('args.txt').write_text('\\n'.join(args))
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
    shown = server.preview_claude_task("proj", "Baue eine Seite " + "x" * 5000)
    assert "Anthropic" in shown["vorschau"] and "x" * 5000 in shown["vorschau"]
    assert "Bash(npm test:*)" in shown["vorschau"] and "kein Push" in shown["vorschau"]


def test_task_runs_in_its_own_worktree_and_branch_and_reports_the_result(setup: Path) -> None:
    started = server.claude_task("proj", "Baue eine Seite")
    assert started["ok"] and started["zweig"].startswith("jarvis/")
    state = _wait(started["auftrag_id"])
    assert state["zustand"] == "fertig" and state["code"] == 0
    assert state["geaendert"] >= 1 and "fertig gebaut" in state["ausgabe_ende"]
    work = Path(str(state["ordner"]))
    assert (work / "gebaut.txt").read_text(encoding="utf-8").endswith("Baue eine Seite")
    assert not (setup / "gebaut.txt").exists()  # Masters Ordner bleibt unberührt
    branch = subprocess.run(
        ["git", "-C", str(setup), "branch", "--show-current"], capture_output=True, text=True
    ).stdout.strip()
    assert branch == "main"
    args = (work / "args.txt").read_text(encoding="utf-8").splitlines()
    assert "acceptEdits" in args and "Bash(git push:*)" in ",".join(args)  # gesperrt
    allowed = args[args.index("--allowedTools") + 1]
    assert "Bash(npm test:*)" in allowed and "Bash(git push" not in allowed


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


def test_stop_ends_a_running_task(
    setup: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slow = tmp_path / "slow.py"
    slow.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    monkeypatch.setattr(server, "_claude_command", [sys.executable, str(slow)])
    task_id = server.claude_task("proj", "Langsam")["auftrag_id"]
    for _ in range(50):
        if claude_tasks.status(server._tasks_dir, task_id).get("zustand") == "laeuft":  # pyright: ignore[reportPrivateUsage]
            break
        time.sleep(0.1)
    time.sleep(0.5)
    assert server.claude_stop(task_id)["ok"] is True
    assert claude_tasks.status(server._tasks_dir, task_id)["zustand"] == "gestoppt"  # pyright: ignore[reportPrivateUsage]
    assert server.claude_stop(task_id)["grund"] == "not_running"
