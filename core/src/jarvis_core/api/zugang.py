"""Sperre nach Fehlversuchen für die Geräte-Token (ADR-047). Nur im Arbeitsspeicher.

Ein gültiges Token wird immer angenommen, sonst ließe sich der Not-Aus aussperren."""

import time
from collections import deque
from collections.abc import Callable

FAILURES = 10
WINDOW_SECONDS = 300.0
MAX_PEERS = 1000


class Lockout:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._failed: dict[str, deque[float]] = {}
        self._locked: dict[str, float] = {}  # Gegenstelle -> gesperrt bis
        self._audited: dict[str, float] = {}  # Gegenstelle -> letzter Audit-Eintrag

    def failed(self, peer: str) -> tuple[bool, bool]:
        """(gesperrt, ins Audit). Je Gegenstelle und Zeitfenster höchstens ein Audit-Eintrag."""
        now = self._clock()
        if peer not in self._failed and len(self._failed) >= MAX_PEERS:
            self._failed.clear()
            self._locked.clear()
            self._audited.clear()
        times = self._failed.setdefault(peer, deque(maxlen=FAILURES))
        locked = now < self._locked.get(peer, 0.0)
        times.append(now)
        if not locked and len(times) == FAILURES and now - times[0] <= WINDOW_SECONDS:
            self._locked[peer] = now + WINDOW_SECONDS  # ab dem nächsten Versuch
        audit = now - self._audited.get(peer, -WINDOW_SECONDS) >= WINDOW_SECONDS
        if audit:
            self._audited[peer] = now
        return locked, audit
