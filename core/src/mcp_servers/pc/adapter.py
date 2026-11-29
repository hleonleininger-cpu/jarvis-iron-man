"""Schnittstelle zum Betriebssystem (M4.1). Der Server `pc` kennt nur diese Schnittstelle; die
Windows-Umsetzung steht in `windows.py`, Tests nutzen eine Attrappe. Auf anderen Systemen
antwortet `Unsupported` ehrlich "nur unter Windows", statt so zu tun, als ginge es.
"""

from typing import Literal, Protocol

type Position = Literal["links", "rechts", "maximieren", "minimieren", "wiederherstellen"]
type Volume = Literal["lauter", "leiser", "stumm"]
type Power = Literal["ruhezustand", "herunterfahren", "neustart"]


class PcError(Exception):
    """Etwas ging am System nicht (deutsche Meldung, ohne Inhalte wie Fenstertitel)."""


class OsAdapter(Protocol):
    def running(self, exe: str) -> int:
        """Wie viele Prozesse mit diesem Programmnamen laufen."""
        ...

    def launch(self, target: str) -> None:
        """Öffnet ein Ziel aus der App-Liste (Programm, Verknüpfung, shell:-Adresse); nie eine
        Befehlszeile und nie über eine Shell mit Argumenten."""
        ...

    def close(self, exe: str) -> int:
        """Bittet alle Fenster des Programms, sich zu schließen (wie das X). Anzahl Fenster."""
        ...

    def kill(self, exe: str) -> int:
        """Beendet die Prozesse hart. Anzahl Prozesse."""
        ...

    def arrange(self, position: Position) -> None:
        """Ordnet das Fenster im Vordergrund an."""
        ...

    def volume(self, action: Volume, steps: int) -> None:
        """Lautstärke-Tasten drücken (je Schritt 2 % unter Windows)."""
        ...

    def brightness(self, percent: int) -> None:
        """Helligkeit eingebauter Bildschirme (Laptop). Am Desktop: PcError."""
        ...

    def set_clipboard(self, text: str) -> None: ...

    def lock(self) -> None: ...

    def power(self, action: Power, seconds: int) -> None:
        """Ruhezustand sofort; Herunterfahren/Neustart mit Frist in Sekunden."""
        ...

    def cancel_shutdown(self) -> None: ...


class Unsupported:
    """Für Linux und den Mac: jede Aktion sagt ehrlich, dass sie nur unter Windows geht."""

    def _no(self) -> PcError:
        return PcError("Das geht nur auf dem Windows-PC.")

    def running(self, exe: str) -> int:
        raise self._no()

    def launch(self, target: str) -> None:
        raise self._no()

    def close(self, exe: str) -> int:
        raise self._no()

    def kill(self, exe: str) -> int:
        raise self._no()

    def arrange(self, position: Position) -> None:
        raise self._no()

    def volume(self, action: Volume, steps: int) -> None:
        raise self._no()

    def brightness(self, percent: int) -> None:
        raise self._no()

    def set_clipboard(self, text: str) -> None:
        raise self._no()

    def lock(self) -> None:
        raise self._no()

    def power(self, action: Power, seconds: int) -> None:
        raise self._no()

    def cancel_shutdown(self) -> None:
        raise self._no()


def default_adapter() -> OsAdapter:
    import sys

    if sys.platform == "win32":
        from mcp_servers.pc.windows import WindowsAdapter

        return WindowsAdapter()
    return Unsupported()
