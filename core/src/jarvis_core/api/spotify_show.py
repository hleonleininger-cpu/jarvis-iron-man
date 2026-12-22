# pyright: basic, reportMissingImports=false, reportAttributeAccessIssue=false
"""Spotify an diesem PC öffnen und groß zeigen (Master 22.12.: "Spiele ..." am Mac).

Keine Parameter: von außen lässt sich nichts anderes starten. Die Vollbild-Taste (F11) geht nur
raus, wenn wirklich Spotify vorne ist, und nur, wenn es noch nicht im Vollbild läuft.
"""

import sys
import time

WAIT_SECONDS = 0.5
ATTEMPTS = 16
VK_MENU, VK_F11, KEY_UP = 0x12, 0x7A, 0x0002
SW_MAXIMIZE = 3
MONITOR_NEAREST = 2
PROCESS_QUERY_LIMITED = 0x1000


def show() -> str:
    """ "gross" (Vollbild), "offen" (läuft, aber nicht vorne) oder "fehlt"."""
    if sys.platform != "win32":
        return "fehlt"
    hwnd = _window()
    if not hwnd:
        import os

        try:
            os.startfile("spotify:")  # das registrierte Protokoll der Spotify-App
        except OSError:
            return "fehlt"
        for _ in range(ATTEMPTS):
            time.sleep(WAIT_SECONDS)
            hwnd = _window()
            if hwnd:
                break
    if not hwnd:
        return "fehlt"
    return "gross" if _fullscreen(hwnd) else "offen"


def _window() -> int:
    """Das sichtbare Hauptfenster von Spotify.exe."""
    import ctypes
    from ctypes import wintypes

    user32, kernel32 = ctypes.windll.user32, ctypes.windll.kernel32
    kernel32.OpenProcess.restype = wintypes.HANDLE
    found: list[int] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or not user32.GetWindowTextLengthW(hwnd):
            return True
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        process = kernel32.OpenProcess(PROCESS_QUERY_LIMITED, False, pid.value)
        if not process:
            return True
        path = ctypes.create_unicode_buffer(520)
        size = wintypes.DWORD(len(path))
        ok = kernel32.QueryFullProcessImageNameW(process, 0, path, ctypes.byref(size))
        kernel32.CloseHandle(process)
        if ok and path.value.lower().endswith("\\spotify.exe"):
            found.append(hwnd)
            return False
        return True

    user32.EnumWindows(visit, 0)
    return found[0] if found else 0


def _fullscreen(hwnd: int) -> bool:
    import ctypes
    from ctypes import wintypes

    class MonitorInfo(ctypes.Structure):
        _fields_ = [
            ("size", wintypes.DWORD),
            ("monitor", wintypes.RECT),
            ("work", wintypes.RECT),
            ("flags", wintypes.DWORD),
        ]

    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.MonitorFromWindow.restype = wintypes.HANDLE

    def covers_monitor() -> bool:
        rect, info = wintypes.RECT(), MonitorInfo()
        info.size = ctypes.sizeof(info)
        user32.GetWindowRect(hwnd, ctypes.byref(rect))
        user32.GetMonitorInfoW(user32.MonitorFromWindow(hwnd, MONITOR_NEAREST), ctypes.byref(info))
        m = info.monitor
        return (rect.left, rect.top, rect.right, rect.bottom) == (m.left, m.top, m.right, m.bottom)

    # Ein kurzer Alt-Druck erlaubt einem Hintergrundprozess, das Fenster nach vorn zu holen.
    user32.keybd_event(VK_MENU, 0, 0, 0)
    user32.keybd_event(VK_MENU, 0, KEY_UP, 0)
    if not covers_monitor():
        user32.ShowWindow(hwnd, SW_MAXIMIZE)
    user32.SetForegroundWindow(hwnd)
    time.sleep(WAIT_SECONDS)
    if user32.GetForegroundWindow() != hwnd:
        return False  # keine Taste in ein fremdes Fenster
    if not covers_monitor():
        user32.keybd_event(VK_F11, 0, 0, 0)
        user32.keybd_event(VK_F11, 0, KEY_UP, 0)
        time.sleep(WAIT_SECONDS)
    return covers_monitor()
