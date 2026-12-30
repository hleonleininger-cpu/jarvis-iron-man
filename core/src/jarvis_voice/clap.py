"""Doppelklatschen als Start (M2.13): reine Signalverarbeitung, kein Modell, kein Paket.

Ein Klatschen ist ein kurzer, lauter Stoß (höchstens ca. 130 ms) mit leiser Umgebung davor und
danach; Sprache ist länger laut. Zwei Stöße im Abstand von 0,15 bis 0,6 Sekunden gelten als
Doppelklatschen. Nach einem Treffer ruht der Erkenner eine Sekunde. Der Erkenner arbeitet nur, wenn
das Mikrofon offen ist: nicht im Schlafmodus, mit `klatsch_start` aber in der Ruhe nach "Gute
Nacht" (ADR-023).

Zum Einstellen der Schwelle schreibt `ClapNotes` auf Wunsch (`[voice] klatsch_messen`) Zeit, Pegel,
Dauer, Abstand und Grund ins lokale Log: nur Zahlen, nie Ton oder Text."""

import time
from collections.abc import Callable

from jarvis_voice.audio import rms
from jarvis_voice.protocols import FRAME_SECONDS

MAX_BURST_FRAMES = 4  # länger laut = Sprache oder Musik, kein Klatschen
MIN_GAP = 0.15
MAX_GAP = 0.6
REFRACTORY = 1.0
QUIET_FACTOR = 0.5  # unter threshold * diesem Faktor gilt wieder als leise
SOFT_FACTOR = 0.3  # nur Messung: ab threshold * diesem Faktor "zu leise" statt gar nichts
MAX_NOTES = 500  # je Start, damit das Log nicht endlos wächst


def _wall_clock() -> str:
    now = time.time()
    return f"{time.strftime('%H:%M:%S', time.localtime(now))}.{int(now * 1000) % 1000:03d}"


class ClapNotes:
    """Schreibt Messwerte; entscheidet nichts."""

    def __init__(
        self, write: Callable[[str], None], clock: Callable[[], str] = _wall_clock
    ) -> None:
        self._write, self._clock, self._count = write, clock, 0

    def line(self, text: str) -> None:
        self._count += 1
        if self._count <= MAX_NOTES:
            self._write(f"Klatschen {self._clock()}: {text}")
        elif self._count == MAX_NOTES + 1:
            self._write(f"Klatschen: Ende der Messung nach {MAX_NOTES} Zeilen.")

    def burst(self, peak: float, frames: int, gap: float | None, result: str) -> None:
        apart = "" if gap is None else f", Abstand {gap * 1000:.0f} ms"
        length = frames * FRAME_SECONDS * 1000
        self.line(f"Pegel {peak:.2f}, Dauer {length:.0f} ms{apart}: {result}")


class ClapDetector:
    def __init__(self, threshold: float = 0.3, notes: ClapNotes | None = None) -> None:
        self.threshold = threshold
        self.notes = notes
        self.reset()

    def reset(self) -> None:
        self._loud = 0  # wie viele Frames in Folge laut
        self._onset = 0.0
        self._first: float | None = None
        self._blocked_until = 0.0
        self._peak = 0.0  # nur Messung
        self._soft = 0
        self._soft_peak = 0.0

    def _note(self, burst: int, gap: float | None, result: str) -> None:
        if self.notes is not None:
            self.notes.burst(self._peak, burst, gap, result)

    def _measure_soft(self, level: float) -> None:
        """Kurze Geräusche unter der Schwelle: vielleicht ein zu leises Klatschen."""
        if level >= self.threshold * SOFT_FACTOR:
            self._soft += 1
            self._soft_peak = max(self._soft_peak, level)
            return
        if 0 < self._soft <= MAX_BURST_FRAMES and self._soft_peak < self.threshold:
            assert self.notes is not None
            self.notes.burst(self._soft_peak, self._soft, None, "zu leise")
        self._soft, self._soft_peak = 0, 0.0

    def process(self, frame: bytes, now: float) -> bool:
        """True, wenn mit diesem Frame ein Doppelklatschen abgeschlossen ist."""
        level = rms(frame)
        if self.notes is not None:
            self._measure_soft(level)
        if level >= self.threshold:
            if self._loud == 0:
                self._onset = now
                self._peak = 0.0
            self._peak = max(self._peak, level)
            self._loud += 1
            return False
        if level >= self.threshold * QUIET_FACTOR:
            return False  # Ausklingen: weder laut noch leise
        burst, self._loud = self._loud, 0
        if burst == 0:
            return False
        first = self._first
        gap = None if first is None else self._onset - first
        if now < self._blocked_until:
            self._note(burst, gap, "Ruhezeit nach einem Treffer")
            return False
        if burst > MAX_BURST_FRAMES:  # zu lang: Sprache
            self._note(burst, gap, "zu lang, eher Sprache oder Musik")
            self._first = None
            return False
        if gap is not None and MIN_GAP <= gap <= MAX_GAP:
            self._note(burst, gap, "Treffer")
            self._first = None
            self._blocked_until = now + REFRACTORY
            return True
        if gap is not None and gap < MIN_GAP:
            self._note(burst, gap, "zu schnell, zählt als Nachhall")
            return False  # Nachhall desselben Klatschens
        late = "" if gap is None else "zu langsam, gilt als "
        self._note(burst, gap, f"{late}erstes Klatschen")
        self._first = self._onset
        return False

    @staticmethod
    def frames_for(seconds: float) -> int:
        return max(1, round(seconds / FRAME_SECONDS))
