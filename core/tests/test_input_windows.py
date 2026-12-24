"""Windows-Umsetzung für Maus und Tastatur: nur die Teile ohne Systemaufruf, mit Attrappen."""

import ctypes
import importlib
import sys
from collections.abc import Iterator
from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> Iterator[Any]:
    name = "mcp_servers.input.windows"
    if sys.platform != "win32":
        monkeypatch.setattr(ctypes, "WinDLL", MagicMock(), raising=False)
        monkeypatch.setattr(ctypes, "WINFUNCTYPE", ctypes.CFUNCTYPE, raising=False)
    before = sys.modules.pop(name, None)
    yield importlib.import_module(name)
    sys.modules.pop(name, None)
    if before is not None:
        sys.modules[name] = before


def _node(kind: str, name: str = "", password: bool = False) -> Any:
    box = SimpleNamespace(left=10, top=20, right=110, bottom=40)
    return SimpleNamespace(
        ControlTypeName=kind, Name=name, IsOffscreen=False, BoundingRectangle=box,
        IsPassword=password,
    )  # fmt: skip


def test_a_nameless_password_field_is_still_recognised(windows: Any) -> None:
    """Webseiten beschriften Felder oft nicht: vorher war es "unbekannt" und bekam Text."""
    found = windows._control(_node("EditControl", password=True))
    assert found is not None and found.password is True and found.name
    plain = windows._control(_node("EditControl"))
    assert plain is not None and plain.password is False
    assert windows._control(_node("ButtonControl")) is None


def _page(read_only: object) -> SimpleNamespace:
    def pattern() -> SimpleNamespace | None:
        if isinstance(read_only, Exception):
            raise read_only
        return None if read_only is None else SimpleNamespace(IsReadOnly=read_only)

    node = _node("DocumentControl", "Kasse")
    node.GetValuePattern = pattern
    return node


def test_a_whole_web_page_is_no_input_field(windows: Any) -> None:
    """Meldet der Browser nur die Seite, weiß niemand, ob die Marke in einem Bezahlfeld steht."""
    assert windows._control(_page(True)) is None


@pytest.mark.parametrize("read_only", [False, None, OSError("COM")])
def test_a_document_one_can_write_in_stays_a_field(windows: Any, read_only: object) -> None:
    found = windows._control(_page(read_only))  # Editor, Word
    assert found is not None and found.kind == "Feld"


@pytest.mark.parametrize("desktop", ["Winlogon", "", "Screen-saver"])
def test_a_locked_pc_gets_no_input_at_all(
    windows: Any, monkeypatch: pytest.MonkeyPatch, desktop: str
) -> None:
    """Auch nicht den Alt-Druck, mit dem der Pilot sonst ein Fenster nach vorne holt."""
    sent: list[object] = []

    def send(*inputs: object) -> None:
        sent.append(inputs)

    monkeypatch.setattr(windows, "_send", send)
    monkeypatch.setattr(windows, "_input_desktop", lambda: desktop)
    with pytest.raises(windows.InputError, match="gesperrt"):
        windows.WindowsInput().activate(0)
    assert sent == []


def test_an_unreadable_desktop_counts_as_locked(
    windows: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    user32 = MagicMock()
    user32.OpenInputDesktop.return_value = 0
    monkeypatch.setattr(windows, "_user32", user32)
    assert windows._input_desktop() == ""


def test_keys_go_only_to_the_window_that_was_brought_forward(
    windows: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Zwischen der Prüfung und dem Tippen kann ein anderes Fenster nach vorne kommen."""
    front = [7]
    sent: list[int] = []
    leaves_after = [99]

    def send(*inputs: Any) -> None:
        sent.append(len(inputs))
        if len(sent) == leaves_after[0]:
            front[0] = 8

    api = MagicMock()
    api.GetForegroundWindow.side_effect = lambda: front[0]
    api.IsIconic.return_value = False
    monkeypatch.setattr(windows, "_user32", api)
    monkeypatch.setattr(windows, "_send", send)
    monkeypatch.setattr(windows, "_input_desktop", lambda: "Default")
    device = windows.WindowsInput()
    with pytest.raises(
        windows.InputError, match="nichts getippt"
    ):  # noch kein Fenster nach vorne geholt
        device.type_text("a")
    device.activate(7)
    sent.clear()
    device.type_text("ab\n")
    device.press([0x11, 0x53])
    assert len(sent) == 4
    for other in (8, 0):
        front[0] = other
        sent.clear()
        with pytest.raises(windows.InputError, match="nichts getippt"):
            device.type_text("a")
        with pytest.raises(windows.InputError, match="nichts getippt"):
            device.press([0x11, 0x53])
        assert sent == []
    front[0], leaves_after[0] = 7, 2
    with pytest.raises(windows.InputError, match="nur der Anfang"):  # nach zwei Zeichen: Schluss
        device.type_text("abcd")
    assert len(sent) == 2
    front[0] = 7
    sent.clear()
    leaves_after[0] = 1
    device.press([0x12, 0x73])  # Alt+F4 darf das Fenster wechseln
