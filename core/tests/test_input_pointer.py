"""Der eigene Zeiger des Piloten (M17.6): Master sieht vor jedem Klick, wohin es geht, und kann
noch stoppen. Hier zeichnet eine Attrappe; echt ist nur das unsichtbare Fenster am PC."""

import sys
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from mcp_servers.input import server
from mcp_servers.input.adapter import Button, Control
from mcp_servers.input.pointer import SIZE, Pointer, picture, way
from mcp_servers.input.server import Schritt
from tests.test_input_pilot import PilotFake

BLACK = (0, 0, 0, 0)


def _pixel(data: bytes, x: int, y: int) -> tuple[int, ...]:
    at = (y * SIZE + x) * 4
    return tuple(data[at : at + 4])


# ------------------------------------------------------------------ Bild und Weg
def test_the_tip_of_the_arrow_marks_the_target() -> None:
    data = picture()
    assert len(data) == SIZE * SIZE * 4
    middle = SIZE // 2
    blue, green, red, alpha = _pixel(data, middle + 4, middle + 14)
    assert alpha == 255 and blue > green > red, "im Pfeil: deckendes Blau"
    assert _pixel(data, 0, 0) == BLACK, "am Rand: durchsichtig"


@pytest.mark.parametrize("ring", [0.0, 0.5, 1.0])
def test_colours_never_exceed_the_alpha(ring: float) -> None:
    """Windows verlangt vormultiplizierte Farben, sonst leuchten die Ränder falsch."""
    data = picture(ring)
    assert all(max(data[i : i + 3]) <= data[i + 3] for i in range(0, len(data), 4))


def test_the_ring_grows_with_the_click() -> None:
    def outermost(data: bytes) -> int:
        row = SIZE // 2
        return next((x for x in range(SIZE) if _pixel(data, x, row)[3]), SIZE)

    assert outermost(picture(0.9)) < outermost(picture(0.3))


def test_the_way_ends_exactly_on_the_target() -> None:
    points = way((10, 10), (500, 300))
    assert points[-1] == (500, 300)
    assert len(points) > 5
    assert way((7, 7), (7, 7)) == [(7, 7)]


# ------------------------------------------------------------------ Ablauf mit Attrappe
class SurfaceFake:
    def __init__(self) -> None:
        self.drawn: list[tuple[int, int]] = []
        self.closed = threading.Event()

    def draw(self, x: int, y: int, image: bytes, alpha: int) -> None:
        assert len(image) == SIZE * SIZE * 4 and 0 <= alpha <= 255
        self.drawn.append((x, y))

    def close(self) -> None:
        self.closed.set()


def test_show_returns_once_the_pointer_has_arrived() -> None:
    surface = SurfaceFake()
    device = Pointer(lambda: surface, lambda: (0, 0))
    device.show(300, 200)
    assert surface.drawn[0] != (300, 200) and surface.drawn[-1] == (300, 200)
    device.show(400, 250)
    assert surface.drawn[-1] == (400, 250)
    assert not surface.closed.is_set()
    device.hide()
    assert surface.closed.wait(2.0), "das Fenster muss wieder verschwinden"


def test_after_hiding_it_starts_again_at_the_mouse() -> None:
    surfaces: list[SurfaceFake] = []

    def make() -> SurfaceFake:
        surfaces.append(SurfaceFake())
        return surfaces[-1]

    device = Pointer(make, lambda: (0, 0))
    device.show(300, 200)
    device.hide()
    device.show(300, 200)
    device.hide()
    assert len(surfaces) == 2
    assert surfaces[1].drawn[0] != (300, 200)
    assert all(s.closed.wait(2.0) for s in surfaces)


def test_a_broken_pointer_never_holds_up_the_pilot() -> None:
    def broken() -> SurfaceFake:
        raise OSError("kein Fenster")

    device = Pointer(broken, lambda: (0, 0))
    before = time.monotonic()
    for _ in range(5):
        device.show(300, 200)
    device.hide()
    assert time.monotonic() - before < 0.5


def test_hide_without_show_does_nothing() -> None:
    surface = SurfaceFake()
    Pointer(lambda: surface, lambda: (0, 0)).hide()
    assert surface.drawn == [] and not surface.closed.is_set()


# ------------------------------------------------------------------ im Piloten
class PointerFake:
    """Schreibt in dieselbe Liste wie Maus und Tastatur: so zählt die Reihenfolge."""

    def __init__(self, fake: PilotFake) -> None:
        self.fake = fake
        self.nudge = 0  # so weit schiebt Master die Maus, während der Zeiger unterwegs ist

    def show(self, x: int, y: int) -> None:
        self.fake.calls.append(("zeiger", x, y))
        self.fake.mouse = (self.fake.mouse[0] + self.nudge, self.fake.mouse[1])

    def hide(self) -> None:
        self.fake.calls.append(("zeiger weg",))


class PointingFake(PilotFake):
    def __init__(self) -> None:
        super().__init__()
        self.pointer = PointerFake(self)


@pytest.fixture
def fake(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[PointingFake]:
    device = PointingFake()
    monkeypatch.setattr(server, "adapter", lambda: device)
    monkeypatch.setattr(server, "STEP_PAUSE", 0.0)
    server.configure(marker=tmp_path / "not-aus")
    yield device
    server.configure()


def _names(fake: PointingFake) -> list[object]:
    return [call[0] for call in fake.calls]


def test_the_pointer_is_there_before_the_click(fake: PointingFake) -> None:
    steps = [
        Schritt(aktion="klick", element="Speichern"),
        Schritt(aktion="tippen", element="Nachricht", text="Hallo"),
        Schritt(aktion="tasten", tasten="tab"),
    ]
    assert server.pilot_steps_data("Notiz", steps)["ok"] is True
    assert _names(fake) == ["zeiger", "click", "zeiger", "click", "type", "press", "zeiger weg"]
    assert fake.calls[0] == ("zeiger", 200, 100) and fake.calls[2] == ("zeiger", 300, 300)


def test_typing_at_the_cursor_points_at_the_focused_field(fake: PointingFake) -> None:
    fake.focus = Control("Text-Editor", "Feld", 420, 310)
    assert server.pilot_steps_data("Notiz", [Schritt(aktion="tippen", text="Hallo")])["ok"] is True
    assert _names(fake) == ["zeiger", "type", "zeiger weg"]
    assert fake.calls[0] == ("zeiger", 420, 310)


def test_moving_the_mouse_while_it_travels_prevents_the_click(fake: PointingFake) -> None:
    fake.pointer.nudge = 200
    result = server.pilot_steps_data("Notiz", [Schritt(aktion="klick", element="Speichern")])
    assert result["ok"] is False and "Maus" in result["fehler"]
    assert result["erledigte_schritte"] == 0
    assert _names(fake) == ["zeiger", "zeiger weg"]


def test_it_never_points_at_a_pay_button(fake: PointingFake) -> None:
    fake.items = [Control("Weiter", "Schaltfläche", 200, 100)]
    plain = fake.click

    def click(x: int, y: int, button: Button, double: bool) -> None:
        plain(x, y, button, double)
        fake.items = [Control("Weiter und Bestellung abschließen", "Schaltfläche", 210, 110)]

    fake.click = click
    steps = [Schritt(aktion="klick", element="Weiter")] * 2
    assert server.pilot_steps_data("Notiz", steps)["grund"] == "not_allowed"
    assert _names(fake) == ["zeiger", "click", "zeiger weg"]


# ------------------------------------------------------------------ echtes Fenster
def test_the_real_window_takes_no_clicks_and_no_focus() -> None:
    """Weit außerhalb des Bildschirms: Master sieht davon nichts."""
    if sys.platform != "win32":
        pytest.skip("nur unter Windows")
    from mcp_servers.input import windows

    device = windows.WindowsInput()
    window = windows.PointerWindow()
    try:
        window.draw(-20000, -20000, picture(), 255)
        flags = windows.WS_EX_TRANSPARENT | windows.WS_EX_NOACTIVATE | windows.WS_EX_LAYERED
        assert window.style() & flags == flags
        assert device.foreground() != window.handle
        listed = [w.handle for w in device.windows()]
        assert window.handle not in listed, "der Zeiger ist kein Fenster für den Piloten"
    finally:
        window.close()
