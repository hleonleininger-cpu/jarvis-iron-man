"""Startskript am Mac: Stürzt Core oder Sprachsteuerung ab, startet es den Teil neu. Alle Programme
sind Attrappen in einem eigenen Ordner, nichts Echtes wird gestartet oder beendet."""

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

START = Path(__file__).parents[2] / "scripts" / "jarvis-start.command"
REAL_PATHS = "/opt/homebrew/bin:/usr/local/bin:"
FAKES = {
    "curl": 'case "$*" in *:8765/*) [ -e "$HOME/core-an" ] ;; esac',
    "sleep": 'exec /bin/sleep "$([ "$1" = 5 ] && echo 0.1 || echo "$1")"',
    "caffeinate": "exec /bin/sleep 30",
    "node": "", "npm": "exec /bin/sleep 30", "ollama": "", "open": "",
    "uv": """case "$*" in
*"jarvis serve") echo $$ >>"$HOME/core.pid"; : >"$HOME/core-an"; exec /bin/sleep 30 ;;
*"voice run") echo $$ >>"$HOME/stimme.pid"; [ -e "$HOME/kaputt" ] && exit 3; exec /bin/sleep 30 ;;
esac""",
}  # fmt: skip

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="braucht bash")


class Started:
    def __init__(self, home: Path) -> None:
        self.home = home
        fakes = home / ".local" / "bin"
        fakes.mkdir(parents=True)
        for name, body in FAKES.items():
            (fakes / name).write_text(f"#!/bin/bash\n{body}\n")
            (fakes / name).chmod(0o755)
        # Eine Kopie im eigenen Ordner, die nur die Attrappen findet.
        for folder in ("scripts", "core", "hud"):
            (home / folder).mkdir()
        script = START.read_text(encoding="utf-8")
        assert REAL_PATHS in script
        copy = home / "scripts" / START.name
        copy.write_text(script.replace(REAL_PATHS, ""), encoding="utf-8")
        self.log = (home / "ausgabe").open("wb")
        self.process = subprocess.Popen(  # noqa: S603
            ["/bin/bash", str(copy), "--leise"],
            env={"HOME": str(home), "PATH": "/usr/bin:/bin"},
            stdout=self.log, stderr=self.log, start_new_session=True,
        )  # fmt: skip

    def starts(self, part: str) -> list[int]:
        file = self.home / f"{part}.pid"
        return [int(pid) for pid in file.read_text().split()] if file.exists() else []

    def wait_for(self, part: str, count: int) -> list[int]:
        for _ in range(100):
            if len(self.starts(part)) >= count:
                break
            time.sleep(0.1)
        return self.starts(part)

    def end(self) -> None:
        self.process.terminate()
        try:
            self.process.wait(15)
        finally:
            self.log.close()


def alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("part", ["core", "stimme"])
def test_a_crashed_part_is_started_again_and_ends_with_the_script(
    tmp_path: Path, part: str
) -> None:
    jarvis = Started(tmp_path)
    try:
        jarvis.wait_for("stimme", 1)  # startet als Letztes
        os.kill(jarvis.starts(part)[0], 9)  # SIGKILL; den Namen kennt Python unter Windows nicht
        assert len(jarvis.wait_for(part, 2)) == 2
    finally:
        jarvis.end()
    assert not any(alive(pid) for name in ("core", "stimme") for pid in jarvis.starts(name))


def test_a_part_that_never_runs_is_given_up_and_said(tmp_path: Path) -> None:
    (tmp_path / "kaputt").touch()
    jarvis = Started(tmp_path)
    try:
        assert len(jarvis.wait_for("stimme", 6)) == 6  # ein Start und fünf Versuche
        time.sleep(1)
        assert len(jarvis.starts("stimme")) == 6 and len(jarvis.starts("core")) == 1
    finally:
        jarvis.end()
    assert "Sprachsteuerung bleibt aus" in (tmp_path / "ausgabe").read_text()
