"""Schnittstelle zum Betriebssystem (M4.1). Der Server `pc` kennt nur diese Schnittstelle; die
Windows-Umsetzung steht in `windows.py`, Tests nutzen eine Attrappe. Auf anderen Systemen
antwortet `Unsupported` ehrlich "nur unter Windows", statt so zu tun, als ginge es.
"""

import json
from dataclasses import dataclass
from datetime import datetime
from typing import Literal, Protocol, cast

type Position = Literal["links", "rechts", "maximieren", "minimieren", "wiederherstellen"]
type Volume = Literal["lauter", "leiser", "stumm", "an", "aus"]
type Media = Literal["start_pause", "weiter", "zurueck", "stopp", "video_stopp", "video_weiter"]
type Power = Literal["ruhezustand", "herunterfahren", "neustart"]


class PcError(Exception):
    """Etwas ging am System nicht (deutsche Meldung, ohne Inhalte wie Fenstertitel)."""


@dataclass(frozen=True)
class StartEntry:
    """Ein Eintrag des Startmenüs: Verknüpfung (.lnk) oder Store-App."""

    name: str
    target: str  # Pfad der Verknüpfung oder "shell:AppsFolder\\<App-Kennung>"
    resolved: str  # Ziel der Verknüpfung (Programm) oder die App-Kennung; "" = unbekannt


def parse_start_menu(raw: bytes) -> list[StartEntry]:
    """JSON aus START_MENU_SCRIPT (windows.py) -> Einträge. Kaputtes wird übergangen."""
    try:
        items: object = json.loads(raw.decode("utf-8-sig") or "[]")
    except ValueError:
        raise PcError("Das Startmenü ließ sich nicht lesen.") from None
    entries: list[StartEntry] = []
    for item in cast(list[object], items) if isinstance(items, list) else []:
        if not isinstance(item, dict):
            continue
        data = cast(dict[str, object], item)
        name, target, resolved = data.get("n"), data.get("p"), data.get("t")
        if isinstance(name, str) and isinstance(target, str) and name and target:
            entries.append(StartEntry(name, target, resolved if isinstance(resolved, str) else ""))
    return entries


class OsAdapter(Protocol):
    def start_menu(self) -> list[StartEntry]:
        """Liest das Startmenü (alle Benutzer und der eigene) und die Store-Apps, jedes Mal neu."""
        ...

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
        """Lautstärke-Tasten drücken (je Schritt 2 % unter Windows); "stumm" schaltet um, "an" und
        "aus" setzen den Ton fest."""
        ...

    def set_volume_percent(self, percent: int) -> None:
        """Hauptlautstärke genau setzen (0 bis 100), hebt Stummschaltung auf."""
        ...

    def media(self, action: Media) -> None:
        """Medientaste drücken (Wiedergabe/Pause, weiter, zurück, stopp): wirkt auf den Player,
        der gerade Medientasten hört (Spotify, Browser, VLC). Start/Pause ist ein Umschalter."""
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

    def set_wake(self, when: datetime) -> None:
        """Legt die Weckaufgabe an (ersetzt eine alte). Sie weckt den PC aus dem Energiesparen
        und löscht sich beim Ausführen selbst."""
        ...

    def cancel_wake(self) -> bool:
        """Löscht die Weckaufgabe. False, wenn keine da war."""
        ...


class Unsupported:
    """Für Linux (und am Mac alles außer Apps öffnen): sagt ehrlich, dass es nur unter Windows
    geht."""

    def _no(self) -> PcError:
        return PcError("Das geht nur auf dem Windows-PC.")

    def start_menu(self) -> list[StartEntry]:
        raise self._no()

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

    def set_volume_percent(self, percent: int) -> None:
        raise self._no()

    def media(self, action: Media) -> None:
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

    def set_wake(self, when: datetime) -> None:
        raise self._no()

    def cancel_wake(self) -> bool:
        raise self._no()


def default_adapter() -> OsAdapter:
    import sys

    if sys.platform == "win32":
        from mcp_servers.pc.windows import WindowsAdapter

        return WindowsAdapter()
    if sys.platform == "darwin":
        from mcp_servers.pc.mac import MacAdapter

        return MacAdapter()
    return Unsupported()
