# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Windows-Umsetzung für Maus und Tastatur (M4.7): reines ctypes (SendInput) und psutil.

Die Mauskoordinaten sind echte Pixel (der Prozess meldet sich als DPI-bewusst) und werden für
SendInput auf den virtuellen Bildschirm (0..65535) umgerechnet. Eingaben in Fenster mit
Adminrechten blockiert Windows (UIPI); JARVIS läuft nie als Admin. Wird nur unter Windows
geladen; Linux-Tests nutzen eine Attrappe, die echte Wirkung prüft Master am PC.
"""

import contextlib
import ctypes
import importlib
import time
from ctypes import wintypes
from typing import Any

import psutil

from mcp_servers.input.adapter import Button, Control, InputError, Window

_user32 = ctypes.WinDLL("user32", use_last_error=True)  # type: ignore[attr-defined]

INPUT_MOUSE, INPUT_KEYBOARD = 0, 1
MOUSEEVENTF_MOVE, MOUSEEVENTF_ABSOLUTE, MOUSEEVENTF_VIRTUALDESK = 0x0001, 0x8000, 0x4000
MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP = 0x0002, 0x0004
MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP = 0x0008, 0x0010
MOUSEEVENTF_WHEEL = 0x0800
WHEEL_DELTA = 120
KEYEVENTF_EXTENDEDKEY, KEYEVENTF_KEYUP, KEYEVENTF_UNICODE = 0x0001, 0x0002, 0x0004
VK_MENU = 0x12
EXTENDED = frozenset({0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E, 0xA5})
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
SW_RESTORE = 9
GWL_STYLE = -16
ES_PASSWORD = 0x0020
DPI_AWARE_PER_MONITOR_V2 = -4
MAX_TITLE = 256
VK_ESCAPE = 0x1B
MAX_NODES = 1500  # so viele Knoten eines Fensters werden höchstens angesehen
MAX_CONTROLS = 120
READ_SECONDS = 8.0
WEB_CLASS = "Chrome_RenderWidgetHostHWND"
WEB_WAKE_SECONDS = 0.6
# UI-Automation-Typ -> Wort fürs Modell. Alles andere ist kein Ziel.
KINDS = {
    "ButtonControl": "Schaltfläche", "SplitButtonControl": "Schaltfläche",
    "EditControl": "Feld", "ComboBoxControl": "Feld", "DocumentControl": "Feld",
    "HyperlinkControl": "Link", "MenuItemControl": "Menü", "TabItemControl": "Reiter",
    "ListItemControl": "Eintrag", "TreeItemControl": "Eintrag", "DataItemControl": "Eintrag",
    "CheckBoxControl": "Kästchen", "RadioButtonControl": "Kästchen", "TextControl": "Text",
}  # fmt: skip


def _control(node: Any) -> Control | None:
    kind = KINDS.get(node.ControlTypeName)
    name = " ".join((node.Name or "").split())[:80]
    if kind == "Feld":
        name = name or "Eingabefeld"  # auch ohne Beschriftung: es könnte ein Passwortfeld sein
    if kind is None or not name or node.IsOffscreen:
        return None
    box = node.BoundingRectangle
    if box.right <= box.left or box.bottom <= box.top:
        return None
    password = kind == "Feld" and bool(getattr(node, "IsPassword", False))
    return Control(name, kind, (box.left + box.right) // 2, (box.top + box.bottom) // 2, password)


_ENUM_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
ULONG_PTR = ctypes.c_size_t


class _MouseInput(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _KeybdInput(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _HardwareInput(ctypes.Structure):
    _fields_ = [("uMsg", wintypes.DWORD), ("wParamL", wintypes.WORD), ("wParamH", wintypes.WORD)]


class _InputUnion(ctypes.Union):
    _fields_ = [("mi", _MouseInput), ("ki", _KeybdInput), ("hi", _HardwareInput)]


class _Input(ctypes.Structure):
    _fields_ = [("type", wintypes.DWORD), ("u", _InputUnion)]


class _GuiThreadInfo(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", wintypes.HWND),
        ("hwndFocus", wintypes.HWND),
        ("hwndCapture", wintypes.HWND),
        ("hwndMenuOwner", wintypes.HWND),
        ("hwndMoveSize", wintypes.HWND),
        ("hwndCaret", wintypes.HWND),
        ("rcCaret", wintypes.RECT),
    ]


def _setup() -> None:
    """Typen festlegen (64-Bit-Zeiger) und echte Pixel statt skalierter (DPI) verlangen."""
    _user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(_Input), ctypes.c_int]
    _user32.SendInput.restype = wintypes.UINT
    _user32.EnumWindows.argtypes = [_ENUM_PROC, wintypes.LPARAM]
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsIconic.argtypes = [wintypes.HWND]
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.GetForegroundWindow.restype = wintypes.HWND
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
    _user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(_GuiThreadInfo)]
    _user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowLongW.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.GetWindowLongW.restype = wintypes.LONG
    with contextlib.suppress(AttributeError):  # älteres Windows: dann eben skaliert
        _user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(DPI_AWARE_PER_MONITOR_V2))


_setup()


def _title(hwnd: int) -> str:
    buffer = ctypes.create_unicode_buffer(MAX_TITLE)
    _user32.GetWindowTextW(hwnd, buffer, MAX_TITLE)
    return buffer.value


def _exe(hwnd: int) -> str:
    pid = wintypes.DWORD()
    _user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    try:
        return psutil.Process(pid.value).name()
    except psutil.Error:
        return ""


def _send(*inputs: _Input) -> None:
    array = (_Input * len(inputs))(*inputs)
    if _user32.SendInput(len(inputs), array, ctypes.sizeof(_Input)) != len(inputs):
        raise InputError(
            "Windows hat die Eingabe blockiert (zum Beispiel ein Fenster mit Adminrechten)."
        )


def _mouse(flags: int, dx: int = 0, dy: int = 0, data: int = 0) -> _Input:
    item = _Input(type=INPUT_MOUSE)
    item.u.mi = _MouseInput(dx, dy, ctypes.c_ulong(data).value, flags, 0, 0)
    return item


def _key(vk: int, up: bool = False, char: int = 0) -> _Input:
    item = _Input(type=INPUT_KEYBOARD)
    if char:
        flags = KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if up else 0)
        item.u.ki = _KeybdInput(0, char, flags, 0, 0)
    else:
        flags = (KEYEVENTF_KEYUP if up else 0) | (KEYEVENTF_EXTENDEDKEY if vk in EXTENDED else 0)
        item.u.ki = _KeybdInput(vk, 0, flags, 0, 0)
    return item


def _move(x: int, y: int) -> _Input:
    """Absolute Position auf dem virtuellen Bildschirm (alle Monitore)."""
    left = _user32.GetSystemMetrics(SM_XVIRTUALSCREEN)
    top = _user32.GetSystemMetrics(SM_YVIRTUALSCREEN)
    width = max(_user32.GetSystemMetrics(SM_CXVIRTUALSCREEN) - 1, 1)
    height = max(_user32.GetSystemMetrics(SM_CYVIRTUALSCREEN) - 1, 1)
    dx = round((x - left) * 65535 / width)
    dy = round((y - top) * 65535 / height)
    flags = MOUSEEVENTF_MOVE | MOUSEEVENTF_ABSOLUTE | MOUSEEVENTF_VIRTUALDESK
    return _mouse(flags, dx, dy)


def _web_views(window: int) -> list[int]:
    """Die Fenster im Fenster, in denen Chromium (Edge, Chrome, WebView2) seine Seite zeichnet."""
    found: list[int] = []

    def collect(hwnd: int, _param: int) -> bool:
        name = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(hwnd, name, 64)
        if name.value == WEB_CLASS and _user32.IsWindowVisible(hwnd):
            found.append(int(hwnd))
        return True

    _user32.EnumChildWindows(window, _ENUM_PROC(collect), 0)
    return found[:3]


def _walk(auto: Any, windows: list[int]) -> list[Control]:
    """Die benannten Elemente, Seiten zuerst (dort steht, was Master meint)."""
    found: list[Control] = []
    seen: set[tuple[str, int, int]] = set()
    deadline = time.monotonic() + READ_SECONDS
    nodes = 0
    for hwnd in [*windows[1:], windows[0]]:
        try:
            root = auto.ControlFromHandle(hwnd)
            for node, _depth in auto.WalkControl(root, maxDepth=30):
                nodes += 1
                if nodes > MAX_NODES or len(found) >= MAX_CONTROLS or time.monotonic() > deadline:
                    return found
                control = _control(node)
                if control is None or (control.name, control.x, control.y) in seen:
                    continue
                seen.add((control.name, control.x, control.y))
                found.append(control)
        except Exception:  # teilweise gelesen ist besser als nichts
            continue
    return found


class WindowsInput:
    def windows(self) -> list[Window]:
        found: list[Window] = []

        def collect(hwnd: int, _param: int) -> bool:
            if _user32.IsWindowVisible(hwnd):
                title = _title(hwnd)
                if title:
                    found.append(Window(int(hwnd), title, _exe(hwnd)))
            return True

        _user32.EnumWindows(_ENUM_PROC(collect), 0)  # Reihenfolge: vorderstes zuerst
        return found

    def foreground(self) -> int:
        return int(_user32.GetForegroundWindow() or 0)

    def activate(self, window: int) -> None:
        if _user32.IsIconic(window):
            _user32.ShowWindow(window, SW_RESTORE)
        # Windows lässt Prozesse im Hintergrund kein Fenster nach vorne holen; ein kurzer
        # Alt-Druck gilt als Eingabe und hebt die Sperre auf (übliches Verfahren).
        _send(_key(VK_MENU), _key(VK_MENU, up=True))
        _user32.SetForegroundWindow(window)

    def rect(self, window: int) -> tuple[int, int, int, int]:
        rect = wintypes.RECT()
        if not _user32.GetWindowRect(window, ctypes.byref(rect)):
            raise InputError("Die Größe des Fensters ließ sich nicht bestimmen.")
        return rect.left, rect.top, rect.right, rect.bottom

    def cursor(self) -> tuple[int, int]:
        point = wintypes.POINT()
        if not _user32.GetCursorPos(ctypes.byref(point)):
            raise InputError("Die Mausposition ließ sich nicht lesen.")
        return point.x, point.y

    def click(self, x: int, y: int, button: Button, double: bool) -> None:
        down, up = (
            (MOUSEEVENTF_LEFTDOWN, MOUSEEVENTF_LEFTUP)
            if button == "links"
            else (MOUSEEVENTF_RIGHTDOWN, MOUSEEVENTF_RIGHTUP)
        )
        _send(_move(x, y))
        for _ in range(2 if double else 1):
            _send(_mouse(down), _mouse(up))
            time.sleep(0.05)

    def scroll(self, x: int, y: int, notches: int) -> None:
        _send(_move(x, y))
        _send(_mouse(MOUSEEVENTF_WHEEL, data=notches * WHEEL_DELTA))

    def type_text(self, text: str) -> None:
        for char in text.replace("\r\n", "\n"):
            if char == "\n":
                _send(_key(0x0D), _key(0x0D, up=True))
                continue
            data = char.encode("utf-16-le")
            units = [int.from_bytes(data[i : i + 2], "little") for i in range(0, len(data), 2)]
            _send(*[_key(0, char=u) for u in units], *[_key(0, up=True, char=u) for u in units])

    def press(self, keys: list[int]) -> None:
        _send(*[_key(vk) for vk in keys], *[_key(vk, up=True) for vk in reversed(keys)])

    def controls(self, window: int) -> list[Control]:
        auto: Any = importlib.import_module("uiautomation")
        try:
            with auto.UIAutomationInitializerInThread():
                web = _web_views(window)
                found = _walk(auto, [window, *web])
                if web and len(found) <= len(web):
                    # Chromium baut seinen Baum erst auf, wenn jemand danach fragt.
                    time.sleep(WEB_WAKE_SECONDS)
                    found = _walk(auto, [window, *web])
        except Exception as exc:  # ein Fenster, das sich gerade schließt, wirft COM-Fehler
            raise InputError("Die Elemente des Fensters ließen sich nicht lesen.") from exc
        return found

    def focused(self) -> Control | None:
        auto: Any = importlib.import_module("uiautomation")
        try:
            with auto.UIAutomationInitializerInThread():
                node = auto.GetFocusedControl()
                return _control(node) if node is not None else None
        except Exception:
            return None

    def escape_down(self) -> bool:
        return bool(_user32.GetAsyncKeyState(VK_ESCAPE) & 0x8001)

    def password_focused(self) -> bool:
        info = _GuiThreadInfo()
        info.cbSize = ctypes.sizeof(_GuiThreadInfo)
        if not _user32.GetGUIThreadInfo(0, ctypes.byref(info)) or not info.hwndFocus:
            return False
        name = ctypes.create_unicode_buffer(64)
        _user32.GetClassNameW(info.hwndFocus, name, 64)
        if "edit" not in name.value.casefold():
            return False
        return bool(_user32.GetWindowLongW(info.hwndFocus, GWL_STYLE) & ES_PASSWORD)
