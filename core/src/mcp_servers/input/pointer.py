"""Der eigene Zeiger des Piloten (M17.6): Bild, Weg und Ablauf, ohne Systemaufrufe.

Bevor JARVIS klickt, scrollt oder in ein Feld tippt, fährt ein großer blauer Pfeil an die Stelle.
Master sieht so vorher, was gleich passiert, und kann mit der Maus oder 2x Esc noch stoppen. Nach
dem letzten Schritt blendet er aus. Er ist nur Anzeige: Fehler daran halten den Piloten nie auf.
Das Fenster dazu zeichnet `windows.py`.
"""

import functools
import math
import queue
import threading
import time
from collections.abc import Callable
from typing import NamedTuple, Protocol

SIZE = 96  # Kante des Bildes in Pixeln; die Pfeilspitze liegt genau in der Mitte
FRAME = 1 / 60
TRAVEL_SECONDS = 0.25
ARRIVE_SECONDS = 1.0  # länger wartet der Pilot nie auf den Zeiger
IDLE_SECONDS = 0.05
RING_FRAMES = 8
FADE_FRAMES = 12

_BLUE = (0x38, 0xBD, 0xF8)  # Akzentfarbe des HUD
_WHITE = (255, 255, 255)
_ARROW = [
    (x * 1.5, y * 1.5)
    for x, y in ((0, 0), (0, 22), (5.5, 17), (9.5, 26), (13.5, 24), (9.5, 15.5), (16.5, 15.5))
]
_GLOW = 7.0  # so weit leuchtet der Rand
_RING_FROM, _RING_TO = 8.0, SIZE / 2 - 3

type Point = tuple[int, int]


class Surface(Protocol):
    """Ein kleines Fenster über allem. Wird im selben Thread geöffnet, bemalt und geschlossen."""

    def draw(self, x: int, y: int, image: bytes, alpha: int) -> None:
        """Bild (SIZE x SIZE, BGRA, vormultipliziert) mit der Mitte auf x, y."""
        ...

    def close(self) -> None: ...


def _arrow_distance(x: float, y: float) -> float:
    """Abstand zum Rand des Pfeils, innen negativ."""
    nearest, inside = math.inf, False
    for (ax, ay), (bx, by) in zip(_ARROW, _ARROW[1:] + _ARROW[:1], strict=True):
        dx, dy = bx - ax, by - ay
        along = max(0.0, min(1.0, ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)))
        nearest = min(nearest, math.hypot(x - ax - along * dx, y - ay - along * dy))
        if (ay > y) != (by > y) and x < ax + dx * (y - ay) / dy:
            inside = not inside
    return -nearest if inside else nearest


def _arrow_pixel(x: float, y: float) -> tuple[tuple[int, int, int], float]:
    distance = _arrow_distance(x, y)
    if distance <= -2.0:
        return _BLUE, 1.0
    if distance <= 0.5:
        return _WHITE, min(1.0, 0.5 - distance)
    return _BLUE, 0.45 * max(0.0, 1 - distance / _GLOW) ** 2


@functools.lru_cache(maxsize=RING_FRAMES + 2)
def picture(ring: float = 0.0) -> bytes:
    """Der Pfeil, dazu ab ring > 0 der Ring des Klicks (1.0: außen angekommen, verblasst)."""
    middle = SIZE // 2
    radius = _RING_FROM + (_RING_TO - _RING_FROM) * ring
    data = bytearray(SIZE * SIZE * 4)
    for row in range(SIZE):
        for column in range(SIZE):
            x, y = column - middle, row - middle
            colour, alpha = _BLUE, 0.0
            if -_GLOW < x < 25 + _GLOW and -_GLOW < y < 39 + _GLOW:
                colour, alpha = _arrow_pixel(x, y)
            if ring > 0:
                line = 1 - abs(math.hypot(x, y) - radius) / 2
                strength = line * (1.1 - ring)
                if strength > alpha:
                    colour, alpha = _BLUE, min(1.0, strength)
            if alpha > 0:
                red, green, blue = (int(part * alpha) for part in colour)
                at = (row * SIZE + column) * 4
                data[at : at + 4] = bytes((blue, green, red, math.ceil(255 * alpha)))
    return bytes(data)


def way(start: Point, end: Point) -> list[Point]:
    """Die Stationen bis zum Ziel: schnell los, sanft ankommen."""
    if start == end:
        return [end]
    steps = round(TRAVEL_SECONDS / FRAME)
    points: list[Point] = []
    for step in range(1, steps + 1):
        done = 1 - (1 - step / steps) ** 3
        points.append(
            (round(start[0] + (end[0] - start[0]) * done),
             round(start[1] + (end[1] - start[1]) * done))
        )  # fmt: skip
    return points


class _Job(NamedTuple):
    end: Point
    arrived: threading.Event


class Pointer:
    """`show` fährt hin und kehrt nach der Ankunft zurück, `hide` blendet im Hintergrund aus."""

    def __init__(self, surface: Callable[[], Surface], start: Callable[[], Point]) -> None:
        self._surface, self._start = surface, start
        self._jobs: queue.Queue[_Job | None] | None = None
        self._broken = False

    def show(self, x: int, y: int) -> None:
        if self._broken:
            return
        arrived = threading.Event()
        job = _Job((x, y), arrived)
        if self._jobs is None:
            self._jobs = queue.Queue()
            self._jobs.put(job)  # vor dem Start: geht das Fenster nicht auf, wartet niemand
            threading.Thread(
                target=self._run, args=(self._jobs, self._start()), daemon=True, name="zeiger"
            ).start()
        else:
            self._jobs.put(job)
        arrived.wait(ARRIVE_SECONDS)

    def hide(self) -> None:
        if self._jobs is not None:
            self._jobs.put(None)
            self._jobs = None

    def _run(self, jobs: queue.Queue[_Job | None], at: Point) -> None:
        arrived: threading.Event | None = None
        try:
            surface = self._surface()
            try:
                while (job := self._wait(jobs, surface, at)) is not None:
                    end, arrived = job
                    for point in way(at, end):
                        surface.draw(*point, picture(), 255)
                        time.sleep(FRAME)
                    at = end
                    arrived.set()
                    for frame in range(1, RING_FRAMES + 1):
                        surface.draw(*at, picture(frame / RING_FRAMES), 255)
                        time.sleep(FRAME)
                for frame in range(FADE_FRAMES, 0, -1):
                    surface.draw(*at, picture(), 255 * frame // FADE_FRAMES)
                    time.sleep(FRAME)
            finally:
                surface.close()
        except Exception:  # nur Anzeige: dann eben ohne Zeiger weiter
            self._broken = True
            while not jobs.empty():
                waiting = jobs.get()
                if waiting is not None:
                    waiting.arrived.set()
            if arrived is not None:
                arrived.set()

    @staticmethod
    def _wait(jobs: queue.Queue[_Job | None], surface: Surface, at: Point) -> _Job | None:
        """Der nächste Auftrag; bis dahin bleibt das Fenster ansprechbar."""
        while True:
            try:
                return jobs.get(timeout=IDLE_SECONDS)
            except queue.Empty:
                surface.draw(*at, picture(), 255)
