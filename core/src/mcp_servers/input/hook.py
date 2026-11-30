# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Windows-Hooks für die Aufnahme (M4.14): WH_MOUSE_LL und WH_KEYBOARD_LL über ctypes.

Die Hooks laufen nur, solange `record_until_done` läuft (höchstens 2 Minuten). Jede Eingabe geht
sofort an `FlowRecorder`, der Buchstaben verwirft; hier wird nichts gespeichert oder geloggt.
Eingaben, die Programme selbst erzeugen (z. B. JARVIS bei der Wiedergabe), zählen nicht.
Wird nur unter Windows geladen.
"""

import contextlib
import ctypes
import sys
import threading
import time
from ctypes import wintypes

import psutil

from mcp_servers.input.adapter import Window
from mcp_servers.input.record import FlowRecorder

_user32 = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]

WH_KEYBOARD_LL, WH_MOUSE_LL = 13, 14
WM_KEYDOWN, WM_SYSKEYDOWN = 0x0100, 0x0104
WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MOUSEWHEEL = 0x0201, 0x0204, 0x020A
WM_QUIT = 0x0012
LLKHF_INJECTED, LLKHF_ALTDOWN = 0x10, 0x20
LLMHF_INJECTED = 0x01
GA_ROOT = 2
VK_SHIFT, VK_CONTROL, VK_LWIN, VK_RWIN = 0x10, 0x11, 0x5B, 0x5C
DPI_AWARE_PER_MONITOR_V2 = -4
MAX_TITLE = 256

_HOOK_PROC = ctypes.WINFUNCTYPE(wintypes.LPARAM, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]


class _KbdHook(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


class _MouseHook(ctypes.Structure):
    _fields_ = [
        ("pt", wintypes.POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


def _setup() -> None:
    _user32.SetWindowsHookExW.argtypes = [
        ctypes.c_int, _HOOK_PROC, wintypes.HINSTANCE, wintypes.DWORD,
    ]  # fmt: skip
    _user32.SetWindowsHookExW.restype = wintypes.HHOOK
    _user32.CallNextHookEx.argtypes = [
        wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM,
    ]  # fmt: skip
    _user32.CallNextHookEx.restype = wintypes.LPARAM
    _user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    _user32.GetMessageW.argtypes = [
        ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT,
    ]  # fmt: skip
    _user32.PostThreadMessageW.argtypes = [
        wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM,
    ]  # fmt: skip
    _user32.WindowFromPoint.argtypes = [wintypes.POINT]
    _user32.WindowFromPoint.restype = wintypes.HWND
    _user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    _user32.GetAncestor.restype = wintypes.HWND
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
    _user32.GetAsyncKeyState.restype = ctypes.c_short
    _kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    _kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    with contextlib.suppress(AttributeError):  # älteres Windows: dann eben skaliert
        _user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(DPI_AWARE_PER_MONITOR_V2))


_setup()


def _window(hwnd: int) -> tuple[Window, tuple[int, int, int, int]]:
    buffer = ctypes.create_unicode_buffer(MAX_TITLE)
    _user32.GetWindowTextW(hwnd, buffer, MAX_TITLE)
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        exe = psutil.Process(pid.value).name()
    except psutil.Error:
        exe = ""
    rect = wintypes.RECT()
    _user32.GetWindowRect(hwnd, ctypes.byref(rect))
    return Window(int(hwnd or 0), buffer.value, exe), (rect.left, rect.top, rect.right, rect.bottom)


def _down(vk: int) -> bool:
    return bool(_user32.GetAsyncKeyState(vk) & 0x8000)


def record_until_done(recorder: FlowRecorder, seconds: int) -> None:
    """Hooks an, Nachrichtenschleife bis Zeitende, voller Ablauf oder geschlossenes stdin."""
    thread_id = _kernel32.GetCurrentThreadId()

    def quit_loop() -> None:
        _user32.PostThreadMessageW(thread_id, WM_QUIT, 0, 0)

    def on_mouse(code: int, wparam: int, lparam: int) -> int:
        if code >= 0 and wparam in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MOUSEWHEEL):
            info = ctypes.cast(lparam, ctypes.POINTER(_MouseHook)).contents
            if not info.flags & LLMHF_INJECTED:
                root = _user32.GetAncestor(_user32.WindowFromPoint(info.pt), GA_ROOT)
                window, rect = _window(root)
                if wparam == WM_MOUSEWHEEL:
                    delta = ctypes.c_short(info.mouseData >> 16).value
                    recorder.wheel(window, round(delta / 120))
                else:
                    right = wparam == WM_RBUTTONDOWN
                    recorder.click(window, rect, info.pt.x, info.pt.y, right, time.monotonic())
                if recorder.full:
                    quit_loop()
        return _user32.CallNextHookEx(None, code, wparam, lparam)

    def on_key(code: int, wparam: int, lparam: int) -> int:
        if code >= 0 and wparam in (WM_KEYDOWN, WM_SYSKEYDOWN):
            info = ctypes.cast(lparam, ctypes.POINTER(_KbdHook)).contents
            if not info.flags & LLKHF_INJECTED:
                window, _rect = _window(_user32.GetForegroundWindow())
                recorder.key(
                    window,
                    int(info.vkCode),
                    ctrl=_down(VK_CONTROL),
                    alt=bool(info.flags & LLKHF_ALTDOWN),
                    shift=_down(VK_SHIFT),
                    win=_down(VK_LWIN) or _down(VK_RWIN),
                )
                if recorder.full:
                    quit_loop()
        return _user32.CallNextHookEx(None, code, wparam, lparam)

    mouse_proc, key_proc = _HOOK_PROC(on_mouse), _HOOK_PROC(on_key)  # Verweise halten
    module = _kernel32.GetModuleHandleW(None)
    hooks = [
        _user32.SetWindowsHookExW(WH_MOUSE_LL, mouse_proc, module, 0),
        _user32.SetWindowsHookExW(WH_KEYBOARD_LL, key_proc, module, 0),
    ]
    timer = threading.Timer(seconds, quit_loop)

    def watch_stdin() -> None:
        sys.stdin.read()  # der Core schließt stdin: Aufnahme beenden
        quit_loop()

    try:
        if not all(hooks):
            return
        timer.start()
        threading.Thread(target=watch_stdin, daemon=True).start()
        message = wintypes.MSG()
        while _user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            pass
    finally:
        timer.cancel()
        for hook in hooks:
            if hook:
                _user32.UnhookWindowsHookEx(hook)
