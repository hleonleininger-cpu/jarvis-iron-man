# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Windows-Umsetzung für den Bildschirm (M4.5, M4.6): Aufnahme über ctypes (GDI, BitBlt), Text
über die in Windows eingebaute Texterkennung (Windows.Media.Ocr über die winrt-Pakete, von Master
am 30.11. freigegeben). Wird nur unter Windows geladen; Linux-Tests nutzen eine Attrappe.
"""

import contextlib
import ctypes
import time
from collections.abc import Callable
from ctypes import wintypes

from mcp_servers.screen.adapter import Area, Image, ScreenError, png_bytes

_user32 = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)  # type: ignore[attr-defined]
_dwmapi = ctypes.WinDLL("dwmapi")  # type: ignore[attr-defined]

SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
DIB_RGB_COLORS = 0
BI_RGB = 0
SM_CXSCREEN, SM_CYSCREEN = 0, 1
DPI_AWARE_PER_MONITOR_V2 = -4
MAX_TITLE = 256
HUD, DESKTOP = "JARVIS HUD", "Program Manager"
MIN_BEHIND = 200  # Pixel je Kante: kleiner sind nur Leisten und Hilfsfenster
PW_RENDERFULLCONTENT = 2
DWMWA_CLOAKED = 14
# Die erste Aufnahme eines verdeckten Fensters ist oft leer, die nächste nach rund 45 ms vollständig
# (am 24.12. mit eigenen Fenstern gemessen).
PHOTO_TRIES, PHOTO_PAUSE = 10, 0.05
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
    _user32.IsHungAppWindow.argtypes = [wintypes.HWND]
    _user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    _dwmapi.DwmGetWindowAttribute.argtypes = [
        wintypes.HWND, wintypes.DWORD, ctypes.c_void_p, wintypes.DWORD,
    ]  # fmt: skip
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


def _rect(hwnd: int) -> tuple[int, int, int, int]:
    rect = wintypes.RECT()
    if not _user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        raise ScreenError("Die Größe des Fensters ließ sich nicht bestimmen.")
    return rect.left, rect.top, rect.right - rect.left, rect.bottom - rect.top


def _is_app(hwnd: int) -> bool:
    """Kann dieses Fenster gemeint sein? Ohne Titel nicht: Die Sperrliste griffe nicht."""
    cloaked = wintypes.DWORD()  # schlafende Apps gelten Windows als sichtbar
    _dwmapi.DwmGetWindowAttribute(
        hwnd, DWMWA_CLOAKED, ctypes.byref(cloaked), ctypes.sizeof(cloaked)
    )
    return bool(
        _user32.IsWindowVisible(hwnd)
        and not _user32.IsIconic(hwnd)
        and not cloaked.value
        and not _user32.IsHungAppWindow(hwnd)  # hinge sonst mit
        and _title(hwnd) not in ("", HUD, DESKTOP)
        and min(_rect(hwnd)[2:]) >= MIN_BEHIND
    )


def _behind_hud() -> int:
    """ "Hey Jarvis" holt das HUD als Vollbild nach vorn. Gemeint ist das Fenster davor: das
    vorderste dahinter. 0, wenn vorne etwas anderes liegt oder dahinter nichts ist."""
    if _title(_user32.GetForegroundWindow() or 0) != HUD:
        return 0
    found: list[int] = []

    def collect(hwnd: int, _param: int) -> bool:
        if not found and _is_app(hwnd):
            found.append(hwnd)
        return True

    _user32.EnumWindows(_ENUM_PROC(collect), 0)  # Reihenfolge: vorderstes zuerst
    return found[0] if found else 0


def _grab(left: int, top: int, width: int, height: int) -> Image:
    return _image(
        width,
        height,
        lambda screen, memory: _gdi32.BitBlt(
            memory, 0, 0, width, height, screen, left, top, SRCCOPY | CAPTUREBLT
        ),
    )


def _photograph(hwnd: int) -> Image:
    """Ein verdecktes Fenster: Windows lässt es sich selbst ins Bild malen."""
    _, _, width, height = _rect(hwnd)
    for _ in range(PHOTO_TRIES):
        image = _image(
            width, height, lambda _, memory: _user32.PrintWindow(hwnd, memory, PW_RENDERFULLCONTENT)
        )
        if image.bgra != image.bgra[:4] * (width * height):  # nicht nur eine Farbe
            return image
        time.sleep(PHOTO_PAUSE)
    raise ScreenError(
        "Vorne ist gerade nur mein eigenes Fenster. Sag zum Beispiel: Öffne den Editor. Dann mache "
        "ich Platz."
    )


def _image(width: int, height: int, draw: Callable[[int, int], int]) -> Image:
    if width <= 0 or height <= 0:
        raise ScreenError("Das Fenster hat keine sichtbare Fläche.")
    screen_dc = _user32.GetDC(None)
    memory_dc = _gdi32.CreateCompatibleDC(screen_dc)
    bitmap = _gdi32.CreateCompatibleBitmap(screen_dc, width, height)
    try:
        _gdi32.SelectObject(memory_dc, bitmap)
        if not draw(screen_dc, memory_dc):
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
        hwnd = _behind_hud() or _user32.GetForegroundWindow()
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
        if behind := _behind_hud():
            return _photograph(behind)
        if area == "bildschirm":
            width = _user32.GetSystemMetrics(SM_CXSCREEN)
            height = _user32.GetSystemMetrics(SM_CYSCREEN)
            return _grab(0, 0, width, height)
        hwnd = _user32.GetForegroundWindow()
        if not hwnd:
            raise ScreenError("Es ist kein Fenster im Vordergrund.")
        return _grab(*_rect(hwnd))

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
