# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Windows-Umsetzung für den Bildschirm (M4.5, M4.6): Aufnahme über ctypes (GDI, BitBlt), Text
über die in Windows eingebaute Texterkennung (Windows.Media.Ocr über die winrt-Pakete, von Master
am 30.11. freigegeben). Wird nur unter Windows geladen; Linux-Tests nutzen eine Attrappe.
"""

import contextlib
import ctypes
import time
from ctypes import wintypes

from mcp_servers.screen.adapter import Area, Image, ScreenError, png_bytes

_user32 = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)  # type: ignore[attr-defined]

SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
DIB_RGB_COLORS = 0
BI_RGB = 0
SM_CXSCREEN, SM_CYSCREEN = 0, 1
DPI_AWARE_PER_MONITOR_V2 = -4
MAX_TITLE = 256
OCR_LANGUAGES = ("de-DE", "de", "en-US")

_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
CF_UNICODETEXT = 13

_ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]


class _BitmapInfoHeader(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD),
        ("biWidth", wintypes.LONG),
        ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD),
        ("biBitCount", wintypes.WORD),
        ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD),
        ("biXPelsPerMeter", wintypes.LONG),
        ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD),
        ("biClrImportant", wintypes.DWORD),
    ]


def _setup() -> None:
    """Typen festlegen (64-Bit-Zeiger) und echte Pixel statt skalierter (DPI) verlangen."""
    _user32.EnumWindows.argtypes = [_ENUM_PROC, wintypes.LPARAM]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetDC.argtypes = [wintypes.HWND]
    _user32.GetDC.restype = wintypes.HDC
    _user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    _gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    _gdi32.CreateCompatibleDC.restype = wintypes.HDC
    _gdi32.CreateCompatibleBitmap.argtypes = [wintypes.HDC, ctypes.c_int, ctypes.c_int]
    _gdi32.CreateCompatibleBitmap.restype = wintypes.HBITMAP
    _gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    _gdi32.SelectObject.restype = wintypes.HGDIOBJ
    _gdi32.BitBlt.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.DWORD,
    ]  # fmt: skip
    _gdi32.GetDIBits.argtypes = [
        wintypes.HDC, wintypes.HBITMAP, wintypes.UINT, wintypes.UINT, ctypes.c_void_p,
        ctypes.POINTER(_BitmapInfoHeader), wintypes.UINT,
    ]  # fmt: skip
    _user32.OpenClipboard.argtypes = [wintypes.HWND]
    _user32.GetClipboardData.argtypes = [wintypes.UINT]
    _user32.GetClipboardData.restype = wintypes.HANDLE
    _kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    _kernel32.GlobalLock.restype = ctypes.c_void_p
    _kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    _gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    _gdi32.DeleteDC.argtypes = [wintypes.HDC]
    with contextlib.suppress(AttributeError):  # älteres Windows: dann eben skaliert
        _user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(DPI_AWARE_PER_MONITOR_V2))


_setup()


def _title(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(MAX_TITLE)
    _user32.GetWindowTextW(hwnd, buffer, MAX_TITLE)
    return buffer.value


def _grab(left: int, top: int, width: int, height: int) -> Image:
    if width <= 0 or height <= 0:
        raise ScreenError("Das Fenster hat keine sichtbare Fläche.")
    screen_dc = _user32.GetDC(None)
    memory_dc = _gdi32.CreateCompatibleDC(screen_dc)
    bitmap = _gdi32.CreateCompatibleBitmap(screen_dc, width, height)
    try:
        _gdi32.SelectObject(memory_dc, bitmap)
        if not _gdi32.BitBlt(
            memory_dc, 0, 0, width, height, screen_dc, left, top, SRCCOPY | CAPTUREBLT
        ):
            raise ScreenError("Die Bildschirmaufnahme hat nicht geklappt.")
        header = _BitmapInfoHeader()
        header.biSize = ctypes.sizeof(_BitmapInfoHeader)
        header.biWidth = width
        header.biHeight = -height  # negativ: Zeilen von oben nach unten
        header.biPlanes = 1
        header.biBitCount = 32
        header.biCompression = BI_RGB
        buffer = ctypes.create_string_buffer(width * height * 4)
        if not _gdi32.GetDIBits(
            memory_dc, bitmap, 0, height, buffer, ctypes.byref(header), DIB_RGB_COLORS
        ):
            raise ScreenError("Die Bildschirmaufnahme ließ sich nicht auslesen.")
        return Image(width, height, buffer.raw)
    finally:
        _gdi32.DeleteObject(bitmap)
        _gdi32.DeleteDC(memory_dc)
        _user32.ReleaseDC(None, screen_dc)


class WindowsScreen:
    def foreground_title(self) -> str:
        hwnd = _user32.GetForegroundWindow()
        return _title(hwnd) if hwnd else ""

    def window_titles(self) -> list[str]:
        titles: list[str] = []

        def collect(hwnd: int, _param: int) -> bool:
            if _user32.IsWindowVisible(hwnd) and not _user32.IsIconic(hwnd):
                title = _title(hwnd)
                if title:
                    titles.append(title)
            return True

        _user32.EnumWindows(_ENUM_PROC(collect), 0)  # Reihenfolge: vorderstes zuerst
        return titles

    def picture(self, area: Area) -> bytes:
        return png_bytes(self.capture(area))

    def capture(self, area: Area) -> Image:
        if area == "bildschirm":
            width = _user32.GetSystemMetrics(SM_CXSCREEN)
            height = _user32.GetSystemMetrics(SM_CYSCREEN)
            return _grab(0, 0, width, height)
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            raise ScreenError("Es ist kein Fenster im Vordergrund.")
        rect = wintypes.RECT()
        if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
            raise ScreenError("Die Größe des Fensters ließ sich nicht bestimmen.")
        return _grab(rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top)

    async def ocr(self, image: Image) -> str:
        try:
            from winrt.windows.globalization import Language
            from winrt.windows.graphics.imaging import (
                BitmapAlphaMode,
                BitmapPixelFormat,
                SoftwareBitmap,
            )
            from winrt.windows.media.ocr import OcrEngine
            from winrt.windows.storage.streams import DataWriter
        except ImportError:
            raise ScreenError(
                "Für das Lesen des Bildschirms fehlen die winrt-Pakete: im Ordner core `uv sync`."
            ) from None
        engine = None
        for tag in OCR_LANGUAGES:
            language = Language(tag)
            if OcrEngine.is_language_supported(language):
                engine = OcrEngine.try_create_from_language(language)
                if engine is not None:
                    break
        if engine is None:
            raise ScreenError(
                "Windows hat keine Texterkennung für Deutsch oder Englisch. Einstellungen > Zeit "
                "und Sprache > Sprache: bei Deutsch die optionale Funktion 'Optische "
                "Zeichenerkennung' installieren."
            )
        limit = int(OcrEngine.max_image_dimension)
        if image.width > limit or image.height > limit:
            raise ScreenError("Der Bildschirm ist zu groß für die Texterkennung.")
        writer = DataWriter()
        writer.write_bytes(image.bgra)
        bitmap = SoftwareBitmap.create_copy_from_buffer(
            writer.detach_buffer(), BitmapPixelFormat.BGRA8, image.width, image.height,
            BitmapAlphaMode.PREMULTIPLIED,
        )  # fmt: skip
        try:
            result = await engine.recognize_async(bitmap)
        except OSError:
            raise ScreenError("Die Texterkennung ist fehlgeschlagen.") from None
        return "\n".join(line.text for line in result.lines)

    def clipboard_text(self) -> str:
        for _ in range(10):  # eine andere App hält die Zwischenablage oft kurz offen
            if _user32.OpenClipboard(None):
                break
            time.sleep(0.05)
        else:
            raise ScreenError("Die Zwischenablage ist gerade belegt. Bitte gleich noch einmal.")
        try:
            handle = _user32.GetClipboardData(CF_UNICODETEXT)
            if not handle:
                return ""  # kein Text (Bild, Dateien) oder leer
            pointer = _kernel32.GlobalLock(handle)
            if not pointer:
                return ""
            try:
                return ctypes.wstring_at(pointer)
            finally:
                _kernel32.GlobalUnlock(handle)
        finally:
            _user32.CloseClipboard()
