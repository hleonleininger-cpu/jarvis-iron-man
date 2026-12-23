"""MCP-Server `forge`: Git, Tests, Code-Review und Build-Stand für Masters eigene Projekte (M10.1).

Nur Projekte, die in der Konfiguration stehen (`--repo name=ordner`); Masters Wort wählt nur den
Namen, nie einen Pfad. Git läuft mit festen Argumenten (kein Shell, kein Push, kein Commit, kein
Checkout). Tests laufen mit dem Befehl, den Master je Projekt festgelegt hat (`--test name=befehl`),
im Projektordner, mit Zeitgrenze, ohne Shell. Ergebnisse bleiben klein: Kopf, Anzahl, letzte Zeilen.

Läuft als eigener Prozess (stdio), importiert nichts aus jarvis_core, kein Netz.
"""

import argparse
import json
import shlex
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from mcp.server.mcpserver import MCPServer

from mcp_servers.forge import claude_tasks, skills

TZ = ZoneInfo("Europe/Berlin")
DEFAULT_STAND = Path.home() / ".jarvis" / "forge.json"
DEFAULT_SKILLS = Path.home() / ".jarvis" / "faehigkeiten"
DEFAULT_TASKS = Path.home() / ".jarvis" / "claude-auftraege"
GIT_SECONDS = 20
TEST_SECONDS = 600
MAX_COMMITS = 20
MAX_FILES = 30
MAX_DIFF_CHARS = 20_000
TAIL_LINES = 15
TAIL_CHARS = 1_500

mcp = MCPServer("forge", log_level="WARNING")
_repos: dict[str, Path] = {}
_tests: dict[str, list[str]] = {}
_stand_file: Path = DEFAULT_STAND
_skills_dir: Path = DEFAULT_SKILLS
_tasks_dir: Path = DEFAULT_TASKS
_claude_command: list[str] = []
_claude_tools: dict[str, list[str]] = {}


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _repo(projekt: str) -> Path | dict[str, Any]:
    if not _repos:
        return _fail(
            "Kein Projekt eingerichtet (jarvis.toml, [mcp_servers.forge]).", "not_configured"
        )
    path = _repos.get(projekt.strip().lower())
    if path is None:
        return _fail(f"Unbekanntes Projekt '{projekt}'. Eingerichtet: {', '.join(sorted(_repos))}.")
    return path


def _git(path: Path, *args: str) -> tuple[int, str]:
    try:
        done = subprocess.run(  # noqa: S603 - feste Argumente, kein Shell
            [
                "git",
                "-C",
                str(path),
                "-c",
                "core.fsmonitor=false",
                "-c",
                "core.hooksPath=/dev/null",
                "-c",
                "core.pager=cat",
                "--no-pager",
                *args,
            ],  # noqa: S607  # fmt: skip
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=GIT_SECONDS,
            env={
                **skills.minimal_env(),
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_OPTIONAL_LOCKS": "0",
                "GIT_CEILING_DIRECTORIES": str(path.parent),
            },
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, f"{type(exc).__name__}"
    return done.returncode, (done.stdout if done.returncode == 0 else done.stderr).strip()


def git_status_data(projekt: str) -> dict[str, Any]:
    repo = _repo(projekt)
    if isinstance(repo, dict):
        return repo
    code, out = _git(repo, "status", "--porcelain=v1", "--branch")
    if code != 0:
        return _fail("Git konnte den Stand nicht lesen.", "git_failed")
    lines = out.splitlines()
    branch = lines[0].removeprefix("## ") if lines else "?"
    changed = [line[3:] for line in lines[1:]]
    return {
        "ok": True,
        "zweig": branch,
        "geaendert": len(changed),
        "dateien": changed[:MAX_FILES],
        "sauber": not changed,
    }


def git_log_data(projekt: str, anzahl: int = 5) -> dict[str, Any]:
    repo = _repo(projekt)
    if isinstance(repo, dict):
        return repo
    count = max(1, min(int(anzahl), MAX_COMMITS))
    code, out = _git(repo, "log", f"-{count}", "--format=%h\t%ad\t%s", "--date=short")
    if code != 0:
        return _fail("Git konnte den Verlauf nicht lesen.", "git_failed")
    commits = [
        dict(zip(("id", "datum", "titel"), line.split("\t", 2), strict=False))
        for line in out.splitlines()
    ]
    return {"ok": True, "commits": commits}


def git_diff_data(projekt: str, zusammenfassung: bool = True) -> dict[str, Any]:
    """Unversionierte Änderungen seit dem letzten Commit (Grundlage für ein Code-Review)."""
    repo = _repo(projekt)
    if isinstance(repo, dict):
        return repo
    args = [
        "diff",
        "HEAD",
        "--no-ext-diff",
        "--no-textconv",
        *(["--stat"] if zusammenfassung else ["--unified=3"]),
    ]
    code, out = _git(repo, *args)
    if code != 0:
        return _fail("Git konnte die Änderungen nicht lesen.", "git_failed")
    if not out:
        return {"ok": True, "leer": True, "text": "Keine Änderungen seit dem letzten Commit."}
    cut = len(out) > MAX_DIFF_CHARS
    return {"ok": True, "text": out[:MAX_DIFF_CHARS], "gekuerzt": cut}


def _load_stand() -> dict[str, Any]:
    try:
        data = json.loads(_stand_file.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    mapping: dict[str, Any] = data  # pyright: ignore[reportUnknownVariableType]
    return mapping


def _save_stand(projekt: str, entry: dict[str, Any]) -> None:
    data = _load_stand()
    data[projekt] = entry
    try:
        _stand_file.parent.mkdir(parents=True, exist_ok=True)
        _stand_file.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass  # der Stand ist Beiwerk; das Ergebnis des Laufs geht trotzdem zurück


def run_tests_data(projekt: str) -> dict[str, Any]:
    repo = _repo(projekt)
    if isinstance(repo, dict):
        return repo
    name = projekt.strip().lower()
    command = _tests.get(name)
    if command is None:
        return _fail(f"Für '{name}' ist kein Testbefehl eingerichtet.", "not_configured")
    started = time.monotonic()
    try:
        done = subprocess.run(  # noqa: S603 - Befehl stammt aus der Konfiguration, kein Shell
            command,
            cwd=repo,
            env=skills.minimal_env(),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TEST_SECONDS,
            check=False,
        )
        code, output = done.returncode, f"{done.stdout}\n{done.stderr}"
    except subprocess.TimeoutExpired:
        code, output = -1, f"Abgebrochen nach {TEST_SECONDS} Sekunden."
    except OSError as exc:
        code, output = -1, f"Testbefehl nicht startbar ({type(exc).__name__})."
    tail = "\n".join([line for line in output.splitlines() if line.strip()][-TAIL_LINES:])
    result = {
        "ok": True,
        "bestanden": code == 0,
        "code": code,
        "sekunden": round(time.monotonic() - started, 1),
        "ende": tail[-TAIL_CHARS:],
    }
    _save_stand(name, {**result, "zeit": datetime.now(TZ).isoformat(timespec="minutes")})
    return result


def build_status_data(projekt: str) -> dict[str, Any]:
    repo = _repo(projekt)
    if isinstance(repo, dict):
        return repo
    name = projekt.strip().lower()
    last = _load_stand().get(name)
    status = git_status_data(name)
    answer: dict[str, Any] = {"ok": True, "projekt": name}
    if status.get("ok"):
        answer.update(zweig=status["zweig"], geaendert=status["geaendert"])
    if isinstance(last, dict):
        saved: dict[str, Any] = last  # pyright: ignore[reportUnknownVariableType]
        answer["letzter_testlauf"] = {
            k: saved.get(k) for k in ("zeit", "bestanden", "code", "sekunden", "ende")
        }
    else:
        answer["letzter_testlauf"] = None
    return answer


@mcp.tool()
def git_status(projekt: str) -> dict[str, Any]:
    """Zweig und geänderte Dateien eines eingerichteten Projekts (nur lesen)."""
    return git_status_data(projekt)


@mcp.tool()
def git_log(projekt: str, anzahl: int = 5) -> dict[str, Any]:
    """Die letzten Commits (Kennung, Datum, Titel) eines Projekts, höchstens 20."""
    return git_log_data(projekt, anzahl)


@mcp.tool()
def git_diff(projekt: str, zusammenfassung: bool = True) -> dict[str, Any]:
    """Änderungen seit dem letzten Commit: Übersicht oder voller Diff (gekürzt) für ein
    Code-Review. Das Review selbst schreibt das Modell, dieses Werkzeug liefert nur den Stoff."""
    return git_diff_data(projekt, zusammenfassung)


@mcp.tool()
def run_tests(projekt: str) -> dict[str, Any]:
    """Startet den für das Projekt eingerichteten Testbefehl und meldet bestanden oder
    durchgefallen mit den letzten Zeilen. Dauert bis zu zehn Minuten."""
    return run_tests_data(projekt)


@mcp.tool()
def build_status(projekt: str) -> dict[str, Any]:
    """Stand eines Projekts: Zweig, offene Änderungen und Ergebnis des letzten Testlaufs."""
    return build_status_data(projekt)


@mcp.tool()
def propose_skill(
    name: str, beschreibung: str, code: str, tests: str, werkzeuge: dict[str, str]
) -> dict[str, Any]:
    """Legt eine neue Fähigkeit als Vorschlag ab (Quelltext eines MCP-Servers, Tests, Werkzeuge mit
    Risikoklasse READ, WRITE_LOCAL oder WRITE_REVERSIBLE). Es läuft nichts, nichts wird geladen."""
    return skills.propose(_skills_dir, name, beschreibung, code, tests, werkzeuge)


@mcp.tool()
def list_skills() -> dict[str, Any]:
    """Zeigt die Vorschläge für neue Fähigkeiten und ob ihre Tests bestanden sind."""
    return skills.list_skills(_skills_dir)


@mcp.tool()
def show_skill(name: str) -> dict[str, Any]:
    """Liest Quelltext und Tests eines Vorschlags, damit Master ihn prüfen kann."""
    return skills.show(_skills_dir, name)


@mcp.tool()
def preview_test_skill(name: str) -> dict[str, Any]:
    """Interne Vorschau für test_skill (führt nichts aus)."""
    return skills.preview_test(_skills_dir, name)


@mcp.tool()
def test_skill(name: str) -> dict[str, Any]:
    """Führt die Tests eines Vorschlags aus (nach Rückfrage; der Code läuft mit Masters Rechten)."""
    return skills.test_skill(_skills_dir, name)


@mcp.tool()
def preview_activate_skill(name: str) -> dict[str, Any]:
    """Interne Vorschau für activate_skill (ändert nichts)."""
    return skills.preview_activate(_skills_dir, name)


@mcp.tool()
def activate_skill(name: str) -> dict[str, Any]:
    """Gibt einen getesteten Vorschlag frei und liefert den Eintrag für jarvis.toml. Ändert
    jarvis.toml nie selbst und startet nichts."""
    return skills.activate(_skills_dir, name)


@mcp.tool()
def preview_claude_task(projekt: str, auftrag: str, bereich: str = "") -> dict[str, Any]:
    """Interne Vorschau für claude_task (startet nichts)."""
    repo = _repo(projekt)
    if isinstance(repo, dict):
        return repo
    name = projekt.strip().lower()
    return claude_tasks.preview(name, auftrag, _claude_tools.get(name, []), bereich)


@mcp.tool()
def claude_task(projekt: str, auftrag: str, bereich: str = "") -> dict[str, Any]:
    """Beauftragt Claude Code, in einem eingerichteten Projekt etwas zu bauen (Seite, Funktion,
    Korrektur). Nach Rückfrage; Arbeit in eigenem Zweig, kein Push. Stand mit claude_status.
    Optional ein Bereich (Pfad im Projekt, z. B. hud): dort läuft höchstens ein Auftrag."""
    repo = _repo(projekt)
    if isinstance(repo, dict):
        return repo
    name = projekt.strip().lower()
    return claude_tasks.start(
        _tasks_dir, repo, name, auftrag, _claude_command, _claude_tools.get(name, []), bereich
    )


@mcp.tool()
def preview_claude_push(auftrag_id: str) -> dict[str, Any]:
    """Interne Vorschau für claude_push (lädt nichts hoch)."""
    return claude_tasks.preview_push(_tasks_dir, auftrag_id)


@mcp.tool()
def claude_push(auftrag_id: str) -> dict[str, Any]:
    """Lädt den Zweig jarvis/<Nummer> eines fertigen Bau-Auftrags zu GitHub hoch, nach Rückfrage
    und erst nachdem Master das Ergebnis gesehen hat. Nie main, kein Zusammenführen."""
    return claude_tasks.push(_tasks_dir, auftrag_id)


@mcp.tool()
def claude_status(auftrag_id: str | None = None) -> dict[str, Any]:
    """Stand eines Bau-Auftrags (läuft, fertig, fehlgeschlagen) mit Ausgabe und geänderten Dateien.
    Ohne Nummer der letzte Auftrag."""
    return claude_tasks.status(_tasks_dir, auftrag_id)


@mcp.tool()
def claude_list() -> dict[str, Any]:
    """Alle Bau-Aufträge mit Projekt, Bereich, Zustand und Alter (nur lesen): was läuft gerade."""
    return claude_tasks.list_tasks(_tasks_dir)


@mcp.tool()
def claude_merge_preview(erster_auftrag: str, zweiter_auftrag: str) -> dict[str, Any]:
    """Zusammenführungs-Vorschau (nur lesen): welche Dateien zwei Aufträge desselben Projekts beide
    ändern. Zeigt nur Dateinamen und Zahlen, führt nichts zusammen."""
    return claude_tasks.merge_preview(_tasks_dir, erster_auftrag, zweiter_auftrag)


@mcp.tool()
def claude_stop(auftrag_id: str) -> dict[str, Any]:
    """Bricht einen laufenden Bau-Auftrag ab."""
    return claude_tasks.stop(_tasks_dir, auftrag_id)


def _pairs(values: list[str], what: str) -> dict[str, str]:
    result: dict[str, str] = {}
    for value in values:
        name, sep, rest = value.partition("=")
        if not sep or not name.strip() or not rest.strip():
            sys.exit(f"{what}: erwartet name=wert, bekam '{value}'.")
        key = name.strip().lower()
        if key in result:
            sys.exit(f"{what}: der Name '{key}' kommt doppelt vor.")
        result[key] = rest.strip()
    return result


def main() -> None:
    global _repos, _tests, _stand_file, _skills_dir, _tasks_dir, _claude_command, _claude_tools
    parser = argparse.ArgumentParser(prog="mcp_servers.forge")
    parser.add_argument("--repo", action="append", default=[], help="name=ordner")
    parser.add_argument("--test", action="append", default=[], help="name=befehl")
    parser.add_argument("--stand", type=Path, default=DEFAULT_STAND, help="JSON-Datei")
    parser.add_argument(
        "--faehigkeiten", type=Path, default=DEFAULT_SKILLS, help="Vorschlagsordner"
    )
    parser.add_argument("--claude-befehl", default="", help="Aufruf von Claude Code, z. B. claude")
    parser.add_argument("--claude-erlaubt", action="append", default=[], help="name=Werkzeug,...")
    parser.add_argument("--claude-ordner", type=Path, default=DEFAULT_TASKS, help="Auftragsordner")
    args = parser.parse_args()
    _claude_command = claude_tasks.parse_command(args.claude_befehl) if args.claude_befehl else []
    _claude_tools = {
        n: [t.strip() for t in v.split(";") if t.strip()]
        for n, v in _pairs(args.claude_erlaubt, "--claude-erlaubt").items()
    }
    _tasks_dir = args.claude_ordner.expanduser()
    _skills_dir = args.faehigkeiten.expanduser()
    _repos = {n: Path(p).expanduser() for n, p in _pairs(args.repo, "--repo").items()}
    _tests = {
        n: shlex.split(c, posix=sys.platform != "win32")
        for n, c in _pairs(args.test, "--test").items()
    }
    _stand_file = args.stand.expanduser()
    mcp.run(transport="stdio")
