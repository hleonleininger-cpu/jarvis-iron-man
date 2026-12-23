"""Mac: Variablennamen im Fensterskript dürfen keine AppleScript-Wörter sein (M17.21).

`front` etwa liest AppleScript als `beginning`: das Skript scheiterte immer. Geprüft wird jeder
Name mit dem echten `osascript` und den Begriffen von System Events, ohne Ereignisse zu senden."""

import re
import subprocess
import sys
from pathlib import Path

import pytest

from mcp_servers.apple import notes, organizer
from mcp_servers.pc import mac

SCRIPTS = {
    "System Events": [mac.PLACE_SCRIPT],
    "Notes": [notes.SEARCH_SCRIPT, notes.READ_SCRIPT],
    "Reminders": [organizer.REMINDERS_SCRIPT],
    "Contacts": [organizer.CONTACTS_SCRIPT],
}
NAMES = sorted(
    {
        (app, name)
        for app, scripts in SCRIPTS.items()
        for script in scripts
        for name in re.findall(r"^\s*set (\w+) to ", script, re.MULTILINE)
    }
)


@pytest.mark.skipif(sys.platform != "darwin", reason="braucht das osascript von macOS")
@pytest.mark.parametrize(("app", "name"), NAMES)
def test_variable_in_the_script_can_be_assigned(app: str, name: str) -> None:
    script = [
        f'using terms from application "{app}"',
        f"set {name} to 1",
        f"return {name}",
        "end using terms from",
    ]
    command = ["/usr/bin/osascript"]
    for line in script:
        command += ["-e", line]

    done = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)  # noqa: S603

    assert (done.returncode, done.stdout.strip()) == (0, "1"), done.stderr


def test_every_script_is_checked() -> None:
    assert {app for app, _ in NAMES} == set(SCRIPTS)


@pytest.mark.skipif(sys.platform != "darwin", reason="braucht osacompile")
@pytest.mark.parametrize(
    "script", [script for scripts in SCRIPTS.values() for script in scripts if "on run" in script]
)
def test_script_compiles(script: str, tmp_path: Path) -> None:
    source = tmp_path / "skript.applescript"
    source.write_text(script, encoding="utf-8")
    command = ["/usr/bin/osacompile", "-o", str(tmp_path / "skript.scpt"), str(source)]

    done = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)  # noqa: S603

    assert done.returncode == 0, done.stderr
