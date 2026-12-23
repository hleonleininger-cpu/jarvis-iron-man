"""Schnittstelle zum Bildschirm (M4.5, M4.6). Der Server `screen` kennt nur diese Schnittstelle;
die Windows-Umsetzung steht in `windows.py`, Tests nutzen eine Attrappe. Auf anderen Systemen
antwortet `Unsupported` ehrlich "nur unter Windows".
"""

import struct
import zlib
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


def png_bytes(image: Image) -> bytes:
    """BGRA -> PNG ohne Zusatzpaket (zlib aus der Standardbibliothek)."""
    rgba = bytearray(image.bgra)
    rgba[0::4], rgba[2::4] = image.bgra[2::4], image.bgra[0::4]
    stride = image.width * 4
    raw = b"".join(
        b"\x00" + bytes(rgba[row * stride : (row + 1) * stride]) for row in range(image.height)
    )

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", image.width, image.height, 8, 6, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 6))
        + chunk(b"IEND", b"")
    )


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

    def picture(self, area: Area) -> bytes:
        """PNG für das lokale Bildmodell (M17.3)."""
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

    def picture(self, area: Area) -> bytes:
        raise self._no()


def default_adapter() -> ScreenAdapter:
    import sys

    if sys.platform == "win32":
        from mcp_servers.screen.windows import WindowsScreen

        return WindowsScreen()
    if sys.platform == "darwin":
        from mcp_servers.screen.mac import MacScreen

        return MacScreen()
    return Unsupported()
