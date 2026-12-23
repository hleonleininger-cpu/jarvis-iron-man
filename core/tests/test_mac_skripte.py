"""Mac: Variablennamen im Fensterskript dürfen keine AppleScript-Wörter sein (M17.21).

`front` etwa liest AppleScript als `beginning`: das Skript scheiterte immer. Geprüft wird jeder
Name mit dem echten `osascript` und den Begriffen von System Events, ohne Ereignisse zu senden."""

import re
import subprocess
import sys

import pytest

from mcp_servers.pc import mac

NAMES = sorted(set(re.findall(r"^set (\w+) to ", mac.PLACE_SCRIPT, re.MULTILINE)))


@pytest.mark.skipif(sys.platform != "darwin", reason="braucht das osascript von macOS")
@pytest.mark.parametrize("name", NAMES)
def test_variable_in_the_place_script_can_be_assigned(name: str) -> None:
    script = [
        'using terms from application "System Events"',
        f"set {name} to 1",
        f"return {name}",
        "end using terms from",
    ]
    command = ["/usr/bin/osascript"]
    for line in script:
        command += ["-e", line]

    done = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)  # noqa: S603

    assert (done.returncode, done.stdout.strip()) == (0, "1"), done.stderr


def test_the_place_script_assigns_variables() -> None:
    assert NAMES
