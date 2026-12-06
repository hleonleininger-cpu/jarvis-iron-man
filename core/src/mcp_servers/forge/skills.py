"""Neue Fähigkeiten, die JARVIS sich selbst schreibt (M10.2): Vorschlag, Prüfung, Freigabe.

Ablauf mit Masters Hand an jeder Stelle:
1. `propose_skill` legt Quelltext und Tests als Vorschlag ab. Nichts läuft, nichts wird geladen.
2. `show_skill` zeigt Master den Quelltext.
3. `test_skill` führt die Tests des Vorschlags aus, erst nach Rückfrage mit dem Quelltext als
   Vorschau. Es gibt keine Sandbox: der Code läuft mit Masters Rechten. Deshalb gilt: nur freigeben,
   was Master gelesen hat.
4. `activate_skill` verlangt bestandene Tests für genau diesen Quelltext (Prüfsumme) und liefert den
   Block für `jarvis.toml`. JARVIS ändert `jarvis.toml` nie selbst und startet die Fähigkeit nie;
   Master trägt den Block ein und startet den Core neu. Erst dann gibt es die neuen Werkzeuge.
"""

import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

NAME = re.compile(r"[a-z][a-z0-9_]{2,30}")
TOOL_NAME = re.compile(r"[a-z][a-z0-9_]{1,40}")
ALLOWED_RISKS = ("READ", "WRITE_LOCAL", "WRITE_REVERSIBLE")  # nie Geld, nie Nachrichten nach außen
MAX_CODE = 20_000
MAX_TOOLS = 10
MAX_PREVIEW = 6_000
TEST_SECONDS = 120
TAIL_CHARS = 1_500
BAD_IMPORT = re.compile(r"^\s*(from|import)\s+jarvis_core\b", re.MULTILINE)
STATE = "geprueft.json"
SERVER, TESTS, NOTE = "server.py", "test_server.py", "BESCHREIBUNG.txt"


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _dir(base: Path, name: str) -> Path | dict[str, Any]:
    cleaned = name.strip().lower()
    if not NAME.fullmatch(cleaned):
        return _fail(
            "Der Name beginnt mit einem Buchstaben und hat 3 bis 31 Zeichen aus a-z, 0-9 und _."
        )
    return base / cleaned


def _fingerprint(folder: Path) -> str:
    digest = hashlib.sha256()
    for file in (SERVER, TESTS):
        digest.update((folder / file).read_bytes())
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
    code = (folder / SERVER).read_text(encoding="utf-8")[:MAX_PREVIEW]
    tests = (folder / TESTS).read_text(encoding="utf-8")[:MAX_PREVIEW]
    return {
        "ok": True,
        "vorschau": f"Tests der Fähigkeit '{folder.name}' ausführen. Der Code läuft mit deinen "
        f"Rechten.\n--- Quelltext ---\n{code}\n--- Tests ---\n{tests}",
        "frage": "Tests ausführen?",
    }


def _state(folder: Path) -> dict[str, Any] | None:
    try:
        data = json.loads((folder / STATE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None  # pyright: ignore[reportUnknownVariableType]


def test_skill(base: Path, name: str) -> dict[str, Any]:
    folder = _existing(base, name)
    if isinstance(folder, dict):
        return folder
    env = {
        "PATH": os.environ.get("PATH", ""),
        "PYTHONPATH": str(folder),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    try:
        done = subprocess.run(  # noqa: S603 - fester Aufruf, Rückfrage mit Quelltext ging voraus
            [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", TESTS],
            cwd=folder,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=TEST_SECONDS,
            check=False,
        )
        passed, output = done.returncode == 0, f"{done.stdout}\n{done.stderr}"
    except subprocess.TimeoutExpired:
        passed, output = False, f"Abgebrochen nach {TEST_SECONDS} Sekunden."
    tail = "\n".join([ln for ln in output.splitlines() if ln.strip()][-10:])[-TAIL_CHARS:]
    (folder / STATE).write_text(
        json.dumps({"bestanden": passed, "pruefsumme": _fingerprint(folder)}), encoding="utf-8"
    )
    return {"ok": True, "bestanden": passed, "ende": tail}


def preview_activate(base: Path, name: str) -> dict[str, Any]:
    folder = _existing(base, name)
    if isinstance(folder, dict):
        return folder
    return {
        "ok": True,
        "vorschau": f"Fähigkeit '{folder.name}' freigeben. Das liefert nur den Eintrag für "
        "jarvis.toml; eingetragen und gestartet wird erst, wenn du es selbst tust.",
        "frage": "Freigeben?",
    }


def activate(base: Path, name: str) -> dict[str, Any]:
    folder = _existing(base, name)
    if isinstance(folder, dict):
        return folder
    state = _state(folder)
    if (
        state is None
        or not state.get("bestanden")
        or state.get("pruefsumme") != _fingerprint(folder)
    ):
        return _fail(
            "Die Tests sind für diesen Stand noch nicht bestanden (test_skill zuerst).",
            "not_tested",
        )
    tools: dict[str, str] = _meta(folder).get("werkzeuge") or {}
    lines = [
        f"[mcp_servers.{folder.name}]",
        'command = "python"',
        f'args = ["{(folder / SERVER).as_posix()}"]',
        "",
        f"[mcp_servers.{folder.name}.tools]",
        *(f'{tool} = "{risk}"' for tool, risk in tools.items()),
    ]
    return {
        "ok": True,
        "eintrag_fuer_jarvis_toml": "\n".join(lines),
        "hinweis": "In jarvis.toml einfügen, Core neu starten. Erst dann gibt es die Werkzeuge.",
    }
