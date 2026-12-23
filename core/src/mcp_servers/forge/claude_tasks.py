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
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any, cast

import psutil

from mcp_servers.forge.skills import hidden_chars, minimal_env

MAX_TASK = 4_000
MAX_RUN_SECONDS = 3_600
STARTUP_SECONDS = 20  # so lange darf der Läufer brauchen, bis er seine PID meldet
TAIL_CHARS = 1_500
ID = re.compile(r"[0-9a-f]{8}")
# Nur im Arbeitsordner lesen und schreiben; kein git add/commit/diff (Hooks, --output): der Läufer
# committet nach dem Lauf selbst, ohne Hooks. Testbefehle kommen nur aus der Konfiguration.
BASE_TOOLS = (
    "Read(./**)",
    "Glob",
    "Grep",
    "Edit(./**)",
    "Bash(git status:*)",
)  # Edit deckt auch Write ab
DENIED_TOOLS = (
    "Bash(git push:*)", "Bash(git commit:*)", "Bash(git add:*)", "Bash(git config:*)",
    "Edit(.git/**)", "Edit(.claude/**)",
    "WebFetch", "WebSearch", "Bash(curl:*)", "Bash(wget:*)",
)  # fmt: skip
STATUS, OUTPUT, WORK = "status.json", "ausgabe.txt", "arbeit"
PRIVATE_DIR, PRIVATE_FILE = 0o700, 0o600


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _git(repo: Path, *args: str, timeout: int = 30) -> tuple[int, str]:
    try:
        done = subprocess.run(  # noqa: S603 - feste Argumente, kein Shell
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "core.fsmonitor=false",
                "-c",
                "filter.lfs.smudge=",
                "-c",
                "filter.lfs.required=false",
                *args,
            ],  # noqa: S607  # fmt: skip
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env={
                **minimal_env(),
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_CEILING_DIRECTORIES": str(repo.parent),
            },
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, type(exc).__name__
    return done.returncode, (done.stdout if done.returncode == 0 else done.stderr).strip()


def _clean(task: str) -> str | dict[str, Any]:
    text = task.replace("\r\n", "\n").strip()
    if not text or len(text) > MAX_TASK:
        return _fail(f"Der Auftrag fehlt oder ist länger als {MAX_TASK} Zeichen.")
    if hidden_chars(text) or "\r" in text:
        return _fail("Der Auftrag enthält Steuer- oder unsichtbare Zeichen.")
    return text


def preview(repo_name: str, task: str, tools: list[str], area: str = "") -> dict[str, Any]:
    text = _clean(task)
    if isinstance(text, dict):
        return text
    checked = _area(area)
    if isinstance(checked, dict):
        return checked
    where = f" Bereich: {checked}." if checked else ""
    allowed = ", ".join([*BASE_TOOLS, *tools])
    tests = (
        "ACHTUNG: Die erlaubten Testbefehle führen Code aus, den Claude zuvor selbst geschrieben "
        "hat. Dagegen schützt hier nichts zuverlässig (auch nicht vor Netz und Push)."
        if tools
        else "Claude kann hier nichts ausführen (kein Testbefehl eingerichtet)."
    )
    return {
        "ok": True,
        "vorschau": (
            f"Claude Code im Projekt '{repo_name}' beauftragen.{where} Auftragstext und "
            "Projektcode gehen dabei an Anthropic (Cloud). Eigener Zweig und Ordner, Push und "
            "Netz sind in der "
            f"Werkzeugliste gesperrt.\n{tests}\nErlaubte Werkzeuge: {allowed}\n"
            f"--- Auftrag (vollständig) ---\n{text}"
        ),
        "frage": "Auftrag an Claude Code senden?",
    }


def _spawn_outside_job(folder: Path, command_line: list[str], env: dict[str, str]) -> str:
    """Startet den Läufer unter Windows außerhalb des Jobs des Werkzeug-Servers. Der Core führt
    jeden Server in einem Job mit KILL_ON_JOB_CLOSE (ohne Breakaway): ein gewöhnlich gestarteter
    Kindprozess stirbt, sobald der Server nach dem Aufruf schließt. Über WMI (Win32_Process.Create)
    entsteht der Prozess außerhalb davon. Gibt eine Fehlermeldung zurück, sonst ''."""
    lines = ["@echo off", f'cd /d "{folder}"']
    lines += [f'set "{key}={value.replace("%", "%%")}"' for key, value in env.items()]
    lines.append(subprocess.list2cmdline(command_line) + f' 2>"{folder / "fehler.txt"}" <nul')
    script = folder / "start.cmd"
    _write_private(script, "\r\n".join(lines) + "\r\n")
    ps = (
        "$r = Invoke-CimMethod -ClassName Win32_Process -MethodName Create -Arguments "
        f"@{{CommandLine='cmd.exe /c \"{script}\"'; CurrentDirectory='{folder}'}}; "
        "exit $r.ReturnValue"
    )
    try:
        done = subprocess.run(  # noqa: S603, S607 - feste Argumente, kein Nutzertext
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
            capture_output=True, timeout=30, check=False,
            creationflags=0x08000000,  # CREATE_NO_WINDOW
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        return type(exc).__name__
    return "" if done.returncode == 0 else f"WMI-Code {done.returncode}"


AREA = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]{0,59}")
MAX_LISTED = 20


def _area(value: str) -> str | dict[str, Any]:
    """Der Bereich eines Auftrags (ADR-033): ein Pfad im Projekt wie `hud` oder `core/src/api`,
    ohne `..` und ohne führenden Schrägstrich. Leer heißt: kein Bereich, keine Sperre."""
    area = value.strip().strip("/")
    if not area:
        return ""
    if not AREA.fullmatch(area) or ".." in area.split("/"):
        return _fail("Ungültiger Bereich (ein Pfad im Projekt, z. B. hud oder docs).")
    return area


def _overlap(a: str, b: str) -> bool:
    """Zwei Bereiche überlappen, wenn der eine im anderen liegt (oder beide gleich sind)."""
    return a == b or a.startswith(f"{b}/") or b.startswith(f"{a}/")


def _running(base: Path) -> list[tuple[str, dict[str, Any]]]:
    """Laufende Aufträge als (Nummer, Auftrag): der Zustand wird wie in `status` geprüft."""
    found: list[tuple[str, dict[str, Any]]] = []
    folders: list[Path] = list(base.iterdir()) if base.is_dir() else []
    for folder in folders:
        if not ID.fullmatch(folder.name) or not (folder / "auftrag.json").is_file():
            continue
        if _current_state(folder).get("zustand") != "laeuft":
            continue
        try:
            spec = json.loads((folder / "auftrag.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if isinstance(spec, dict):
            found.append((folder.name, spec))  # pyright: ignore[reportUnknownArgumentType]
    return found


def start(
    base: Path,
    repo: Path,
    repo_name: str,
    task: str,
    command: list[str],
    tools: list[str],
    area: str = "",
) -> dict[str, Any]:
    text = _clean(task)
    if isinstance(text, dict):
        return text
    checked = _area(area)
    if isinstance(checked, dict):
        return checked
    if checked:
        for other_id, other in _running(base):
            other_area = str(other.get("bereich", ""))
            if other.get("projekt") == repo_name and other_area and _overlap(checked, other_area):
                return _fail(
                    f"Im Bereich {other_area} läuft schon Auftrag {other_id}. Erst abwarten oder "
                    "mit claude_stop beenden.",
                    "area_busy",
                )
    if not command:
        return _fail("Kein Claude-Code-Befehl eingerichtet (--claude-befehl).", "not_configured")
    code, _ = _git(repo, "rev-parse", "--is-inside-work-tree")
    if code != 0:
        return _fail("Das Projekt ist kein Git-Ordner.", "git_failed")
    _, base_sha = _git(repo, "rev-parse", "HEAD")
    task_id = uuid.uuid4().hex[:8]
    folder = base / task_id
    work = folder / WORK
    folder.mkdir(parents=True, mode=PRIVATE_DIR)
    folder.chmod(PRIVATE_DIR)
    code, err = _git(repo, "worktree", "add", "-b", f"jarvis/{task_id}", str(work))
    if code != 0:
        shutil.rmtree(folder, ignore_errors=True)
        return _fail(f"Der Arbeitsordner konnte nicht angelegt werden ({err[:200]}).", "git_failed")
    spec = {
        "id": task_id, "projekt": repo_name, "zweig": f"jarvis/{task_id}", "arbeit": str(work),
        "basis": base_sha, "befehl": command, "auftrag": text, "werkzeuge": [*BASE_TOOLS, *tools],
        "bereich": checked,
    }  # fmt: skip
    _write_private(folder / "auftrag.json", json.dumps(spec, ensure_ascii=False))
    _write_status(folder, {"zustand": "laeuft", "start": time.time()})
    package_root = str(Path(__file__).resolve().parents[1])  # Ordner, der mcp_servers enthält
    # Unter Windows startet der Venv-Starter den Basis-Interpreter: die Pakete der Umgebung (psutil)
    # müssen ausdrücklich mitgegeben werden, sonst stirbt der Läufer lautlos.
    env = {
        **minimal_env(),
        "PYTHONPATH": os.pathsep.join(
            [package_root, str(Path(psutil.__file__).resolve().parents[1])]
        ),
    }
    command_line = [sys.executable, "-m", "mcp_servers.forge.claude_runner", str(folder)]
    if sys.platform == "win32":
        error = _spawn_outside_job(folder, command_line, env)
        if error:
            shutil.rmtree(folder, ignore_errors=True)
            return _fail(f"Der Läufer ließ sich nicht starten ({error}).", "start_failed")
    else:
        subprocess.Popen(  # noqa: S603 - eigener Läufer, Argumente fest
            command_line,
            cwd=folder,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=(folder / "fehler.txt").open("wb"),  # Startfehler sind sonst unsichtbar
            start_new_session=True,
        )
    return {
        "ok": True,
        "auftrag_id": task_id,
        "zweig": f"jarvis/{task_id}",
        "hinweis": "Läuft im Hintergrund. Stand mit claude_status abfragen.",
    }


def _write_private(path: Path, text: str) -> None:
    """Schreibt über eine Temp-Datei und tauscht sie aus: ein gleichzeitiger Leser (Status während
    der Läufer schreibt) sieht nie eine halb geschriebene, leere Datei."""
    temp = path.with_name(f"{path.name}.tmp")
    temp.write_text(text, encoding="utf-8")
    temp.chmod(PRIVATE_FILE)
    for attempt in range(10):
        try:
            temp.replace(path)
        except PermissionError:  # Windows: ein Leser hält die Datei gerade offen
            if attempt == 9:
                raise
            time.sleep(0.02)
        else:
            return


def _created(pid: int) -> float | None:
    try:
        return psutil.Process(pid).create_time()
    except psutil.Error:
        return None


def _write_status(folder: Path, data: dict[str, Any]) -> None:
    _write_private(folder / STATUS, json.dumps(data))


def _read_status(folder: Path) -> dict[str, Any]:
    for attempt in range(10):
        try:
            data = json.loads((folder / STATUS).read_text(encoding="utf-8"))
        except (OSError, ValueError):  # Windows: Austausch der Datei läuft gerade
            if attempt < 9 and (folder / STATUS).exists():
                time.sleep(0.02)
                continue
            return {}
        return data if isinstance(data, dict) else {}  # pyright: ignore[reportUnknownVariableType]
    return {}


def _alive(state: dict[str, Any]) -> bool:
    """Läuft der Läufer noch? PID plus Startzeit, damit eine neu vergebene PID nicht zählt."""
    pid, created = state.get("pid"), state.get("pid_zeit")
    if not isinstance(pid, int) or not isinstance(created, float):
        return False
    now = _created(pid)
    return now is not None and abs(now - created) < 1.0


def _starting(state: dict[str, Any]) -> bool:
    """Gestartet, aber der Läufer hat seine Prozessnummer noch nicht eingetragen."""
    fresh = time.time() - float(state.get("start", 0)) < STARTUP_SECONDS
    return state.get("zustand") == "laeuft" and "pid" not in state and fresh


def _current_state(folder: Path) -> dict[str, Any]:
    """Zustand eines Auftrags; ein Läufer, der weg ist, ohne Ergebnis zu schreiben, gilt als
    abgebrochen (und wird so vermerkt)."""
    state = _read_status(folder)
    if state.get("zustand") == "laeuft" and not _starting(state) and not _alive(state):
        state = {**state, "zustand": "abgebrochen"}
        _write_status(folder, state)
    return state


def list_tasks(base: Path) -> dict[str, Any]:
    """Alle Aufträge, neueste zuerst: Nummer, Projekt, Bereich, Zustand, Alter. Nur lesen, nie der
    Auftragstext (der kann Persönliches enthalten)."""
    folders = (
        sorted((p for p in base.iterdir() if ID.fullmatch(p.name)), key=_mtime, reverse=True)
        if base.is_dir()
        else []
    )
    entries: list[dict[str, Any]] = []
    for folder in folders[:MAX_LISTED]:
        try:
            spec = json.loads((folder / "auftrag.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(spec, dict):
            continue
        info = cast("dict[str, Any]", spec)
        state = _current_state(folder)
        entries.append(
            {
                "auftrag_id": folder.name,
                "projekt": str(info.get("projekt", "")),
                "bereich": str(info.get("bereich", "")),
                "zustand": state.get("zustand", "unbekannt"),
                "alter_min": max(0, int((time.time() - float(state.get("start", 0))) // 60)),
            }
        )
    running = sum(1 for e in entries if e["zustand"] == "laeuft")
    return {"ok": True, "laufend": running, "auftraege": entries}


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
    state = _current_state(folder)
    tail = ""
    with contextlib.suppress(OSError):
        tail = (folder / OUTPUT).read_text(encoding="utf-8", errors="replace")[-TAIL_CHARS:]
    spec = json.loads((folder / "auftrag.json").read_text(encoding="utf-8"))
    work = folder / WORK  # nie ein Pfad aus der Datei
    code, changed = _git(work, "diff", "--name-only", "--no-ext-diff", spec.get("basis", "HEAD"))
    _, untracked = _git(work, "ls-files", "--others", "--exclude-standard")
    return {
        "ok": True,
        "auftrag_id": task_id,
        "zweig": spec["zweig"],
        "zustand": state.get("zustand", "unbekannt"),
        "code": state.get("code"),
        "geaendert": len({*changed.splitlines(), *untracked.splitlines()} - {""})
        if code == 0
        else 0,
        "ausgabe_ende": tail,
        "ordner": str(work),
    }


MAX_SHOWN_FILES = 40


def _task_files(base: Path, task_id: str) -> tuple[str, set[str]] | dict[str, Any]:
    """Projekt und geänderte Dateien eines Auftrags (wie `status`), sonst die Fehlerantwort."""
    if not ID.fullmatch(task_id):
        return _fail("Ungültige Auftragsnummer.")
    folder = base / task_id
    try:
        spec = json.loads((folder / "auftrag.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _fail(f"Den Auftrag {task_id} gibt es nicht.", "not_found")
    info = cast("dict[str, Any]", spec) if isinstance(spec, dict) else {}
    work = folder / WORK  # nie ein Pfad aus der Datei
    code, changed = _git(work, "diff", "--name-only", "--no-ext-diff", info.get("basis", "HEAD"))
    if code != 0:
        return _fail(f"Die Änderungen von {task_id} sind nicht lesbar.", "git_error")
    _, untracked = _git(work, "ls-files", "--others", "--exclude-standard")
    return str(info.get("projekt", "")), {*changed.splitlines(), *untracked.splitlines()} - {""}


def merge_preview(base: Path, id_a: str, id_b: str) -> dict[str, Any]:
    """Zusammenführungs-Vorschau (nur lesen): welche Dateien zwei Aufträge desselben Projekts
    beide ändern. Nur Dateinamen, nie Inhalte oder Auftragstexte; ändert nichts."""
    if id_a == id_b:
        return _fail("Bitte zwei verschiedene Aufträge nennen.")
    found: list[tuple[str, set[str]]] = []
    for task_id in (id_a, id_b):
        files = _task_files(base, task_id)
        if isinstance(files, dict):
            return files
        found.append(files)
    (project_a, files_a), (project_b, files_b) = found
    if project_a != project_b:
        return _fail("Die Aufträge gehören zu verschiedenen Projekten.", "other_project")
    both = sorted(files_a & files_b)
    return {
        "ok": True,
        "projekt": project_a,
        "gemeinsam": both[:MAX_SHOWN_FILES],
        "gemeinsam_anzahl": len(both),
        "nur_erster": len(files_a - files_b),
        "nur_zweiter": len(files_b - files_a),
        "hinweis": (
            f"{len(both)} Datei(en) ändern beide Aufträge: Konflikte beim Zusammenführen möglich."
            if both
            else "Keine gemeinsamen Dateien: voraussichtlich ohne Konflikt zusammenführbar."
        ),
    }


BRANCH = re.compile(r"jarvis/[0-9a-f]{8}")
PUSH_SECONDS = 120


def _finished_branch(base: Path, task_id: str) -> tuple[Path, str] | dict[str, Any]:
    """Arbeitsordner und Zweig eines fertigen Auftrags, sonst die Fehlerantwort."""
    if not ID.fullmatch(task_id):
        return _fail("Ungültige Auftragsnummer.")
    folder = base / task_id
    try:
        spec = json.loads((folder / "auftrag.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return _fail("Diesen Auftrag gibt es nicht.", "not_found")
    branch = str(spec.get("zweig", ""))
    if not BRANCH.fullmatch(branch) or branch != f"jarvis/{task_id}":
        return _fail("Der Zweig dieses Auftrags ist ungültig.")
    if _read_status(folder).get("zustand") != "fertig":
        return _fail(
            "Der Auftrag ist nicht fertig. Nur fertige Aufträge werden hochgeladen.", "not_done"
        )
    work = folder / WORK
    _, count = _git(work, "rev-list", "--count", f"{spec.get('basis', 'HEAD')}..{branch}")
    if count.strip() in ("", "0"):
        return _fail(
            "Der Zweig enthält keine Änderungen, es gibt nichts hochzuladen.", "no_changes"
        )
    return work, branch


def preview_push(base: Path, task_id: str) -> dict[str, Any]:
    found = _finished_branch(base, task_id)
    if isinstance(found, dict):
        return found
    work, branch = found
    _, remote = _git(work, "remote", "get-url", "origin")
    shown = re.sub(r"//[^/@]*@", "//", remote)  # nie Zugangsdaten in der Vorschau
    _, files = _git(work, "diff", "--shortstat", f"origin/HEAD...{branch}")
    return {
        "ok": True,
        "vorschau": (
            f"Zweig '{branch}' nach '{shown}' hochladen (git push). Es wird nur dieser neue Zweig "
            "hochgeladen, nie main, nichts wird zusammengeführt und nichts veröffentlicht. "
            f"{files or 'Änderungen: siehe claude_status.'}"
        ),
        "frage": f"Zweig {branch} hochladen?",
    }


def push(base: Path, task_id: str) -> dict[str, Any]:
    """Lädt den Zweig `jarvis/<id>` eines fertigen Auftrags hoch (ADR-028: nur auf Masters Wort nach
    Durchsicht). Immer eine feste Refspec auf genau diesen Zweig, nie main, nie erzwungen."""
    found = _finished_branch(base, task_id)
    if isinstance(found, dict):
        return found
    work, branch = found
    code, out = _git(
        work, "push", "--no-verify", "origin", f"refs/heads/{branch}:refs/heads/{branch}",
        timeout=PUSH_SECONDS,
    )  # fmt: skip
    if code != 0:
        return _fail(f"Das Hochladen schlug fehl ({out[:200]}).", "git_failed")
    return {"ok": True, "zweig": branch, "erledigt": f"Zweig {branch} ist hochgeladen."}


def _mtime(path: Path) -> float:
    return path.stat().st_mtime


def kill_tree(pid: int) -> None:
    """Beendet den Prozess und alle Nachfahren (Claude, Bash, Testbefehle)."""
    try:
        parent = psutil.Process(pid)
        victims = [*parent.children(recursive=True), parent]
    except psutil.Error:
        return
    for proc in victims:
        try:
            proc.terminate()
        except psutil.Error:
            continue
    _, alive = psutil.wait_procs(victims, timeout=5)
    for proc in alive:
        try:
            proc.kill()
        except psutil.Error:
            continue


def stop(base: Path, task_id: str) -> dict[str, Any]:
    if not ID.fullmatch(task_id):
        return _fail("Ungültige Auftragsnummer.")
    folder = base / task_id
    state = _read_status(folder)
    while _starting(state):  # sonst liefe ein gerade gestarteter Auftrag trotz Stopp weiter
        time.sleep(0.05)
        state = _read_status(folder)
    if state.get("zustand") != "laeuft" or not _alive(state):
        return _fail("Dieser Auftrag läuft nicht.", "not_running")
    _write_status(folder, {**state, "zustand": "gestoppt"})
    kill_tree(int(state["pid"]))
    return {"ok": True, "gestoppt": task_id}


def build_command(spec: dict[str, Any]) -> list[str]:
    """Aufruf von Claude Code: nicht-interaktiv, nur erlaubte Werkzeuge. Der Auftrag kommt über
    stdin, nie als Argument (ein Auftrag mit führendem `-` wäre sonst eine Option)."""
    return [
        *spec["befehl"], "-p",
        "--permission-mode", "acceptEdits",
        "--strict-mcp-config",
        "--allowedTools", ",".join(spec["werkzeuge"]),
        "--disallowedTools", ",".join(DENIED_TOOLS),
    ]  # fmt: skip


def parse_command(text: str) -> list[str]:
    return shlex.split(text, posix=sys.platform != "win32")
