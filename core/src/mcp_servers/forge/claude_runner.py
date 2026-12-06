"""Läufer für einen Bau-Auftrag (M10.4): startet Claude Code, wartet und schreibt das Ergebnis.

Aufruf: `python -m mcp_servers.forge.claude_runner <auftragsordner>`. Läuft losgelöst vom Server.
"""

import json
import os
import subprocess
import sys
import time
from pathlib import Path

from mcp_servers.forge.claude_tasks import MAX_RUN_SECONDS, OUTPUT, STATUS, build_command


def _status(folder: Path, data: dict[str, object]) -> None:
    (folder / STATUS).write_text(json.dumps(data), encoding="utf-8")


def main() -> None:
    folder = Path(sys.argv[1])
    spec = json.loads((folder / "auftrag.json").read_text(encoding="utf-8"))
    start = time.time()
    _status(folder, {"zustand": "laeuft", "start": start, "pid": os.getpid()})
    code = -1
    try:
        with (folder / OUTPUT).open("w", encoding="utf-8") as out:
            done = subprocess.run(  # noqa: S603 - Befehl aus der Konfiguration, kein Shell
                build_command(spec),
                cwd=spec["arbeit"],
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=subprocess.STDOUT,
                timeout=MAX_RUN_SECONDS,
                check=False,
            )
        code = done.returncode
    except subprocess.TimeoutExpired:
        (folder / OUTPUT).open("a", encoding="utf-8").write("\nAbgebrochen: Zeitgrenze erreicht.\n")
    except OSError as exc:
        (folder / OUTPUT).write_text(f"Nicht startbar ({type(exc).__name__}).\n", encoding="utf-8")
    _status(
        folder,
        {"zustand": "fertig" if code == 0 else "fehlgeschlagen", "code": code, "start": start,
         "ende": time.time()},
    )  # fmt: skip


if __name__ == "__main__":
    main()
