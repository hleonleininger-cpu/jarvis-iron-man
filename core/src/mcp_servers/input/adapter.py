"""Schnittstelle zu Maus und Tastatur (M4.7). Der Server `input` kennt nur diese Schnittstelle;
die Windows-Umsetzung steht in `windows.py` (SendInput), die Mac-Umsetzung in `mac.py`
(Bedienungshilfen, M17.7), Tests nutzen eine Attrappe. Auf anderen Systemen antwortet
`Unsupported` ehrlich.
"""

from dataclasses import dataclass
from typing import Literal, Protocol

type Button = Literal["links", "rechts"]


class InputError(Exception):
    """Etwas ging am System nicht (deutsche Meldung, nie mit getipptem Text)."""


@dataclass(frozen=True)
class Window:
    handle: int
    title: str
    exe: str  # Programmname des Fensters, z. B. "notepad.exe" ("" = unbekannt)


@dataclass(frozen=True)
class Control:
    """Ein benanntes Element in einem Fenster; x, y ist seine Mitte in Bildschirmpixeln."""

    name: str
    kind: str  # "Schaltfläche", "Feld", "Link", ...
    x: int
    y: int
    password: bool = False


class InputAdapter(Protocol):
    """Freiwillig dazu: `mac` (True am Mac), `pointer` (eigener Zeiger, pointer.py) sowie `hidden`
    und `fetch` (Mac: Apps mit Fenstern auf anderen Schreibtischen finden und holen)."""

    def windows(self) -> list[Window]:
        """Sichtbare Fenster mit Titel, vorderstes zuerst (minimierte eingeschlossen)."""
        ...

    def foreground(self) -> int:
        """Kennung des Fensters im Vordergrund (0 ohne Fenster)."""
        ...

    def activate(self, window: int) -> None:
        """Holt das Fenster nach vorne (wiederherstellen, falls minimiert)."""
        ...

    def rect(self, window: int) -> tuple[int, int, int, int]:
        """Fenster in Bildschirmpixeln: links, oben, rechts, unten."""
        ...

    def cursor(self) -> tuple[int, int]:
        """Mausposition in Bildschirmpixeln."""
        ...

    def click(self, x: int, y: int, button: Button, double: bool) -> None: ...

    def scroll(self, x: int, y: int, notches: int) -> None:
        """Mausrad an der Stelle; positiv nach oben, negativ nach unten."""
        ...

    def type_text(self, text: str) -> None:
        """Tippt Text als Unicode-Zeichen (unabhängig vom Tastaturlayout)."""
        ...

    def press(self, keys: list[int]) -> None:
        """Drückt die virtuellen Tastencodes nacheinander und lässt sie rückwärts los."""
        ...

    def password_focused(self) -> bool:
        """Steht der Eingabefokus in einem Passwortfeld? Nur klassische Win32-Felder sicher."""
        ...

    def controls(self, window: int) -> list[Control]:
        """Sichtbare, benannte Elemente des Fensters in Seitenreihenfolge (Pilot, M17.6)."""
        ...

    def focused(self) -> Control | None:
        """Das Element mit dem Eingabefokus, None wenn unbekannt."""
        ...

    def escape_down(self) -> bool:
        """Ist Esc gerade gedrückt (oder seit der letzten Abfrage gedrückt worden)?"""
        ...


class Unsupported:
    def _no(self) -> InputError:
        return InputError("Das geht nur auf dem Windows-PC oder am Mac.")

    def windows(self) -> list[Window]:
        raise self._no()

    def foreground(self) -> int:
        raise self._no()

    def activate(self, window: int) -> None:
        raise self._no()

    def rect(self, window: int) -> tuple[int, int, int, int]:
        raise self._no()

    def cursor(self) -> tuple[int, int]:
        raise self._no()

    def click(self, x: int, y: int, button: Button, double: bool) -> None:
        raise self._no()

    def scroll(self, x: int, y: int, notches: int) -> None:
        raise self._no()

    def type_text(self, text: str) -> None:
        raise self._no()

    def press(self, keys: list[int]) -> None:
        raise self._no()

    def password_focused(self) -> bool:
        raise self._no()

    def controls(self, window: int) -> list[Control]:
        raise self._no()

    def focused(self) -> Control | None:
        raise self._no()

    def escape_down(self) -> bool:
        return False


def default_adapter() -> InputAdapter:
    import sys

    if sys.platform == "win32":
        from mcp_servers.input.windows import WindowsInput

        return WindowsInput()
    if sys.platform == "darwin":
        from mcp_servers.input.mac import MacInput

        return MacInput()
    return Unsupported()
