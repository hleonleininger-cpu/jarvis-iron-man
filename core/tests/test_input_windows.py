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
