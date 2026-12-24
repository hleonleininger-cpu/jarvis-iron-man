"""Mac-Umsetzung für Maus, Tastatur und Knopfnamen (M17.7) über die Bedienungshilfen.

Ohne die Freigabe "Bedienungshilfen" passiert nichts. Koordinaten sind Bildschirmpunkte ab links
oben (so melden es Bedienungshilfen und CGEvent). Feldinhalte werden nie gelesen: Name eines
Feldes ist seine Beschriftung. Die Systemaufrufe stehen in `macapi.py`; Tests nutzen eine Attrappe.
"""

import time
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import Any

from mcp_servers.input.adapter import Button, Control, InputError, Window
from mcp_servers.input.mac_pointer import PointerWindow
from mcp_servers.input.pointer import Pointer

MIN_HIDDEN = 150  # Punkte: kleinere unsichtbare Fenster sind Hilfsfenster der Apps
PERMISSION = (
    "Dafür braucht JARVIS die Freigabe „Bedienungshilfen“ (Systemeinstellungen → Datenschutz & "
    "Sicherheit → Bedienungshilfen) für das Terminal, aus dem JARVIS läuft."
)
MOVED_AWAY = "Eine andere App kam nach vorne: Der Text ist vielleicht nicht ganz angekommen."
CMD = 0x100  # eigener Code für die Befehlstaste (Windows hat keine; server.py kennt ihn nur am Mac)
MAX_NODES = 1500
MAX_CONTROLS = 120
MAX_DEPTH = 30
READ_SECONDS = 8.0
WAKE_SECONDS = 0.6
FEW_CONTROLS = 4  # weniger: die App baut ihren Baum vielleicht erst auf
# Rolle -> Wort fürs Modell. Alles andere ist kein Ziel.
KINDS = {
    "AXButton": "Schaltfläche", "AXMenuButton": "Schaltfläche", "AXPopUpButton": "Schaltfläche",
    "AXTextField": "Feld", "AXTextArea": "Feld", "AXComboBox": "Feld",
    "AXLink": "Link", "AXMenuItem": "Menü", "AXRow": "Eintrag", "AXCell": "Eintrag",
    "AXCheckBox": "Kästchen", "AXRadioButton": "Kästchen", "AXStaticText": "Text",
}  # fmt: skip
# Windows-Tastencodes (so liefert sie server.py) -> Mac-Tastencodes; Buchstaben kommen aus dem
# aktiven Tastaturlayout (auf Deutsch liegt Z anders als auf US).
MAC_KEYS = {
    CMD: 55, 0x10: 56, 0x12: 58, 0x11: 59, 0xA5: 61,
    0x0D: 36, 0x09: 48, 0x1B: 53, 0x20: 49, 0x08: 51, 0x2E: 117, 0x2D: 114,
    0x24: 115, 0x23: 119, 0x21: 116, 0x22: 121, 0x25: 123, 0x27: 124, 0x28: 125, 0x26: 126,
    **dict(zip(range(0x70, 0x7C), (122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111),
               strict=True)),
    **dict(zip(range(0x30, 0x3A), (29, 18, 19, 20, 21, 23, 22, 26, 28, 25), strict=True)),
}  # fmt: skip
MODIFIER_FLAGS = {55: 0x100000, 56: 0x20000, 58: 0x80000, 59: 0x40000, 61: 0x80000}
ESC = 53


def app_name(path: str) -> str:
    """Name der äußersten .app im Pfad (in jeder Systemsprache gleich), sonst der Dateiname."""
    parts = PurePosixPath(path).parts
    bundle = next((part for part in parts if part.endswith(".app")), None)
    return bundle.removesuffix(".app") if bundle else (parts[-1] if parts else "")


def window_title(app: str, title: str) -> str:
    """Mac-Fenster heißen oft nur wie das Dokument: die App gehört dazu."""
    if not title:
        return app
    return title if app.casefold() in title.casefold() else f"{title} – {app}"


def mac_key(code: int, layout: dict[str, int]) -> int:
    letter = ord("A") <= code <= ord("Z")
    found = layout.get(chr(code).lower()) if letter else MAC_KEYS.get(code)
    if found is None:
        raise InputError("Diese Taste gibt es auf dieser Tastatur nicht.")
    return found


def _words(value: Any) -> str:
    return " ".join(value.split())[:80] if isinstance(value, str) else ""


def control_from(
    role: str,
    frame: tuple[int, int, int, int],
    subrole: str = "",
    title: str = "",
    description: str = "",
    value: str = "",
    placeholder: str = "",
    area: tuple[int, int, int, int] | None = None,
) -> Control | None:
    """Ein Element (frame: x, y, Breite, Höhe) als Ziel, oder None. area: links, oben, rechts,
    unten des Fensters."""
    kind = KINDS.get(role)
    x, y, width, height = frame
    if kind is None or width <= 0 or height <= 0:
        return None
    middle = (x + width // 2, y + height // 2)
    if area is not None:
        left, top, right, bottom = area
        if not (left <= middle[0] < right and top <= middle[1] < bottom):
            return None
    name = _words(title) or _words(description) or _words(placeholder)
    if role == "AXStaticText":
        name = name or _words(value)
    if subrole == "AXSearchField":  # pilot.py erkennt Suchfelder am Namen
        name = f"{name} (Suche)" if name else "Suchfeld"
    elif kind == "Feld":
        name = name or "Eingabefeld"
    if not name:
        return None
    return Control(name, kind, *middle, password=subrole == "AXSecureTextField")


class MacInput:
    mac = True

    def __init__(self, api: Any = None) -> None:
        if api is None:
            from mcp_servers.input.macapi import MacApi

            api = MacApi()
        self._api = api
        self._windows: dict[int, tuple[int, Any, tuple[int, int, int, int]]] = {}
        self._target: int | None = None  # Prozess des zuletzt nach vorne geholten Fensters
        self.pointer = Pointer(PointerWindow, self.cursor)

    def _check(self) -> None:
        if not self._api.trusted():
            raise InputError(PERMISSION)
        if self._api.locked():
            raise InputError("Der Bildschirm ist gesperrt.")

    def _frame(self, element: Any) -> tuple[int, int, int, int]:
        position = self._api.attr(element, "AXPosition") or (0, 0)
        size = self._api.attr(element, "AXSize") or (0, 0)
        return int(position[0]), int(position[1]), int(size[0]), int(size[1])

    def _match(
        self, pid: int, bounds: tuple[int, int, int, int], title: str, used: list[Any]
    ) -> Any:
        """Das Bedienungshilfen-Fenster zu einem Fenster der Fensterliste (gleiche Lage)."""
        left, top, right, bottom = bounds
        same: list[Any] = []
        elements: list[Any] = self._api.attr(self._api.app(pid), "AXWindows") or []
        for element in elements:
            x, y, width, height = self._frame(element)
            off = abs(x - left) + abs(y - top) + abs(width - (right - left))
            if off + abs(height - (bottom - top)) <= 4 and element not in used:
                same.append(element)
        named = [e for e in same if title and self._api.attr(e, "AXTitle") == title]
        return (named or same or [None])[0]

    def windows(self) -> list[Window]:
        self._check()
        found: list[Window] = []
        self._windows = {}
        used: list[Any] = []
        for number, pid, bounds, cg_title in self._api.cg_windows():
            element = self._match(pid, bounds, cg_title, used)
            if element is None:
                continue
            used.append(element)
            app = app_name(self._api.app_path(pid))
            title = self._api.attr(element, "AXTitle") or cg_title
            self._windows[number] = (pid, element, bounds)
            found.append(Window(number, window_title(app, _words(title)), app))
        return found

    def hidden(self) -> list[Window]:
        """Apps mit Fenstern, die gerade nicht zu sehen sind: auf einem anderen Schreibtisch, etwa
        hinter dem HUD im Vollbild, oder im Dock. Kennung ist hier der Prozess."""
        self._check()
        shown = {number for number, *_ in self._api.cg_windows()}
        owners = dict.fromkeys(
            pid
            for number, pid, (left, top, right, bottom), _ in self._api.cg_windows(everywhere=True)
            if number not in shown and right - left >= MIN_HIDDEN and bottom - top >= MIN_HIDDEN
        )
        names = {pid: app_name(self._api.app_path(pid)) for pid in owners}
        return [Window(pid, name, name) for pid, name in names.items() if name]

    def fetch(self, app: int) -> None:
        """Wechselt zur App, macOS damit auf ihren Schreibtisch; ein Fenster kommt aus dem Dock."""
        self._check()
        element = self._api.app(app)
        self._api.set_attr(element, "AXFrontmost", True)
        windows: list[Any] = self._api.attr(element, "AXWindows") or []
        if windows and all(self._api.attr(w, "AXMinimized") for w in windows):
            self._api.set_attr(windows[0], "AXMinimized", False)

    def _window(self, window: int) -> tuple[int, Any, tuple[int, int, int, int]]:
        if window not in self._windows:
            self.windows()
        if window not in self._windows:
            raise InputError("Das Fenster ist nicht mehr da.")
        return self._windows[window]

    def _front_pid(self) -> int | None:
        """Die App im Vordergrund. macOS beantwortet die systemweite Frage manchmal nicht (Fehler
        -25204, gemessen 24.12.); dann zählt das vorderste Fenster, dessen App sich meldet."""
        pid = self._api.focused_app_pid()
        if pid is not None:
            return pid
        owners = dict.fromkeys(owner for _, owner, *_ in self._api.cg_windows())
        attr = self._api.attr
        return next((p for p in owners if attr(self._api.app(p), "AXFrontmost") is True), None)

    def foreground(self) -> int:
        self.windows()
        pid = self._front_pid()
        if pid is None:
            return next(iter(self._windows), 0)
        focused = self._api.attr(self._api.app(pid), "AXFocusedWindow")
        own = [n for n, entry in self._windows.items() if entry[0] == pid]
        return next((n for n in own if self._windows[n][1] == focused), own[0] if own else 0)

    def activate(self, window: int) -> None:
        pid, element, _bounds = self._window(window)
        self._target = pid
        self._api.set_attr(self._api.app(pid), "AXFrontmost", True)
        self._api.perform(element, "AXRaise")

    def rect(self, window: int) -> tuple[int, int, int, int]:
        return self._window(window)[2]

    def cursor(self) -> tuple[int, int]:
        return self._api.cursor()

    def _on_target(self, x: int, y: int) -> None:
        """Nie auf etwas klicken, das über dem Fenster liegt (Systemabfragen, Hinweise)."""
        self._check()
        if self._target is None or self._api.window_pid_at(x, y) != self._target:
            raise InputError("Über dieser Stelle liegt etwas anderes: nichts geklickt.")

    def click(self, x: int, y: int, button: Button, double: bool) -> None:
        self._on_target(x, y)
        side = "left" if button == "links" else "right"
        self._api.post_mouse("move", x, y, 1)
        for count in range(1, 3 if double else 2):
            self._api.post_mouse(f"{side}_down", x, y, count)
            self._api.post_mouse(f"{side}_up", x, y, count)
            time.sleep(0.05)

    def scroll(self, x: int, y: int, notches: int) -> None:
        self._on_target(x, y)
        self._api.post_mouse("move", x, y, 1)
        self._api.post_scroll(notches)

    def _in_front(self) -> bool:
        return self._target is not None and self._front_pid() == self._target

    def _keys_to_target(self) -> None:
        """Tasten gehen an die App, die gerade vorne ist: nie an eine andere als die gemeinte."""
        self._check()
        if not self._in_front():
            raise InputError("Die App ist nicht mehr vorne: nichts getippt.")

    def type_text(self, text: str) -> None:
        self._keys_to_target()
        for number, char in enumerate(text.replace("\r\n", "\n")):
            if number and not self._in_front():  # zwischen den Tasten: nie bleibt eine gedrückt
                raise InputError(MOVED_AWAY)
            code = {"\n": 36, "\t": 48}.get(char)
            if code is None:
                self._api.post_char(char)
            else:
                self._api.post_key(code, True, 0)
                self._api.post_key(code, False, 0)
        if not self._in_front():
            raise InputError(MOVED_AWAY)

    def press(self, keys: list[int]) -> None:
        self._keys_to_target()
        layout = self._api.layout()
        codes = [mac_key(key, layout) for key in keys]
        flags = 0
        for code in codes:
            flags |= MODIFIER_FLAGS.get(code, 0)
            self._api.post_key(code, True, flags)
        for code in reversed(codes):
            flags &= ~MODIFIER_FLAGS.get(code, 0)
            # Die Haupttaste lässt sie bei gehaltenen Zusatztasten los.
            self._api.post_key(code, False, flags)

    def _focused_element(self) -> Any:
        pid = self._front_pid()
        return None if pid is None else self._api.attr(self._api.app(pid), "AXFocusedUIElement")

    def password_focused(self) -> bool:
        if self._api.secure_input():
            return True
        element = self._focused_element()
        return element is not None and self._api.attr(element, "AXSubrole") == "AXSecureTextField"

    def _control(self, element: Any, area: tuple[int, int, int, int] | None) -> Control | None:
        role = self._api.attr(element, "AXRole")
        if role not in KINDS:
            return None
        attr = self._api.attr
        return control_from(
            role,
            self._frame(element),
            subrole=attr(element, "AXSubrole") or "",
            title=attr(element, "AXTitle") or "",
            description=attr(element, "AXDescription") or "",
            # Nur feste Texte: was in Feldern steht, geht niemanden an.
            value=attr(element, "AXValue") or "" if role == "AXStaticText" else "",
            placeholder=attr(element, "AXPlaceholderValue") or "",
            area=area,
        )

    def _walk(self, root: Any) -> Iterator[Any]:
        stack = [(root, 0)]
        while stack:
            element, depth = stack.pop()
            yield element
            if depth < MAX_DEPTH:
                children: list[Any] = self._api.attr(element, "AXChildren") or []
                stack.extend((child, depth + 1) for child in reversed(children))

    def _read(self, root: Any, area: tuple[int, int, int, int]) -> list[Control]:
        found: list[Control] = []
        seen: set[tuple[str, int, int]] = set()
        deadline = time.monotonic() + READ_SECONDS
        for nodes, element in enumerate(self._walk(root)):
            if nodes >= MAX_NODES or len(found) >= MAX_CONTROLS or time.monotonic() > deadline:
                break
            control = self._control(element, area)
            if control is None or (control.name, control.x, control.y) in seen:
                continue
            seen.add((control.name, control.x, control.y))
            found.append(control)
        return found

    def controls(self, window: int) -> list[Control]:
        self._check()
        pid, element, bounds = self._window(window)
        # Electron-Apps bauen ihren Baum erst, wenn eine Bedienungshilfe das verlangt.
        self._api.set_attr(self._api.app(pid), "AXManualAccessibility", True)
        found = self._read(element, bounds)
        if len(found) < FEW_CONTROLS:
            time.sleep(WAKE_SECONDS)
            found = self._read(element, bounds)
        return found

    def focused(self) -> Control | None:
        element = self._focused_element()
        return None if element is None else self._control(element, None)

    def escape_down(self) -> bool:
        return self._api.key_down(ESC)
