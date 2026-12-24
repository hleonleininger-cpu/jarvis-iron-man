"""Bildschirmaufnahme unter Windows: welches Fenster gemeint ist, wenn das HUD davor liegt."""

import ctypes
import importlib
import sys
from collections.abc import Callable, Iterator
from types import SimpleNamespace
from typing import Any, cast
from unittest.mock import MagicMock

import pytest

from mcp_servers.screen.adapter import Image

BIG = (0, 0, 1200, 800)


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    name = "mcp_servers.screen.windows"
    if sys.platform != "win32":
        monkeypatch.setattr(ctypes, "WinDLL", MagicMock(), raising=False)
        monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    before = sys.modules.pop(name, None)
    yield importlib.import_module(name)
    sys.modules.pop(name, None)
    if before is not None:
        sys.modules[name] = before


def _window(title: str, rect: tuple[int, int, int, int] = BIG, **state: bool) -> SimpleNamespace:
    full = {"visible": True, "iconic": False, "cloaked": False, "hung": False} | state
    return SimpleNamespace(title=title, rect=rect, **full)


def desktop(
    windows: Any, monkeypatch: pytest.MonkeyPatch, *order: SimpleNamespace
) -> tuple[Any, list[object]]:
    """Fenster von vorne nach hinten, Nummern ab 1; das erste ist das aktive. Merkt sich, was
    fotografiert wurde: "bildschirm" oder die Nummer des Fensters."""
    taken: list[object] = []

    def at(hwnd: int) -> SimpleNamespace:
        return order[hwnd - 1]

    def state(name: str) -> Callable[[int], bool]:
        return lambda hwnd: getattr(at(hwnd), name)

    def text(hwnd: int, buffer: Any, _size: int) -> None:
        buffer.value = at(hwnd).title

    def each(callback: Any, _param: int) -> None:
        for number in range(1, len(order) + 1):
            callback(number, 0)

    def rect(hwnd: int, target: Any) -> int:
        box = target._obj
        box.left, box.top, box.right, box.bottom = at(hwnd).rect
        return 1

    def cloaked(hwnd: int, _which: int, target: Any, _size: int) -> int:
        target._obj.value = int(at(hwnd).cloaked)
        return 0

    user32 = SimpleNamespace(
        GetForegroundWindow=lambda: 1 if order else 0,
        GetWindowTextW=text,
        EnumWindows=each,
        GetWindowRect=rect,
        IsWindowVisible=state("visible"),
        IsIconic=state("iconic"),
        IsHungAppWindow=state("hung"),
        GetSystemMetrics=MagicMock(return_value=1000),
    )

    def grab(*_area: int) -> Image:
        taken.append("bildschirm")
        return Image(1, 1, b"\0\0\0\0")

    def photograph(hwnd: int) -> Image:
        taken.append(hwnd)
        return Image(1, 1, b"\0\0\0\0")

    monkeypatch.setattr(windows, "_user32", user32)
    monkeypatch.setattr(
        windows, "_dwmapi", SimpleNamespace(DwmGetWindowAttribute=cloaked), raising=False
    )
    monkeypatch.setattr(windows, "_grab", grab)
    monkeypatch.setattr(windows, "_photograph", photograph, raising=False)
    return windows.WindowsScreen(), taken


@pytest.mark.parametrize("area", ["bildschirm", "fenster"])
def test_behind_the_hud_the_last_used_window_is_meant(
    windows: Any, monkeypatch: pytest.MonkeyPatch, area: str
) -> None:
    """ "Hey Jarvis" holt das HUD als Vollbild nach vorn: Sonst beschriebe er nur sich selbst."""
    screen, taken = desktop(
        windows,
        monkeypatch,
        _window("JARVIS HUD"),
        _window("", BIG),  # Hilfsfenster ohne Titel: die Sperrliste griffe nicht
        _window("Versteckt", visible=False),
        _window("In der Taskleiste", iconic=True),
        _window("Einstellungen", cloaked=True),  # schlafende App, für Windows "sichtbar"
        _window("Leiste", (0, 0, 1200, 40)),
        _window("Hängt", hung=True),
        _window("Notiz.txt - Editor"),
        _window("Firefox"),
        _window("Program Manager"),
    )
    screen.capture(area)
    assert taken == [8]
    assert screen.foreground_title() == "Notiz.txt - Editor"  # diesen Titel prüft die Sperrliste


@pytest.mark.parametrize("behind", [[], [_window("Program Manager")]])
def test_with_only_the_hud_open_it_is_shown_as_before(
    windows: Any, monkeypatch: pytest.MonkeyPatch, behind: list[SimpleNamespace]
) -> None:
    screen, taken = desktop(windows, monkeypatch, _window("JARVIS HUD"), *behind)
    screen.capture("bildschirm")
    assert taken == ["bildschirm"] and screen.foreground_title() == "JARVIS HUD"


def test_with_another_window_in_front_nothing_changes(
    windows: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    screen, taken = desktop(windows, monkeypatch, _window("Firefox"), _window("JARVIS HUD"))
    screen.capture("bildschirm")
    screen.capture("fenster")
    assert taken == ["bildschirm", "bildschirm"] and screen.foreground_title() == "Firefox"


# ------------------------------------------------------------------ echtes Fenster
def _own_window(style: int) -> Any:
    """Weit außerhalb des Bildschirms, ohne Fokus: Master sieht davon nichts."""
    user32 = cast(Any, ctypes).WinDLL("user32")
    user32.CreateWindowExW.restype = ctypes.c_void_p
    no_focus, popup_visible = 0x08000080, 0x90000000
    return user32.CreateWindowExW(
        no_focus, "STATIC", "JARVIS Test", popup_visible | style, -20000, -20000, 300, 200,
        None, None, None, None,
    )  # fmt: skip


def test_a_covered_window_is_really_photographed(windows: Any) -> None:
    if sys.platform != "win32":
        pytest.skip("nur unter Windows")
    hwnd = _own_window(0)
    try:
        image = windows._photograph(hwnd)
    finally:
        ctypes.WinDLL("user32").DestroyWindow(ctypes.c_void_p(hwnd))
    assert (image.width, image.height) == (300, 200)
    pixels = {image.bgra[i : i + 3] for i in range(0, len(image.bgra), 4)}
    assert len(pixels) > 1  # Schrift auf Grund


def test_an_empty_picture_is_not_described(windows: Any) -> None:
    """Manche Programme malen verdeckt nichts: Dann sagt er, was hilft, statt zu raten."""
    if sys.platform != "win32":
        pytest.skip("nur unter Windows")
    hwnd = _own_window(4)  # ein einfarbiges Feld
    try:
        with pytest.raises(windows.ScreenError, match="Öffne"):
            windows._photograph(hwnd)
    finally:
        ctypes.WinDLL("user32").DestroyWindow(ctypes.c_void_p(hwnd))
