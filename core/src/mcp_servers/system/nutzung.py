"""Nutzungszeit je App (M17.4): Wie lange war welches Programm vorne?

Gemessen wird nur, wenn Master in den letzten fünf Minuten Maus oder Tastatur benutzt hat.
Gespeichert werden je Tag nur Programmnamen und Sekunden, nie Fenstertitel oder Inhalte, lokal in
einer JSON-Datei und höchstens 14 Tage.
"""

import json
import subprocess
import sys
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

IDLE_SECONDS = 300.0
MAX_GAP_SECONDS = 15.0  # größere Lücken (Ruhezustand, Core aus) zählen nicht
SAVE_SECONDS = 60.0
KEEP_DAYS = 14
RANGES = {"heute": (0, 1), "gestern": (1, 2), "woche": (0, 7)}


def front_app() -> str | None:
    """Programm im Vordergrund (nur der Name), None wenn nicht lesbar."""
    try:
        if sys.platform == "win32":
            import ctypes
            from ctypes import wintypes

            import psutil

            user32 = ctypes.windll.user32
            pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
            return Path(psutil.Process(pid.value).name()).stem if pid.value else None
        if sys.platform == "darwin":
            front = subprocess.run(  # noqa: S603
                ["/usr/bin/lsappinfo", "front"], capture_output=True, text=True, timeout=2
            ).stdout.strip()
            info = subprocess.run(  # noqa: S603
                ["/usr/bin/lsappinfo", "info", "-only", "name", front],
                capture_output=True,
                text=True,
                timeout=2,
            ).stdout
            name = info.partition("=")[2].strip().strip('"')
            return name or None
    except Exception:  # Messen darf den Server nie stören
        return None
    return None


def idle_seconds() -> float:
    """Sekunden seit der letzten Eingabe; unbekannt zählt als 0."""
    try:
        if sys.platform == "win32":
            import ctypes

            class LastInput(ctypes.Structure):
                _fields_ = [("size", ctypes.c_uint), ("tick", ctypes.c_uint)]

            last = LastInput(ctypes.sizeof(LastInput), 0)
            if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(last)):
                return 0.0
            now = ctypes.windll.kernel32.GetTickCount()
            return ((now - last.tick) & 0xFFFFFFFF) / 1000.0
        if sys.platform == "darwin":
            out = subprocess.run(  # noqa: S603
                ["/usr/sbin/ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True, timeout=2
            ).stdout
            for line in out.splitlines():
                if '"HIDIdleTime"' in line:
                    return int(line.rpartition("=")[2]) / 1e9
    except Exception:
        return 0.0
    return 0.0


class Tracker:
    def __init__(
        self,
        path: Path,
        front: Callable[[], str | None] = front_app,
        idle: Callable[[], float] = idle_seconds,
        clock: Callable[[], datetime] = datetime.now,
    ) -> None:
        self.path = path
        self._front, self._idle, self._clock = front, idle, clock
        self._days: dict[str, dict[str, float]] | None = None
        self._last: datetime | None = None
        self._saved: datetime | None = None

    def _load(self) -> dict[str, dict[str, float]]:
        if self._days is None:
            try:
                data: Any = json.loads(self.path.read_text(encoding="utf-8"))
                self._days = {
                    str(day): {str(a): float(s) for a, s in apps.items()}
                    for day, apps in data.items()
                }
            except (OSError, ValueError, AttributeError, TypeError):
                self._days = {}
        return self._days

    def sample(self) -> None:
        now = self._clock()
        gap = (now - self._last).total_seconds() if self._last else 0.0
        self._last = now
        if not 0 < gap <= MAX_GAP_SECONDS or self._idle() >= IDLE_SECONDS:
            return
        app = self._front()
        if not app:
            return
        day = self._load().setdefault(now.date().isoformat(), {})
        day[app] = day.get(app, 0.0) + gap
        if self._saved is None or (now - self._saved).total_seconds() >= SAVE_SECONDS:
            self.save()

    def save(self) -> None:
        days = self._load()
        oldest = (self._clock() - timedelta(days=KEEP_DAYS)).date().isoformat()
        for day in [d for d in days if d < oldest]:
            del days[day]
        self._saved = self._clock()
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(days, ensure_ascii=False), encoding="utf-8")
            temporary.replace(self.path)
        except OSError:
            return

    def usage(self, zeitraum: str = "heute") -> dict[str, Any]:
        if zeitraum not in RANGES:
            return {
                "ok": False,
                "fehler": "Zeitraum: heute, gestern oder woche.",
                "grund": "invalid_input",
            }
        first, after = RANGES[zeitraum]
        today = self._clock().date()
        total: dict[str, float] = {}
        for back in range(first, after):
            for app, seconds in self._load().get((today - timedelta(back)).isoformat(), {}).items():
                total[app] = total.get(app, 0.0) + seconds
        ranked = sorted(total.items(), key=lambda item: -item[1])
        apps = [{"app": a, "minuten": round(s / 60)} for a, s in ranked if round(s / 60) > 0]
        return {"ok": True, "zeitraum": zeitraum, "apps": apps[:10]}
