"""macOS-Teil des Servers `pc` (M4, M15.4): Apps finden, öffnen und schließen, Fenster anordnen,
Lautstärke, Wiedergabe, Zwischenablage, Sperren und Ruhezustand. `open` holt die App nach vorne;
läuft sie schon, wird nur ihr Fenster aktiviert. Herunterfahren, Neustart, Helligkeit und Wecken
gehen am Mac nicht und sagen das ehrlich.

Alle Befehle laufen ohne Shell als Argumentliste (`osascript`, `pmset`, `pbcopy`, `killall`);
Namen kommen als Argument in ein festes Skript, nie in dessen Text. Fensterbefehle brauchen die
Bedienungshilfen-Freigabe für das Programm, das JARVIS startet."""

import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path

from mcp_servers.pc.adapter import Media, PcError, Position, Power, StartEntry, Unsupported, Volume

FOLDERS = (
    Path("/Applications"),
    Path("/Applications/Utilities"),
    Path.home() / "Applications",
    Path("/System/Applications"),
    Path("/System/Applications/Utilities"),
)
# Führen Befehle oder Skripte aus: nie anbieten.
HIDDEN = frozenset({"terminal", "iterm", "iterm2", "script editor", "warp", "ghostty"})
# Deutsche Namen der Apps, die macOS nur unter englischem Dateinamen führt.
GERMAN = {
    "Calculator": ("Rechner", "Taschenrechner"),
    "Calendar": ("Kalender",),
    "Notes": ("Notizen",),
    "System Settings": ("Einstellungen", "Systemeinstellungen"),
    "Maps": ("Karten",),
    "Photos": ("Fotos",),
    "Music": ("Musik",),
    "Reminders": ("Erinnerungen",),
    "Messages": ("Nachrichten",),
    "Preview": ("Vorschau",),
    "Weather": ("Wetter",),
    "Clock": ("Uhr",),
    "Shortcuts": ("Kurzbefehle",),
    "Books": ("Bücher",),
    "Contacts": ("Kontakte",),
    "Phone": ("Telefon",),
    "Mail": ("E-Mail",),
}


# Programme, die JARVIS nie beenden darf: das System selbst und die eigene Bedienoberfläche.
_MINIMIZED = (
    'tell application "System Events" to set value of attribute "AXMinimized" of window 1 '
    "of (first process whose frontmost is true) to "
)
PROTECTED = frozenset({"finder", "loginwindow", "systemuiserver", "dock", "jarvis hud", "jarvis"})
MEDIA_PLAYERS = ("Spotify", "Music")
MEDIA_COMMANDS: dict[str, str] = {
    "start_pause": "playpause",
    "weiter": "next track",
    "zurueck": "previous track",
    "stopp": "pause",
}
VOLUME_STEP = 6  # Prozentpunkte je Schritt (Skala 0 bis 100)
LOCK_SESSION = Path(
    "/System/Library/CoreServices/Menu Extras/User.menu/Contents/Resources/CGSession"
)

# Alle Bildschirme als "x y breite höhe", oben links gezählt wie bei System Events.
SCREENS_SCRIPT = (
    "ObjC.import('AppKit'); const s=$.NSScreen.screens; "
    "const h=s.objectAtIndex(0).frame.size.height; const out=[]; "
    "for (let i=0;i<s.count;i++){const f=s.objectAtIndex(i).visibleFrame; "
    "out.push([f.origin.x, h-f.origin.y-f.size.height, f.size.width, f.size.height].join(' '))} "
    "out.join(';')"
)
# Wartet bis zu 5 s, bis genau die geöffnete App vorne ist: nie ein anderes Fenster verschieben.
PLACE_SCRIPT = """
repeat 25 times
tell application "System Events"
set frontApp to first application process whose frontmost is true
set fileName to name of (application file of frontApp)
if fileName is (item 1 of argv) and (count of windows of frontApp) > 0 then
set position of window 1 of frontApp to {(item 2 of argv) as integer, (item 3 of argv) as integer}
set size of window 1 of frontApp to {(item 4 of argv) as integer, (item 5 of argv) as integer}
return "ok"
end if
end tell
delay 0.2
end repeat
return "nicht da"
"""

type Runner = Callable[[list[str], str | None], str]


def run_command(args: list[str], stdin: str | None = None) -> str:
    """Führt einen Befehl ohne Shell aus; Fehler werden zu PcError ohne Ausgabeinhalte."""
    try:
        done = subprocess.run(  # noqa: S603
            args, input=stdin, capture_output=True, text=True, timeout=15, check=True
        )
    except (OSError, subprocess.SubprocessError):
        raise PcError(
            "Der Mac-Befehl ist fehlgeschlagen (Freigabe fehlt oder App nicht bereit)."
        ) from None
    return done.stdout.strip()


def _script(runner: Runner, body: str, *args: str) -> str:
    """AppleScript mit festem Text; Werte kommen als `item n of argv`, nie im Skripttext."""
    lines = ["on run argv", *body.strip().splitlines(), "end run"]
    command = ["/usr/bin/osascript"]
    for line in lines:
        command += ["-e", line]
    # "--": negative Werte (leiser = -6) liest osascript sonst als Option.
    return runner([*command, "--", *args], None)


class MacAdapter(Unsupported):
    def __init__(self, folders: Sequence[Path] = FOLDERS, runner: Runner = run_command) -> None:
        self._folders = folders
        self._run = runner

    def _no(self) -> PcError:
        return PcError("Das geht am Mac nicht.")

    def start_menu(self) -> list[StartEntry]:
        entries: list[StartEntry] = []
        for folder in self._folders:
            for app in sorted(folder.glob("*.app")):
                if app.stem.casefold() in HIDDEN:
                    continue
                names = [app.stem, *GERMAN.get(app.stem, ())]
                entries.extend(StartEntry(name, str(app), str(app)) for name in names)
        return entries

    def launch(self, target: str) -> None:
        try:  # ein Argument, keine Shell: Pfad einer .app oder Adresse aus der Liste
            subprocess.run(["/usr/bin/open", target], check=True, timeout=15, capture_output=True)  # noqa: S603
        except (OSError, subprocess.SubprocessError):
            raise PcError("Die App ließ sich nicht öffnen.") from None

    def place_beside(self, target: str) -> None:
        """Die gerade geöffnete App neben das Gehirn legen: auf den zweiten Bildschirm, sonst in
        die rechte Hälfte. Braucht am Mac die Freigabe unter Bedienungshilfen."""
        app = Path(target).name
        if not target.endswith(".app") or Path(target).stem.casefold() in PROTECTED:
            return
        screens = self._run(["/usr/bin/osascript", "-l", "JavaScript", "-e", SCREENS_SCRIPT], None)
        frames = [[int(float(n)) for n in part.split()] for part in screens.split(";") if part]
        if not frames or any(len(frame) != 4 for frame in frames):
            raise PcError("Die Bildschirmgröße ließ sich nicht lesen.")
        x, y, width, height = frames[-1]
        if len(frames) == 1:
            x, width = x + width // 2, width - width // 2
        if _script(self._run, PLACE_SCRIPT, app, str(x), str(y), str(width), str(height)) != "ok":
            raise PcError("Das Fenster ließ sich nicht verschieben.")

    def running(self, exe: str) -> int:
        out = _script(
            self._run,
            'tell application "System Events" to '
            "return count (every process whose name is item 1 of argv)",
            exe,
        )
        return int(out) if out.isdigit() else 0

    def close(self, exe: str) -> int:
        if exe.casefold() in PROTECTED:
            raise PcError("Diese App beendet JARVIS nicht (System oder eigene Oberfläche).")
        count = self.running(exe)
        if count:
            _script(self._run, "tell application (item 1 of argv) to quit", exe)
        return count

    def kill(self, exe: str) -> int:
        if exe.casefold() in PROTECTED:
            raise PcError("Diese App beendet JARVIS nicht (System oder eigene Oberfläche).")
        count = self.running(exe)
        if count:
            self._run(["/usr/bin/killall", exe], None)
        return count

    def arrange(self, position: Position) -> None:
        if position == "minimieren":
            _script(self._run, _MINIMIZED + "true")
            return
        if position == "wiederherstellen":
            _script(self._run, _MINIMIZED + "false")
            return
        # maximieren/links/rechts: Fenster auf die Fläche des Hauptbildschirms setzen
        area = {"maximieren": (0, 1), "links": (0, 0.5), "rechts": (0.5, 1)}[position]
        out = _script(self._run, 'tell application "Finder" to return bounds of window of desktop')
        parts = [p.strip() for p in out.split(",")]
        if len(parts) != 4 or not all(p.lstrip("-").isdigit() for p in parts):
            raise PcError("Die Bildschirmgröße ließ sich nicht lesen.")
        width, height = int(parts[2]), int(parts[3])
        left, right = int(width * area[0]), int(width * area[1])
        _script(
            self._run,
            '''tell application "System Events" to tell (first process whose frontmost is true)
set position of window 1 to {(item 1 of argv as integer), 25}
set size of window 1 to {(item 2 of argv as integer), (item 3 of argv as integer) - 25}
end tell''',
            str(left), str(right - left), str(height),
        )  # fmt: skip

    def volume(self, action: Volume, steps: int) -> None:
        if action == "stumm":
            _script(
                self._run, "set volume output muted (not (output muted of (get volume settings)))"
            )
            return
        if action in ("an", "aus"):
            muted = "true" if action == "aus" else "false"
            _script(self._run, f"set volume output muted {muted}")
            return
        delta = VOLUME_STEP * max(steps, 1) * (1 if action == "lauter" else -1)
        _script(
            self._run,
            "set level to (output volume of (get volume settings)) + (item 1 of argv as integer)\n"
            "if level > 100 then set level to 100\n"
            "if level < 0 then set level to 0\n"
            "set volume output volume level",
            str(delta),
        )

    def set_volume_percent(self, percent: int) -> None:
        _script(
            self._run,
            "set volume output muted false\nset volume output volume (item 1 of argv as integer)",
            str(max(0, min(100, percent))),
        )

    def media(self, action: Media) -> None:
        if action not in MEDIA_COMMANDS:  # "video_stopp"/"video_weiter": bisher nur Windows
            raise PcError("Das Video im Browser kann ich am Mac noch nicht steuern.")
        for player in MEDIA_PLAYERS:
            if self.running(player):
                _script(
                    self._run,
                    f"tell application (item 1 of argv) to {MEDIA_COMMANDS[action]}",
                    player,
                )
                return
        raise PcError("Weder Spotify noch Musik läuft. Starte zuerst einen Player.")

    def notify(self, text: str) -> None:
        """Eine Mitteilung nur zur Anzeige; der Text kommt als Argument, nie ins Skript."""
        _script(self._run, 'display notification (item 1 of argv) with title "JARVIS"', text)

    def set_clipboard(self, text: str) -> None:
        self._run(["/usr/bin/pbcopy"], text)

    def lock(self) -> None:
        if LOCK_SESSION.exists():
            self._run([str(LOCK_SESSION), "-suspend"], None)
        else:
            self._run(["/usr/bin/pmset", "displaysleepnow"], None)

    def power(self, action: Power, seconds: int) -> None:
        if action != "ruhezustand":
            raise PcError("Herunterfahren und Neustart macht JARVIS am Mac nicht; bitte selbst.")
        self._run(["/usr/bin/pmset", "sleepnow"], None)
