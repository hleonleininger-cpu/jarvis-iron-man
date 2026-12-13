"""Aufnahme eines vorgemachten Ablaufs (M4.14): `python -m mcp_servers.input.record`.

Startet nur der Core, und der nur auf Masters Klick im Tray oder mit Strg+Alt+R (nie das Modell).
Die Windows-Hooks (`hook.py`) sehen jeden Tastendruck; deshalb wertet `FlowRecorder` sie sofort
aus und behält nur, was ein Ablauf braucht:
- Klicks (links, rechts, doppelt) relativ zum Fenster, Mausrad, Sondertasten (Enter, Tab, Esc,
  Pfeile, F-Tasten ...) und Kombinationen mit Strg oder Alt.
- Getippte Buchstaben NIE: eine Folge davon wird ein Platzhalter "[Text]" (Schritt `tippen` ohne
  Text). Strg+Alt+Taste gilt als Tippen (AltGr auf deutschen Tastaturen, z. B. @).
- Nur das erste Fenster zählt; Eingaben in anderen Fenstern, in JARVIS und in gesperrten Fenstern
  werden nicht aufgenommen, nur gezählt. Die Windows-Taste nie.
Ende nach höchstens 2 Minuten, nach 10 Schritten oder wenn der Core die Eingabe (stdin) schließt.
Am Ende steht eine Zeile JSON auf stdout: Name, Schritte, nicht aufgenommene Eingaben; nie Inhalte.
"""

import argparse
import json
import sys
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any

from mcp_servers.input import flows
from mcp_servers.input.adapter import Window
from mcp_servers.input.server import MAX_STEPS, VK, is_blocked

MAX_SECONDS = 120
DOUBLE_SECONDS = 0.5
DOUBLE_PIXELS = 4
CTRL, ALT, SHIFT = VK["strg"], VK["alt"], VK["umschalt"]
MODIFIERS = frozenset({CTRL, ALT, SHIFT, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5, 0x5B, 0x5C})
BACKSPACE = VK["backspace"]
# Strg+Alt+R beendet die Aufnahme, Strg+Alt+N ist der Not-Aus: nie Teil des Ablaufs.
OWN_KEYS = frozenset({VK["r"], VK["n"]})
# Tasten, die als eigener Schritt zählen (keine Buchstaben): Name für die Ablauf-Datei.
SPECIAL = {
    code: name
    for name, code in reversed(VK.items())
    if code not in MODIFIERS and not (0x30 <= code <= 0x5A) and code != VK["leertaste"]
}
LETTERS = {code: name for name, code in reversed(VK.items()) if 0x30 <= code <= 0x5A}


@dataclass
class FlowRecorder:
    window: Window | None = None
    steps: list[dict[str, Any]] = field(default_factory=list[dict[str, Any]])
    skipped: int = 0  # Eingaben außerhalb des Ablauf-Fensters (nur gezählt)
    _last_click: tuple[float, int, int, str] | None = None

    @property
    def full(self) -> bool:
        return len(self.steps) >= MAX_STEPS

    def _accept(self, window: Window) -> bool:
        """Gehört die Eingabe zum Ablauf? Das erste brauchbare Fenster wird das Ablauf-Fenster."""
        if is_blocked(window) or not window.title.strip():
            self.skipped += 1
            return False
        if self.window is None:
            self.window = window
        if window.handle != self.window.handle or self.full:
            self.skipped += 1
            return False
        return True

    def _add(self, step: dict[str, Any]) -> None:
        self.steps.append(step)
        self._last_click = None

    def click(
        self,
        window: Window,
        rect: tuple[int, int, int, int],
        x: int,
        y: int,
        right: bool,
        at: float,
    ) -> None:
        if not self._accept(window):
            return
        rx, ry = x - rect[0], y - rect[1]
        last = self._last_click
        button = "rechts" if right else "links"
        if (
            last is not None
            and not right
            and last[3] == button
            and at - last[0] <= DOUBLE_SECONDS
            and abs(rx - last[1]) <= DOUBLE_PIXELS
            and abs(ry - last[2]) <= DOUBLE_PIXELS
            and self.steps
            and self.steps[-1]["aktion"] == "klick"
        ):
            self.steps[-1]["aktion"] = "doppelklick"
            self._last_click = None
            return
        self._add({"aktion": "rechtsklick" if right else "klick", "x": rx, "y": ry})
        self._last_click = (at, rx, ry, button)

    def wheel(self, window: Window, notches: int) -> None:
        if notches == 0 or not self._accept(window):
            return
        last = self.steps[-1] if self.steps else None
        if (
            last is not None
            and last["aktion"] == "scrollen"
            and (last["menge"] > 0) == (notches > 0)
        ):
            last["menge"] = max(-20, min(20, last["menge"] + notches))
            return
        self._add({"aktion": "scrollen", "menge": max(-20, min(20, notches))})

    def key(self, window: Window, vk: int, ctrl: bool, alt: bool, shift: bool, win: bool) -> None:
        """Eine gedrückte Taste. Der Tastencode bleibt hier; gespeichert wird höchstens sein Name
        als Sondertaste oder Kombination, Buchstaben werden zum Platzhalter."""
        if vk in MODIFIERS or win or (ctrl and alt and vk in OWN_KEYS):
            return  # Umschalt, Strg, Alt allein zählen nicht; die Windows-Taste nie
        if not self._accept(window):
            return
        last = self.steps[-1] if self.steps else None
        typing = last is not None and last["aktion"] == "tippen"
        if vk == BACKSPACE and typing:
            return  # Korrektur beim Tippen: gehört zum Text
        if vk in SPECIAL or ((ctrl != alt) and vk in LETTERS):
            names = [n for n, on in (("strg", ctrl), ("alt", alt and not ctrl)) if on]
            if shift and (names or vk in SPECIAL):
                names.append("umschalt")
            name = SPECIAL.get(vk) or LETTERS[vk]
            self._add({"aktion": "tasten", "tasten": "+".join([*names, name])})
            return
        if not typing:  # Buchstabe, Ziffer, Leertaste, AltGr-Zeichen: nur der Platzhalter
            self._add({"aktion": "tippen", "text": None})


def summary(recorder: FlowRecorder, name: str, path: Path | None) -> dict[str, Any]:
    return {
        "ok": path is not None,
        "name": path.stem if path is not None else name,
        "schritte": len(recorder.steps),
        "nicht_aufgenommen": recorder.skipped,
    }


def finish(recorder: FlowRecorder, folder: Path, name: str, now: datetime) -> dict[str, Any]:
    """Speichert den Ablauf, wenn es Schritte gibt."""
    if recorder.window is None or not recorder.steps:
        return summary(recorder, name, None)
    flow = flows.Flow(
        name=name or flows.default_name(now),
        fenster=recorder.window.title[:120],
        erstellt=now.isoformat(timespec="seconds"),
        schritte=recorder.steps,
    )
    return summary(recorder, name, flows.save(folder, flow))


def main() -> None:
    parser = argparse.ArgumentParser(prog="mcp_servers.input.record")
    parser.add_argument("--ordner", type=Path, default=flows.DEFAULT_FOLDER)
    parser.add_argument("--name", default="")
    parser.add_argument("--sekunden", type=int, default=MAX_SECONDS)
    args = parser.parse_args()
    if sys.platform != "win32":
        print(json.dumps({"ok": False, "fehler": "Das geht nur auf dem Windows-PC."}), flush=True)
        sys.exit(2)
    from mcp_servers.input.hook import record_until_done

    recorder = FlowRecorder()
    record_until_done(recorder, min(max(args.sekunden, 5), MAX_SECONDS))
    result = finish(recorder, args.ordner, args.name, datetime.now())
    print(json.dumps(result, ensure_ascii=False), flush=True)


if __name__ == "__main__":
    main()
