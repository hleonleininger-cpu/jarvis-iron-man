"""Bau-Aufträge an Claude Code (M10.4): "Bau mir eine Seite mit X" per Sprache.

Ablauf: Master sagt es, JARVIS formuliert den Auftrag, Master bestätigt in einer Rückfrage, die den
vollständigen Auftragstext zeigt (der Text und der Code des Projekts gehen dabei an Anthropic,
ADR-028). Danach läuft `claude -p` im Hintergrund in einem eigenen Git-Worktree auf einem neuen
Zweig `jarvis/<id>`; Masters Arbeitsordner bleibt unberührt. Der Lauf darf lesen, schreiben und
lokal committen, aber nicht pushen, nicht ins Netz und nur die freigegebenen Werkzeuge nutzen.
Veröffentlichen (Push, Vercel) bleibt Masters Schritt nach Durchsicht des Ergebnisses.
"""

import contextlib
import json
import os
import re
import shlex
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

MAX_TASK = 4_000
MAX_RUN_SECONDS = 3_600
TAIL_CHARS = 1_500
ID = re.compile(r"[0-9a-f]{8}")
BASE_TOOLS = ("Read", "Glob", "Grep", "Edit", "Write", "Bash(git status:*)", "Bash(git diff:*)",
              "Bash(git add:*)", "Bash(git commit:*)")  # fmt: skip
DENIED_TOOLS = ("Bash(git push:*)", "WebFetch", "WebSearch", "Bash(curl:*)", "Bash(wget:*)")
STATUS, OUTPUT, WORK = "status.json", "ausgabe.txt", "arbeit"


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _git(repo: Path, *args: str) -> tuple[int, str]:
    from mcp_servers.forge.skills import minimal_env

    try:
        done = subprocess.run(  # noqa: S603 - feste Argumente, kein Shell
            ["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", *args],  # noqa: S607
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
            env={**minimal_env(), "GIT_TERMINAL_PROMPT": "0"},
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, type(exc).__name__
    return done.returncode, (done.stdout if done.returncode == 0 else done.stderr).strip()


def preview(repo_name: str, task: str, tools: list[str]) -> dict[str, Any]:
    allowed = ", ".join([*BASE_TOOLS, *tools])
    return {
        "ok": True,
        "vorschau": (
            f"Claude Code im Projekt '{repo_name}' beauftragen. Auftragstext und Projektcode gehen "
            "dabei an Anthropic (Cloud). Eigener Zweig und Ordner, kein Push, kein Netz.\n"
            f"Erlaubte Werkzeuge: {allowed}\n--- Auftrag (vollständig) ---\n{task}"
        ),
        "frage": "Auftrag an Claude Code senden?",
    }


def start(
    base: Path, repo: Path, repo_name: str, task: str, command: list[str], tools: list[str]
) -> dict[str, Any]:
    text = task.strip()
    if not text or len(text) > MAX_TASK:
        return _fail(f"Der Auftrag fehlt oder ist länger als {MAX_TASK} Zeichen.")
    if any(ord(ch) < 32 and ch not in "\n\r\t" for ch in text):
        return _fail("Der Auftrag enthält Steuerzeichen.")
    if not command:
        return _fail("Kein Claude-Code-Befehl eingerichtet (--claude-befehl).", "not_configured")
    code, _ = _git(repo, "rev-parse", "--is-inside-work-tree")
    if code != 0:
        return _fail("Das Projekt ist kein Git-Ordner.", "git_failed")
    task_id = uuid.uuid4().hex[:8]
    folder = base / task_id
    work = folder / WORK
    folder.mkdir(parents=True)
    code, err = _git(repo, "worktree", "add", "-b", f"jarvis/{task_id}", str(work))
    if code != 0:
        return _fail(f"Der Arbeitsordner konnte nicht angelegt werden ({err[:200]}).", "git_failed")
    spec = {
        "id": task_id, "projekt": repo_name, "zweig": f"jarvis/{task_id}", "arbeit": str(work),
        "befehl": command, "auftrag": text, "werkzeuge": [*BASE_TOOLS, *tools],
    }  # fmt: skip
    (folder / "auftrag.json").write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
    _write_status(folder, {"zustand": "laeuft", "start": time.time()})
    flags: dict[str, Any] = (
        {"creationflags": 0x00000008 | 0x00000200}  # DETACHED_PROCESS | CREATE_NEW_PROCESS_GROUP
        if sys.platform == "win32"
        else {"start_new_session": True}
    )
    from mcp_servers.forge.skills import minimal_env

    subprocess.Popen(  # noqa: S603 - eigener Läufer, Argumente fest
        [sys.executable, "-m", "mcp_servers.forge.claude_runner", str(folder)],
        cwd=folder,
        env={**minimal_env(), "PYTHONPATH": os.pathsep.join(sys.path)},
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        **flags,
    )
    return {
        "ok": True,
        "auftrag_id": task_id,
        "zweig": f"jarvis/{task_id}",
        "hinweis": "Läuft im Hintergrund. Stand mit claude_status abfragen.",
    }


def _write_status(folder: Path, data: dict[str, Any]) -> None:
    (folder / STATUS).write_text(json.dumps(data), encoding="utf-8")


def _read_status(folder: Path) -> dict[str, Any]:
    try:
        data = json.loads((folder / STATUS).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}  # pyright: ignore[reportUnknownVariableType]


def _alive(pid: object) -> bool:
    if not isinstance(pid, int):
        return False
    try:
        os.kill(pid, 0)
    except OSError:
        return False
    return True


def status(base: Path, task_id: str | None = None) -> dict[str, Any]:
    if task_id is None:
        folders = (
            sorted((p for p in base.iterdir() if ID.fullmatch(p.name)), key=_mtime)
            if base.is_dir()
            else []
        )
        if not folders:
            return {"ok": True, "auftraege": []}
        task_id = folders[-1].name
    if not ID.fullmatch(task_id):
        return _fail("Ungültige Auftragsnummer.")
    folder = base / task_id
    if not (folder / "auftrag.json").is_file():
        return _fail("Diesen Auftrag gibt es nicht.", "not_found")
    state = _read_status(folder)
    if (
        state.get("zustand") == "laeuft"
        and not _alive(state.get("pid"))
        and time.time() - float(state.get("start", 0)) > 30
    ):
        state = {**state, "zustand": "abgebrochen"}  # Läufer ist weg, ohne Ergebnis zu schreiben
    tail = ""
    with contextlib.suppress(OSError):
        tail = (folder / OUTPUT).read_text(encoding="utf-8", errors="replace")[-TAIL_CHARS:]
    spec = json.loads((folder / "auftrag.json").read_text(encoding="utf-8"))
    code, changed = _git(Path(spec["arbeit"]), "status", "--porcelain")
    return {
        "ok": True,
        "auftrag_id": task_id,
        "zweig": spec["zweig"],
        "zustand": state.get("zustand", "unbekannt"),
        "code": state.get("code"),
        "geaendert": len(changed.splitlines()) if code == 0 and changed else 0,
        "ausgabe_ende": tail,
        "ordner": spec["arbeit"],
    }


def _mtime(path: Path) -> float:
    return path.stat().st_mtime


def stop(base: Path, task_id: str) -> dict[str, Any]:
    if not ID.fullmatch(task_id):
        return _fail("Ungültige Auftragsnummer.")
    folder = base / task_id
    state = _read_status(folder)
    pid = state.get("pid")
    if state.get("zustand") != "laeuft" or not isinstance(pid, int):
        return _fail("Dieser Auftrag läuft nicht.", "not_running")
    with contextlib.suppress(OSError):
        os.kill(pid, 15)
    _write_status(folder, {**state, "zustand": "gestoppt"})
    return {"ok": True, "gestoppt": task_id}


def build_command(spec: dict[str, Any]) -> list[str]:
    """Aufruf von Claude Code: nicht-interaktiv, nur erlaubte Werkzeuge, kein Push, kein Netz."""
    return [
        *spec["befehl"], "-p", spec["auftrag"],
        "--permission-mode", "acceptEdits",
        "--allowedTools", ",".join(spec["werkzeuge"]),
        "--disallowedTools", ",".join(DENIED_TOOLS),
    ]  # fmt: skip


def parse_command(text: str) -> list[str]:
    return shlex.split(text, posix=sys.platform != "win32")
