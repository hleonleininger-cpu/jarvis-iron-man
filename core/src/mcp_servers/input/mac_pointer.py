"""Das Fenster des eigenen Zeigers am Mac (M17.7): ein kleines Swift-Programm (pointer.swift), beim
ersten Mal mit den vorhandenen Command Line Tools übersetzt, ohne Zusatzpaket. Es bekommt Ort und
Bild über die Eingabe und endet, sobald sie zugeht."""

import struct
import subprocess
from collections.abc import Callable
from pathlib import Path

from mcp_servers.camera.mac import helper_program
from mcp_servers.input.pointer import SIZE

SOURCE = Path(__file__).with_name("pointer.swift")
CLOSE_SECONDS = 1.0


def _program() -> Path:
    return helper_program(SOURCE, "zeiger")


class PointerWindow:
    def __init__(self, program: Callable[[], Path] = _program) -> None:
        self.process = subprocess.Popen(  # noqa: S603
            [str(program()), str(SIZE)],
            stdin=subprocess.PIPE,
            stdout=subprocess.DEVNULL,  # stdout des Servers gehört dem MCP-Protokoll
            stderr=subprocess.DEVNULL,
        )
        self._shown = b""

    def draw(self, x: int, y: int, image: bytes, alpha: int) -> None:
        assert self.process.stdin is not None
        new = b"" if image == self._shown else image
        self.process.stdin.write(struct.pack("<4i", x, y, alpha, len(new)) + new)
        self.process.stdin.flush()
        self._shown = image

    def close(self) -> None:
        try:
            self.process.communicate(timeout=CLOSE_SECONDS)
        except (OSError, subprocess.TimeoutExpired):
            self.process.kill()
            self.process.wait()
