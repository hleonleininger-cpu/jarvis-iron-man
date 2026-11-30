"""Schnittstelle zum Bildschirm (M4.5, M4.6). Der Server `screen` kennt nur diese Schnittstelle;
die Windows-Umsetzung steht in `windows.py`, Tests nutzen eine Attrappe. Auf anderen Systemen
antwortet `Unsupported` ehrlich "nur unter Windows".
"""

from dataclasses import dataclass
from typing import Literal, Protocol

type Area = Literal["fenster", "bildschirm"]


class ScreenError(Exception):
    """Etwas ging am System nicht (deutsche Meldung, nie mit Bildschirminhalt)."""


@dataclass(frozen=True)
class Image:
    """Bild im Arbeitsspeicher: Breite, Höhe, Pixel als BGRA, Zeile für Zeile von oben."""

    width: int
    height: int
    bgra: bytes


class ScreenAdapter(Protocol):
    def foreground_title(self) -> str:
        """Titel des Fensters im Vordergrund ("" ohne Fenster)."""
        ...

    def window_titles(self) -> list[str]:
        """Titel aller sichtbaren, nicht minimierten Fenster, vorderstes zuerst."""
        ...

    def capture(self, area: Area) -> Image:
        """Aufnahme des Vordergrundfensters oder des ganzen (Haupt-)Bildschirms."""
        ...

    async def ocr(self, image: Image) -> str:
        """Text im Bild (Windows-Texterkennung, Deutsch bevorzugt)."""
        ...

    def clipboard_text(self) -> str:
        """Text in der Zwischenablage ("" ohne Text)."""
        ...


class Unsupported:
    def _no(self) -> ScreenError:
        return ScreenError("Das geht nur auf dem Windows-PC.")

    def foreground_title(self) -> str:
        raise self._no()

    def window_titles(self) -> list[str]:
        raise self._no()

    def capture(self, area: Area) -> Image:
        raise self._no()

    async def ocr(self, image: Image) -> str:
        raise self._no()

    def clipboard_text(self) -> str:
        raise self._no()


def default_adapter() -> ScreenAdapter:
    import sys

    if sys.platform == "win32":
        from mcp_servers.screen.windows import WindowsScreen

        return WindowsScreen()
    return Unsupported()
