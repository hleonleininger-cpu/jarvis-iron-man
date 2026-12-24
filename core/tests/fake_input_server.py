"""Server `input` mit Attrappe statt Windows, als echter Prozess (Not-Aus-Test, M4.7).

argv[1]: Protokolldatei (eine Zeile je ausgeführtem Schritt), argv[2]: Not-Aus-Marke,
argv[3] "ohne-feld": meldet kein Eingabefeld mit der Schreibmarke.
Jeder Schritt dauert 0,3 s, damit der Test mitten in der Folge stoppen kann.
"""

import sys
from pathlib import Path

from mcp_servers.input import server
from mcp_servers.input.adapter import Button, Control, Window

LOG = Path(sys.argv[1])


class SlowInput:
    def windows(self) -> list[Window]:
        return [Window(7, "Editor - Notiz.txt", "notepad.exe")]

    def foreground(self) -> int:
        return 7

    def activate(self, window: int) -> None:
        del window

    def rect(self, window: int) -> tuple[int, int, int, int]:
        del window
        return (100, 100, 900, 700)

    def cursor(self) -> tuple[int, int]:
        return (500, 500)

    def _step(self, what: str) -> None:
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(what + "\n")

    def click(self, x: int, y: int, button: Button, double: bool) -> None:
        self._step(f"klick {x} {y}")

    def scroll(self, x: int, y: int, notches: int) -> None:
        self._step("scrollen")

    def type_text(self, text: str) -> None:
        self._step("tippen")

    def press(self, keys: list[int]) -> None:
        self._step("tasten")

    def password_focused(self) -> bool:
        return False

    def controls(self, window: int) -> list[Control]:
        return []

    def focused(self) -> Control | None:
        return None if "ohne-feld" in sys.argv else Control("Text-Editor", "Feld", 500, 400)

    def escape_down(self) -> bool:
        return False


if __name__ == "__main__":
    server.configure(marker=Path(sys.argv[2]))
    server._adapter = SlowInput()  # pyright: ignore[reportPrivateUsage]
    server.STEP_PAUSE = 0.3
    server.mcp.run(transport="stdio")
