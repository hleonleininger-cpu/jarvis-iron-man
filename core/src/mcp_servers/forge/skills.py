"""Neue Fähigkeiten, die JARVIS sich selbst schreibt (M10.2): Vorschlag, Prüfung, Freigabe.

Ablauf mit Masters Hand an jeder Stelle:
1. `propose_skill` legt Quelltext und Tests als Vorschlag ab. Nichts läuft, nichts wird geladen.
2. `show_skill` zeigt Master den Quelltext.
3. `test_skill` führt die Tests des Vorschlags aus, erst nach Rückfrage mit dem vollständigen
   Quelltext als Vorschau. Es gibt keine Sandbox: der Code läuft mit Masters Rechten. Deshalb gilt:
   nur freigeben, was Master gelesen hat. Ändert ein Testlauf den Ordner (Quelltext, Beschreibung,
   neue Dateien), gilt er als durchgefallen.
4. `activate_skill` verlangt bestandene Tests für genau diesen Stand (Prüfsumme über alle Dateien),
   kopiert ihn in einen eigenen Ordner `_freigegeben/<name>/` und liefert den Block für
   `jarvis.toml`, der auf diese Kopie zeigt. JARVIS ändert `jarvis.toml` nie selbst und startet die
   Fähigkeit nie; Master trägt den Block ein und startet den Core neu.

Die Prüfung auf `jarvis_core`-Importe ist ein Hinweis, keine Sicherung (Umgehungen sind möglich).
"""

import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unicodedata
from pathlib import Path
from typing import Any

import psutil

NAME = re.compile(r"[a-z][a-z0-9_]{2,30}")
TOOL_NAME = re.compile(r"[a-z][a-z0-9_]{1,40}")
ALLOWED_RISKS = ("READ", "WRITE_LOCAL", "WRITE_REVERSIBLE")  # nie Geld, nie Nachrichten nach außen
MAX_CODE = 20_000
MAX_TOOLS = 10
TEST_SECONDS = 120
TAIL_CHARS = 1_500
BAD_IMPORT = re.compile(r"^\s*(from|import)\s+jarvis_core\b", re.MULTILINE)
STATE = "geprueft.json"
SERVER, TESTS, NOTE = "server.py", "test_server.py", "BESCHREIBUNG.txt"
HASHED = (SERVER, TESTS, NOTE)  # Prüfsumme über alles, was zum Vorschlag gehört
ALLOWED_FILES = {*HASHED, STATE}
APPROVED = "_freigegeben"
IMPORTS_SERVER = re.compile(r"^\s*(from\s+server\s+import|import\s+server\b)", re.MULTILINE)
PASSED = re.compile(r"(\d+) passed")
NOT_CLEAN = re.compile(r"\d+ (skipped|error|errors|xfailed|deselected)")
ENV_KEYS = ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME", "USERPROFILE", "PATHEXT", "LANG")


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _dir(base: Path, name: str) -> Path | dict[str, Any]:
    cleaned = name.strip().lower()
    if not NAME.fullmatch(cleaned):
        return _fail(
            "Der Name beginnt mit einem Buchstaben und hat 3 bis 31 Zeichen aus a-z, 0-9 und _."
        )
    return base / cleaned


def minimal_env() -> dict[str, str]:
    """Kleine Positivliste statt der ganzen Umgebung (unter Windows braucht Python SYSTEMROOT)."""
    return {key: os.environ[key] for key in ENV_KEYS if key in os.environ}


def hidden_chars(text: str) -> bool:
    """Steuer- und Format-Zeichen (auch Bidi, "Trojan Source") außer Zeilenumbruch und Tabulator."""
    return any(unicodedata.category(ch) in ("Cc", "Cf") and ch not in "\n\r\t" for ch in text)


def _unexpected(folder: Path) -> list[str]:
    """Alles im Ordner, was nicht zum Vorschlag gehört (Dateien, Unterordner, Symlinks)."""
    return sorted(p.name for p in folder.iterdir() if p.name not in ALLOWED_FILES or p.is_symlink())


def _fingerprint(folder: Path) -> str | None:
    """Prüfsumme über den ganzen Vorschlag; None bei fehlenden oder fremden Dateien im Ordner."""
    try:
        if _unexpected(folder):
            return None
        digest = hashlib.sha256()
        for file in HASHED:
            digest.update(file.encode())
            digest.update((folder / file).read_bytes())
    except OSError:
        return None
    return digest.hexdigest()


def propose(
    base: Path, name: str, beschreibung: str, code: str, tests: str, werkzeuge: dict[str, str]
) -> dict[str, Any]:
    folder = _dir(base, name)
    if isinstance(folder, dict):
        return folder
    if not beschreibung.strip() or len(beschreibung) > 500:
        return _fail("Die Beschreibung fehlt oder ist länger als 500 Zeichen.")
    if not code.strip() or not tests.strip():
        return _fail("Quelltext und Tests sind beide nötig (kein Vorschlag ohne Tests).")
    if len(code) > MAX_CODE or len(tests) > MAX_CODE:
        return _fail(f"Quelltext und Tests dürfen je höchstens {MAX_CODE} Zeichen lang sein.")
    if hidden_chars(code) or hidden_chars(tests):
        return _fail(
            "Quelltext und Tests dürfen keine Steuer- oder unsichtbaren Zeichen enthalten."
        )
    if not IMPORTS_SERVER.search(tests):
        return _fail("Die Tests müssen den Quelltext importieren (from server import ...).")
    if BAD_IMPORT.search(code) or BAD_IMPORT.search(tests):
        return _fail(
            "Fähigkeiten laufen als eigener Prozess und importieren nichts aus jarvis_core."
        )
    if not 1 <= len(werkzeuge) <= MAX_TOOLS:
        return _fail(f"werkzeuge: 1 bis {MAX_TOOLS} Einträge (Name -> Risikoklasse).")
    for tool, risk in werkzeuge.items():
        if not TOOL_NAME.fullmatch(tool):
            return _fail(f"Ungültiger Werkzeugname '{tool}'.")
        if risk not in ALLOWED_RISKS:
            return _fail(
                f"Risikoklasse für '{tool}' muss eine von {', '.join(ALLOWED_RISKS)} sein."
            )
    if folder.exists():
        return _fail(
            f"Zu '{folder.name}' gibt es schon einen Vorschlag. Neuer Name nötig.", "exists"
        )
    folder.mkdir(parents=True)
    (folder / SERVER).write_text(code, encoding="utf-8")
    (folder / TESTS).write_text(tests, encoding="utf-8")
    (folder / NOTE).write_text(
        json.dumps(
            {"beschreibung": beschreibung.strip(), "werkzeuge": werkzeuge}, ensure_ascii=False
        ),
        encoding="utf-8",
    )
    return {
        "ok": True,
        "vorschlag": folder.name,
        "naechster_schritt": "Master den Quelltext zeigen (show_skill), dann test_skill.",
    }


def _meta(folder: Path) -> dict[str, Any]:
    try:
        data = json.loads((folder / NOTE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}  # pyright: ignore[reportUnknownVariableType]


def _existing(base: Path, name: str) -> Path | dict[str, Any]:
    folder = _dir(base, name)
    if isinstance(folder, dict):
        return folder
    if not (folder / SERVER).is_file():
        return _fail(f"Kein Vorschlag mit dem Namen '{name}'.", "not_found")
    return folder


def list_skills(base: Path) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    if base.is_dir():
        for folder in sorted(p for p in base.iterdir() if (p / SERVER).is_file()):
            state = _state(folder)
            entries.append(
                {
                    "name": folder.name,
                    "beschreibung": _meta(folder).get("beschreibung", ""),
                    "geprueft": state is not None
                    and state.get("pruefsumme") == _fingerprint(folder),
                    "bestanden": bool(state and state.get("bestanden")),
                }
            )
    return {"ok": True, "vorschlaege": entries}


def show(base: Path, name: str) -> dict[str, Any]:
    folder = _existing(base, name)
    if isinstance(folder, dict):
        return folder
    code = (folder / SERVER).read_text(encoding="utf-8")
    tests = (folder / TESTS).read_text(encoding="utf-8")
    return {"ok": True, "name": folder.name, "werkzeuge": _meta(folder).get("werkzeuge"),
            "quelltext": code, "tests": tests}  # fmt: skip


def preview_test(base: Path, name: str) -> dict[str, Any]:
    folder = _existing(base, name)
    if isinstance(folder, dict):
        return folder
    try:
        code = (folder / SERVER).read_text(encoding="utf-8")
        tests = (folder / TESTS).read_text(encoding="utf-8")
    except OSError:
        return _fail("Der Vorschlag ist unvollständig.", "broken")
    extra = _unexpected(folder)
    if extra:
        return _fail(f"Unerwartete Einträge im Vorschlagsordner: {', '.join(extra)}.", "unexpected")
    declared = _valid_tools(_meta(folder).get("werkzeuge")) or {}
    tools = ", ".join(f"{tool} ({risk})" for tool, risk in declared.items())
    return {
        "ok": True,
        "vorschau": f"Tests der Fähigkeit '{folder.name}' ausführen. Der Code läuft mit deinen "
        f"Rechten.\nWerkzeuge: {tools}\n--- Quelltext (vollständig) ---\n{code}\n"
        f"--- Tests (vollständig) ---\n{tests}",
        "frage": "Tests ausführen?",
    }


def _state(folder: Path) -> dict[str, Any] | None:
    try:
        data = json.loads((folder / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None  # pyright: ignore[reportUnknownVariableType]


def _is_tested(folder: Path, state: dict[str, Any] | None) -> bool:
    current = _fingerprint(folder)
    return bool(state and current and state.get("pruefsumme") == current)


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


def run_limited(
    command: list[str], cwd: Path, env: dict[str, str], seconds: float
) -> subprocess.CompletedProcess[str]:
    """Wie `subprocess.run` mit Zeitgrenze, beendet dabei aber auch alle Nachfahren. Sonst liefe
    hinter "uv run pytest" der eigentliche Testlauf weiter, und unter Windows hinge der Aufruf an
    dessen offener Ausgabe."""
    with subprocess.Popen(  # noqa: S603 - Befehl aus der Konfiguration oder fest, kein Shell
        command,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
    ) as proc:
        try:
            out, err = proc.communicate(timeout=seconds)
        except BaseException:
            kill_tree(proc.pid)
            raise
    return subprocess.CompletedProcess(command, proc.returncode, out, err)


def _run_pytest(folder: Path) -> tuple[bool, str]:
    with tempfile.TemporaryDirectory() as scratch:
        ini = Path(scratch) / "pytest.ini"
        ini.write_text("[pytest]\n", encoding="utf-8")
        env = {
            **minimal_env(),
            "PYTHONPATH": str(folder),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
        }
        try:
            done = run_limited(  # fester Aufruf, Rückfrage mit Quelltext ging voraus
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "-p",
                    "no:cacheprovider",
                    "-c",
                    str(ini),
                    "--rootdir",
                    str(folder),
                    "--confcutdir",
                    str(folder),
                    "-o",
                    "addopts=",
                    TESTS,
                ],  # fmt: skip
                cwd=folder,
                env=env,
                seconds=TEST_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return False, f"Abgebrochen nach {TEST_SECONDS} Sekunden."
        except OSError as exc:
            return False, f"Testlauf nicht startbar ({type(exc).__name__})."
    output = f"{done.stdout}\n{done.stderr}"
    lines = [ln for ln in output.splitlines() if ln.strip()]
    text = "\n".join(lines[-10:])[-TAIL_CHARS:]
    last = lines[-1] if lines else ""
    clean = bool(PASSED.search(last)) and not NOT_CLEAN.search(last)
    return done.returncode == 0 and clean, text


def test_skill(base: Path, name: str) -> dict[str, Any]:
    folder = _existing(base, name)
    if isinstance(folder, dict):
        return folder
    before = _fingerprint(folder)
    if before is None:
        return _fail("Der Vorschlagsordner ist unvollständig oder enthält Fremdes.", "unexpected")
    passed, tail = _run_pytest(folder)
    after = _fingerprint(folder)
    if after != before:
        passed = False
        tail = (
            "Der Testlauf hat den Vorschlag verändert (Dateien, Quelltext). Gilt als durchgefallen."
        )
    try:
        (folder / STATE).write_text(
            json.dumps({"bestanden": passed, "pruefsumme": before}), encoding="utf-8"
        )
    except OSError:
        return _fail("Das Ergebnis konnte nicht gespeichert werden.", "write_failed")
    return {"ok": True, "bestanden": passed, "ende": tail}


def preview_activate(base: Path, name: str) -> dict[str, Any]:
    folder = _existing(base, name)
    if isinstance(folder, dict):
        return folder
    return {
        "ok": True,
        "vorschau": f"Fähigkeit '{folder.name}' freigeben. Das kopiert den getesteten Stand und "
        "liefert nur den Eintrag für jarvis.toml; eingetragen und gestartet wird erst, wenn du "
        "es selbst tust.",
        "frage": "Freigeben?",
    }


def _valid_tools(tools: object) -> dict[str, str] | None:
    if not isinstance(tools, dict) or not 1 <= len(tools) <= MAX_TOOLS:  # pyright: ignore[reportUnknownArgumentType]
        return None
    checked: dict[str, str] = {}
    for tool, risk in tools.items():  # pyright: ignore[reportUnknownVariableType]
        if not (isinstance(tool, str) and isinstance(risk, str)):
            return None
        if not TOOL_NAME.fullmatch(tool) or risk not in ALLOWED_RISKS:
            return None
        checked[tool] = risk
    return checked


def activate(base: Path, name: str) -> dict[str, Any]:
    folder = _existing(base, name)
    if isinstance(folder, dict):
        return folder
    if not _is_tested(folder, _state(folder)) or not (_state(folder) or {}).get("bestanden"):
        return _fail(
            "Die Tests sind für diesen Stand noch nicht bestanden (test_skill zuerst).",
            "not_tested",
        )
    tools = _valid_tools(_meta(folder).get("werkzeuge"))
    if tools is None:
        return _fail("Die Werkzeugliste des Vorschlags ist ungültig.", "invalid_tools")
    target = base / APPROVED / folder.name
    try:
        if target.exists():
            for file in target.iterdir():
                file.chmod(stat.S_IRUSR | stat.S_IWUSR)  # Windows löscht sonst nicht
            shutil.rmtree(target)
        target.mkdir(parents=True)
        shutil.copyfile(folder / SERVER, target / SERVER)
        (target / SERVER).chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
    except OSError:
        return _fail("Der getestete Stand konnte nicht kopiert werden.", "write_failed")
    digest = hashlib.sha256((target / SERVER).read_bytes()).hexdigest()
    lines = [
        f"# Fähigkeit {folder.name}, freigegebener Stand, SHA-256 {digest}",
        f"[mcp_servers.{folder.name}]",
        'command = "python"',
        f"args = [{json.dumps('-I')}, {json.dumps((target / SERVER).as_posix())}]",
        "",
        f"[mcp_servers.{folder.name}.tools]",
        *(f'{tool} = "{risk}"' for tool, risk in tools.items()),
    ]
    return {
        "ok": True,
        "eintrag_fuer_jarvis_toml": "\n".join(lines),
        "hinweis": "In jarvis.toml einfügen, Core neu starten. Erst dann gibt es die Werkzeuge.",
    }
