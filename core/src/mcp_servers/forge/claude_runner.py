"""Läufer für einen Bau-Auftrag (M10.4): startet Claude Code, wartet und schreibt das Ergebnis.

Aufruf: `python -m mcp_servers.forge.claude_runner <auftragsordner>`. Läuft losgelöst vom Server.
Der Auftrag geht über stdin an Claude Code. Danach committet der Läufer das Ergebnis selbst, ohne
Hooks des Projekts (Claude darf weder `git commit` noch `git add` aufrufen). Bei Abbruch oder
Zeitgrenze werden Claude und alle Nachfahren beendet.
"""

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from types import FrameType

import psutil

from mcp_servers.forge.claude_tasks import (
    MAX_RUN_SECONDS,
    OUTPUT,
    PRIVATE_FILE,
    STATUS,
    build_command,
    kill_tree,
)
from mcp_servers.forge.skills import minimal_env


def _status(folder: Path, data: dict[str, object]) -> None:
    path = folder / STATUS
    path.write_text(json.dumps(data), encoding="utf-8")
    path.chmod(PRIVATE_FILE)


def _commit(work: str, task_id: str) -> None:
    """Hält das Ergebnis fest, damit der Zweig es enthält. Ohne Hooks, ohne Prüfung."""
    base = ["git", "-C", work, "-c", "core.hooksPath=/dev/null", "-c", "core.fsmonitor=false"]
    env = {**minimal_env(), "GIT_TERMINAL_PROMPT": "0"}
    for args in (
        ["add", "-A"],
        ["-c", "user.name=Jarvis", "-c", "user.email=jarvis@localhost",
         "commit", "--no-verify", "-q", "-m", f"Jarvis Bau-Auftrag {task_id}"],
    ):  # fmt: skip
        subprocess.run(  # noqa: S603 - feste Argumente
            [*base, *args], env=env, capture_output=True, timeout=120, check=False
        )


def main() -> None:
    folder = Path(sys.argv[1])
    spec = json.loads((folder / "auftrag.json").read_text(encoding="utf-8"))
    work = str(folder / "arbeit")  # nie ein Pfad aus der Datei
    start = time.time()
    me = os.getpid()
    base_state = {"start": start, "pid": me, "pid_zeit": psutil.Process(me).create_time()}
    _status(folder, {"zustand": "laeuft", **base_state})

    def _terminate(_signum: int, _frame: FrameType | None) -> None:
        kill_tree(me)  # Nachfahren zuerst, dann der Läufer selbst
        sys.exit(1)

    signal.signal(signal.SIGTERM, _terminate)
    env = {k: v for k, v in minimal_env().items() if k != "PYTHONPATH"}
    code = -1
    with (folder / OUTPUT).open("w", encoding="utf-8") as out:
        out.flush()
        os.chmod(folder / OUTPUT, PRIVATE_FILE)
        try:
            with subprocess.Popen(  # noqa: S603 - Befehl aus der Konfiguration, kein Shell
                build_command(spec),
                cwd=work,
                env=env,
                stdin=subprocess.PIPE,
                stdout=out,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
            ) as proc:
                try:
                    proc.communicate(input=spec["auftrag"], timeout=MAX_RUN_SECONDS)
                    code = proc.returncode
                except subprocess.TimeoutExpired:
                    kill_tree(proc.pid)
                    out.write("\nAbgebrochen: Zeitgrenze erreicht.\n")
        except OSError as exc:
            out.write(f"Nicht startbar ({type(exc).__name__}).\n")
    _commit(work, spec["id"])
    _status(
        folder,
        {"zustand": "fertig" if code == 0 else "fehlgeschlagen", "code": code, **base_state,
         "ende": time.time()},
    )  # fmt: skip


if __name__ == "__main__":
    main()
