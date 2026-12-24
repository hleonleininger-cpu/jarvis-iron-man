# pyright: basic, reportAttributeAccessIssue=false
"""Die Systemaufrufe für `mac.py`: reines ctypes auf Bedienungshilfen (AX), CoreGraphics und
CoreFoundation, plus psutil. Wird nur am Mac geladen; Tests nutzen eine Attrappe."""

import ctypes
from ctypes import c_bool, c_double, c_float, c_int, c_int32, c_int64, c_long, c_uint16, c_uint32
from ctypes import c_void_p as ref
from typing import Any

import psutil

_FRAMEWORKS = "/System/Library/Frameworks"
UTF8 = 0x08000100
NUMBER_LONG_LONG = 4
AX_POINT, AX_SIZE = 1, 2
ON_SCREEN, NO_DESKTOP = 1, 16  # CGWindowListOption
HID_TAP, HID_STATE = 0, 1
CLICK_STATE = 1  # CGEventField
LINE_UNIT = 1
MOUSE = {"move": (5, 0), "left_down": (1, 0), "left_up": (2, 0),
         "right_down": (3, 1), "right_up": (4, 1)}  # fmt: skip
MESSAGE_TIMEOUT = 2.0  # Sekunden: eine hängende App darf den Pilot nicht blockieren


class _Point(ctypes.Structure):
    _fields_ = [("x", c_double), ("y", c_double)]


def _load(name: str) -> ctypes.CDLL:
    return ctypes.CDLL(f"{_FRAMEWORKS}/{name}.framework/{name}")


_cf = _load("CoreFoundation")
_ax = _load("ApplicationServices")
_carbon = _load("Carbon")


def _declare(lib: ctypes.CDLL, name: str, result: Any, *args: Any) -> None:
    function = getattr(lib, name)
    function.restype = result
    function.argtypes = list(args)


_declare(_cf, "CFRelease", None, ref)
_declare(_cf, "CFRetain", ref, ref)
_declare(_cf, "CFEqual", c_bool, ref, ref)
_declare(_cf, "CFGetTypeID", c_long, ref)
for _type in ("CFString", "CFBoolean", "CFNumber", "CFArray"):
    _declare(_cf, f"{_type}GetTypeID", c_long)
_declare(_cf, "CFStringCreateWithCString", ref, ref, ctypes.c_char_p, c_uint32)
_declare(_cf, "CFStringGetLength", c_long, ref)
_declare(_cf, "CFStringGetCString", c_bool, ref, ctypes.c_char_p, c_long, c_uint32)
_declare(_cf, "CFBooleanGetValue", c_bool, ref)
_declare(_cf, "CFNumberGetValue", c_bool, ref, c_int, ref)
_declare(_cf, "CFArrayGetCount", c_long, ref)
_declare(_cf, "CFArrayGetValueAtIndex", ref, ref, c_long)
_declare(_cf, "CFDictionaryGetValue", ref, ref, ref)

_declare(_ax, "AXIsProcessTrusted", c_bool)
_declare(_ax, "AXUIElementGetTypeID", c_long)
_declare(_ax, "AXValueGetTypeID", c_long)
_declare(_ax, "AXValueGetType", c_uint32, ref)
_declare(_ax, "AXValueGetValue", c_bool, ref, c_uint32, ref)
_declare(_ax, "AXUIElementCreateSystemWide", ref)
_declare(_ax, "AXUIElementCreateApplication", ref, c_int32)
_declare(_ax, "AXUIElementCopyAttributeValue", c_int32, ref, ref, ctypes.POINTER(ref))
_declare(_ax, "AXUIElementSetAttributeValue", c_int32, ref, ref, ref)
_declare(_ax, "AXUIElementPerformAction", c_int32, ref, ref)
_declare(_ax, "AXUIElementCopyElementAtPosition", c_int32, ref, c_float, c_float,
         ctypes.POINTER(ref))  # fmt: skip
_declare(_ax, "AXUIElementGetPid", c_int32, ref, ctypes.POINTER(c_int32))
_declare(_ax, "AXUIElementSetMessagingTimeout", c_int32, ref, c_float)
_declare(_ax, "CGWindowListCopyWindowInfo", ref, c_uint32, c_uint32)
_declare(_ax, "CGSessionCopyCurrentDictionary", ref)
_declare(_ax, "CGEventCreate", ref, ref)
_declare(_ax, "CGEventGetLocation", _Point, ref)
_declare(_ax, "CGEventCreateMouseEvent", ref, ref, c_uint32, _Point, c_uint32)
_declare(_ax, "CGEventCreateScrollWheelEvent2", ref, ref, c_uint32, c_uint32, c_int32, c_int32,
         c_int32)  # fmt: skip
_declare(_ax, "CGEventCreateKeyboardEvent", ref, ref, c_uint16, c_bool)
_declare(_ax, "CGEventKeyboardSetUnicodeString", None, ref, c_long, ctypes.POINTER(c_uint16))
_declare(_ax, "CGEventKeyboardGetUnicodeString", None, ref, c_long, ctypes.POINTER(c_long),
         ctypes.POINTER(c_uint16))  # fmt: skip
_declare(_ax, "CGEventSetFlags", None, ref, ctypes.c_uint64)
_declare(_ax, "CGEventSetIntegerValueField", None, ref, c_uint32, c_int64)
_declare(_ax, "CGEventPost", None, c_uint32, ref)
_declare(_ax, "CGEventSourceKeyState", c_bool, c_int32, c_uint16)
_declare(_carbon, "IsSecureEventInputEnabled", c_bool)

_TRUE = ref.in_dll(_cf, "kCFBooleanTrue")
_FALSE = ref.in_dll(_cf, "kCFBooleanFalse")


class Ref:
    """Ein CoreFoundation-Objekt, das uns gehört; wird beim Aufräumen freigegeben. Immer das
    Objekt selbst an Systemaufrufe geben, nie `.value`: sonst ist es vor dem Aufruf schon frei."""

    def __init__(self, value: int) -> None:
        self.value = value
        self._as_parameter_ = value

    def __del__(self) -> None:
        _cf.CFRelease(self.value)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Ref) and bool(_cf.CFEqual(self.value, other.value))

    __hash__ = None  # type: ignore[assignment]


def _string(text: str) -> Ref:
    return Ref(_cf.CFStringCreateWithCString(None, text.encode(), UTF8))


def _value(value: int) -> Any:
    """Ein geliehenes CF-Objekt als Python-Wert (Elemente als Ref, sonst None)."""
    kind = _cf.CFGetTypeID(value)
    if kind == _cf.CFStringGetTypeID():
        size = _cf.CFStringGetLength(value) * 4 + 1
        buffer = ctypes.create_string_buffer(size)
        ok = _cf.CFStringGetCString(value, buffer, size, UTF8)
        return buffer.value.decode("utf-8", "replace") if ok else None
    if kind == _cf.CFBooleanGetTypeID():
        return bool(_cf.CFBooleanGetValue(value))
    if kind == _cf.CFNumberGetTypeID():
        number = c_int64()
        _cf.CFNumberGetValue(value, NUMBER_LONG_LONG, ctypes.byref(number))
        return number.value
    if kind == _cf.CFArrayGetTypeID():
        count = _cf.CFArrayGetCount(value)
        return [_value(_cf.CFArrayGetValueAtIndex(value, i)) for i in range(count)]
    if kind == _ax.AXValueGetTypeID():
        which = _ax.AXValueGetType(value)
        pair = _Point()  # Punkt und Größe sind beide zwei doubles
        if which in (AX_POINT, AX_SIZE) and _ax.AXValueGetValue(value, which, ctypes.byref(pair)):
            return (round(pair.x), round(pair.y))
        return None
    if kind == _ax.AXUIElementGetTypeID():
        return Ref(_cf.CFRetain(value))
    return None


def _post(event: int | None, flags: int | None = None) -> None:
    if not event:
        return
    if flags is not None:
        _ax.CGEventSetFlags(event, flags)
    _ax.CGEventPost(HID_TAP, event)
    _cf.CFRelease(event)


class MacApi:
    def __init__(self) -> None:
        self._system = Ref(_ax.AXUIElementCreateSystemWide())
        _ax.AXUIElementSetMessagingTimeout(self._system, MESSAGE_TIMEOUT)
        self._layout: dict[str, int] | None = None

    def trusted(self) -> bool:
        return bool(_ax.AXIsProcessTrusted())

    def locked(self) -> bool:
        """Steht der Sperrbildschirm davor? Der Eintrag fehlt, solange niemand gesperrt hat."""
        session = _ax.CGSessionCopyCurrentDictionary()
        if not session:
            return False
        owned = Ref(session)
        found = _cf.CFDictionaryGetValue(owned, _string("CGSSessionScreenIsLocked"))
        return bool(found and _value(found))

    def cg_windows(
        self, everywhere: bool = False
    ) -> list[tuple[int, int, tuple[int, int, int, int], str]]:
        """Sichtbare normale Fenster, vorderstes zuerst: Nummer, Prozess, Lage, Titel. Mit
        `everywhere` auch die auf anderen Schreibtischen und im Dock."""
        which = NO_DESKTOP if everywhere else ON_SCREEN | NO_DESKTOP
        array = _ax.CGWindowListCopyWindowInfo(which, 0)
        if not array:
            return []
        owned = Ref(array)

        def get(entry: int, key: str) -> Any:
            found = _cf.CFDictionaryGetValue(entry, _string(key))
            return _value(found) if found else None

        found: list[tuple[int, int, tuple[int, int, int, int], str]] = []
        for index in range(_cf.CFArrayGetCount(owned)):
            entry = _cf.CFArrayGetValueAtIndex(owned, index)
            if get(entry, "kCGWindowLayer") != 0:
                continue
            bounds = _cf.CFDictionaryGetValue(entry, _string("kCGWindowBounds"))
            x, y, width, height = (get(bounds, k) or 0 for k in ("X", "Y", "Width", "Height"))
            found.append(
                (
                    get(entry, "kCGWindowNumber"),
                    get(entry, "kCGWindowOwnerPID"),
                    (x, y, x + width, y + height),
                    get(entry, "kCGWindowName") or "",
                )
            )
        return found

    def app_path(self, pid: int) -> str:
        try:
            return psutil.Process(pid).exe()
        except psutil.Error:
            return ""

    def app(self, pid: int) -> Ref:
        element = Ref(_ax.AXUIElementCreateApplication(pid))
        _ax.AXUIElementSetMessagingTimeout(element, MESSAGE_TIMEOUT)
        return element

    def attr(self, element: Ref, name: str) -> Any:
        out = ref()
        error = _ax.AXUIElementCopyAttributeValue(element, _string(name), ctypes.byref(out))
        if error or not out.value:
            return None
        owned = Ref(out.value)
        return _value(owned.value)

    def set_attr(self, element: Ref, name: str, value: bool) -> None:
        flag = _TRUE if value else _FALSE
        _ax.AXUIElementSetAttributeValue(element, _string(name), flag)

    def perform(self, element: Ref, action: str) -> None:
        _ax.AXUIElementPerformAction(element, _string(action))

    def _pid(self, element: Ref) -> int | None:
        pid = c_int32()
        if _ax.AXUIElementGetPid(element, ctypes.byref(pid)):
            return None
        return pid.value

    def focused_app_pid(self) -> int | None:
        app = self.attr(self._system, "AXFocusedApplication")
        return None if app is None else self._pid(app)

    def window_pid_at(self, x: int, y: int) -> int | None:
        """Prozess des Fensters, das an dieser Stelle oben liegt. Webseiten laufen in eigenen
        Prozessen, deshalb zählt das Fenster des Elements, nicht das Element."""
        out = ref()
        error = _ax.AXUIElementCopyElementAtPosition(self._system, x, y, ctypes.byref(out))
        if error or not out.value:
            return None
        element = Ref(out.value)
        return self._pid(self.attr(element, "AXWindow") or element)

    def cursor(self) -> tuple[int, int]:
        event = Ref(_ax.CGEventCreate(None))
        point = _ax.CGEventGetLocation(event)
        return round(point.x), round(point.y)

    def post_mouse(self, kind: str, x: int, y: int, count: int = 1) -> None:
        event_type, button = MOUSE[kind]
        event = _ax.CGEventCreateMouseEvent(None, event_type, _Point(x, y), button)
        if event:
            _ax.CGEventSetIntegerValueField(event, CLICK_STATE, count)
        _post(event, 0)

    def post_scroll(self, notches: int) -> None:
        _post(_ax.CGEventCreateScrollWheelEvent2(None, LINE_UNIT, 1, notches * 3, 0, 0), 0)

    def post_key(self, code: int, down: bool, flags: int = 0) -> None:
        _post(_ax.CGEventCreateKeyboardEvent(None, code, down), flags)

    def post_char(self, char: str) -> None:
        data = char.encode("utf-16-le")
        units = [int.from_bytes(data[i : i + 2], "little") for i in range(0, len(data), 2)]
        buffer = (c_uint16 * len(units))(*units)
        for down in (True, False):
            event = _ax.CGEventCreateKeyboardEvent(None, 0, down)
            if event:
                _ax.CGEventKeyboardSetUnicodeString(event, len(units), buffer)
            _post(event, 0)  # ohne Zusatztasten: gehaltenes Cmd macht sonst Kürzel daraus

    def key_down(self, code: int) -> bool:
        return bool(_ax.CGEventSourceKeyState(HID_STATE, code))

    def layout(self) -> dict[str, int]:
        """Zeichen -> Tastencode im aktiven Tastaturlayout (nur gelesen, nichts gedrückt)."""
        if self._layout is None:
            self._layout = {}
            buffer = (c_uint16 * 4)()
            length = c_long()
            for code in range(51):
                event = _ax.CGEventCreateKeyboardEvent(None, code, True)
                if not event:
                    continue
                _ax.CGEventKeyboardGetUnicodeString(event, 4, ctypes.byref(length), buffer)
                _cf.CFRelease(event)
                if length.value == 1:
                    self._layout.setdefault(chr(buffer[0]).lower(), code)
        return self._layout

    def secure_input(self) -> bool:
        return bool(_carbon.IsSecureEventInputEnabled())
