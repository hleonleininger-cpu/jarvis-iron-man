"""Handstopp (M17.10): eine offene Hand vor der Kamera beendet die Sprachausgabe.

Ein kleines Swift-Programm (mcp_servers/camera/hand.swift) schickt je Blick nur die Punkte der
gefundenen Hände, nie ein Bild. Es läuft nur, solange JARVIS spricht. Hier steht allein, was als
Stopp zählt: eine nahe, aufrechte Hand mit gespreizten Fingern, die neu ins Bild kommt und kurz
stillhält. Punkte werden weder gespeichert noch protokolliert.
"""

import asyncio
import math
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

# Handgelenk, Daumenspitze, dann je Finger (Zeige- bis kleiner) Grundgelenk, Mittelgelenk, Spitze.
# x und y in Bildhöhen, y nach oben, dazu die Sicherheit der Erkennung (0 bis 1).
type Point = tuple[float, float, float]
type Hand = tuple[Point, ...]
POINTS = 14

MIN_CONFIDENCE = 0.3
MIN_PALM = 0.1  # Handfläche in Bildhöhen: weiter hinten im Raum zählt nicht
MAX_TILT = 35.0  # Grad: quer gehalten stützt sie eher den Kopf
MIN_SPREAD = 12.0  # Grad zwischen Zeige- und kleinem Finger: flach an der Wange zählt nicht
MAX_DRIFT = 0.35  # in Handflächen: wer winkt, bewegt sich weiter
HOLD_SECONDS = 0.6
TIME_LIMIT_CODE = 4  # hand.swift endet nach fünf Minuten von selbst


def parse_hands(line: str) -> list[Hand]:
    hands: list[Hand] = []
    for part in line.split("|"):
        try:
            points = [tuple(float(n) for n in point.split(",")) for point in part.split()]
        except ValueError:
            continue
        if len(points) == POINTS and all(len(point) == 3 for point in points):
            hands.append(tuple((p[0], p[1], p[2]) for p in points))
    return hands


def _far(a: Point, b: Point) -> float:
    return math.hypot(b[0] - a[0], b[1] - a[1])


def _tilt(a: Point, b: Point) -> float:
    """Winkel der Strecke gegen die Senkrechte in Grad, 0 = nach oben."""
    return math.degrees(math.atan2(b[0] - a[0], b[1] - a[1]))


def is_open_hand(hand: Hand) -> bool:
    if len(hand) != POINTS or min(point[2] for point in hand) < MIN_CONFIDENCE:
        return False
    wrist, fingers = hand[0], [hand[i : i + 3] for i in range(2, POINTS, 3)]
    middle = fingers[1][0]
    palm = _far(wrist, middle)
    if palm < MIN_PALM or abs(_tilt(wrist, middle)) > MAX_TILT:
        return False
    for base, joint, tip in fingers:
        if _far(base, tip) < 0.55 * palm or _far(wrist, tip) < 1.1 * _far(wrist, joint):
            return False
    spread = _tilt(fingers[0][0], fingers[0][2]) - _tilt(fingers[3][0], fingers[3][2])
    return MIN_SPREAD <= abs((spread + 180) % 360 - 180) <= 120


class HandStop:
    """Bekommt jeden Blick und sagt, wann die Hand als Stopp zählt."""

    def __init__(self, hold_seconds: float = HOLD_SECONDS) -> None:
        self._hold = hold_seconds
        self._clear = False  # war schon einmal keine offene Hand zu sehen?
        self._since: tuple[float, Point] | None = None

    def feed(self, hands: list[Hand], now: float) -> bool:
        found = next((hand for hand in hands if is_open_hand(hand)), None)
        if found is None:
            self._clear, self._since = True, None
            return False
        if not self._clear:  # sie war schon da, als er zu sprechen begann: keine Geste
            return False
        middle = found[5]
        if self._since is None or _far(self._since[1], middle) > MAX_DRIFT * _far(found[0], middle):
            self._since = (now, middle)
        return now - self._since[0] >= self._hold


class CameraHands:
    """Startet und beendet das Kameraprogramm. `stop` kehrt sofort zurück; mit dem Programm geht
    auch die Kamera aus."""

    def __init__(self, program: Path, hold_seconds: float = HOLD_SECONDS) -> None:
        self._program = program
        self._hold = hold_seconds
        self._lock = threading.Lock()
        self._run = 0
        self.process: subprocess.Popen[str] | None = None
        self.failed = False  # keine Freigabe oder keine Kamera: bis zum Neustart aus

    def start(self, on_stop: Callable[[], None]) -> None:
        self.stop()
        if self.failed:
            return
        loop = asyncio.get_running_loop()
        threading.Thread(
            target=self._watch,
            args=(self._run, lambda: loop.call_soon_threadsafe(on_stop)),
            daemon=True,
        ).start()

    def stop(self) -> None:
        with self._lock:
            self._run += 1
            process, self.process = self.process, None
            if process is not None:
                process.kill()  # der Faden in _watch sammelt es ein

    def _watch(self, run: int, report: Callable[[], None]) -> None:
        with self._lock:
            if run != self._run:
                return
            try:
                process = subprocess.Popen(  # noqa: S603
                    [str(self._program)],
                    stdin=subprocess.PIPE,  # endet JARVIS, schließt sie sich: Kamera aus
                    stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,
                    text=True,
                )
            except OSError:
                self._give_up(None)
                return
            self.process = process
        judge = HandStop(self._hold)
        with process:
            assert process.stdout is not None
            for line in process.stdout:
                if judge.feed(parse_hands(line), time.monotonic()):
                    try:
                        report()
                    except RuntimeError:  # die Sitzung ist inzwischen zu Ende
                        process.kill()
                    break
            # Bis zum Ende lesen: sonst staut sich die Ausgabe, bis `stop` kommt.
            for _ in process.stdout:
                pass
        with self._lock:
            if run == self._run:  # von selbst geendet
                self._give_up(process.returncode)

    def _give_up(self, code: int | None) -> None:
        self.process = None
        if code == TIME_LIMIT_CODE:  # so lange sprach er am Stück; beim nächsten Mal wieder an
            return
        self.failed = True
        reason = "macOS erlaubt die Kamera nicht" if code == 3 else "die Kamera liefert nichts"
        print(f"Hinweis: Handstopp ist aus ({reason}).", file=sys.stderr)
