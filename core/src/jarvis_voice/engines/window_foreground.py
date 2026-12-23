# pyright: basic, reportMissingImports=false, reportMissingModuleSource=false
"""Aktives Fenster: das Diktat endet, wenn es wechselt. Windows: Fenster-Kennung (ctypes).
macOS: das vorderste Programm (AppKit, kommt mit pynput). Sonst unbekannt (None)."""

import sys

from jarvis_voice.engines import need


class ForegroundWatcher:
    def __init__(self) -> None:
        # Ohne AppKit ließe sich ein Wechsel auf dem Mac nicht erkennen: dann kein Diktat.
        self._appkit = (
            need("AppKit", "aktives Programm (macOS)") if sys.platform == "darwin" else None
        )

    def current(self) -> object | None:
        if sys.platform == "win32":
            import ctypes

            return int(ctypes.windll.user32.GetForegroundWindow())  # type: ignore[attr-defined]
        if self._appkit is not None:
            app = self._appkit.NSWorkspace.sharedWorkspace().frontmostApplication()
            return int(app.processIdentifier()) if app is not None else None
        return None  # unbekannt: dann gibt es keinen erkennbaren Wechsel
