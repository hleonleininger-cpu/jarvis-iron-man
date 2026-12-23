"""Zugriff auf die Notizen-App über `osascript`: feste Skripte, die nur lesen.

Suchwörter kommen als Argument (`item n of argv`), nie in den Skripttext. Gesperrte Notizen
und der Papierkorb werden übersprungen. Fehlertexte enthalten nie Ausgaben des Befehls."""

import subprocess
from dataclasses import dataclass

FIELD = "\x1f"
RECORD = "\x1e"
TIMEOUT_SECONDS = 45.0


def denied(app: str) -> str:
    return (
        f"macOS erlaubt den Zugriff auf {app} nicht. Erlauben unter Systemeinstellungen, "
        "Datenschutz & Sicherheit, Automation."
    )


DENIED = denied("Notizen")


class NotesError(Exception):
    def __init__(self, message: str, reason: str = "os_error") -> None:
        super().__init__(message)
        self.reason = reason


# Gemeinsamer Teil beider Skripte: eine Notiz als Datensatz, gesperrte und gelöschte nie.
_HANDLERS = """
on pad(n)
    return text -2 thru -1 of ("0" & (n as integer))
end pad
on describe(theNote, separator, terminator)
    tell application "Notes"
        if password protected of theNote then return ""
        set folderName to name of container of theNote
        if folderName is in {"Recently Deleted", "Zuletzt gelöscht"} then return ""
        set changed to modification date of theNote
        set stamp to ((year of changed) as text) & "-" & my pad(month of changed) & "-" & ¬
            my pad(day of changed)
        return (id of theNote) & separator & (name of theNote) & separator & stamp & ¬
            separator & (plaintext of theNote) & terminator
    end tell
end describe
"""

SEARCH_SCRIPT = (
    _HANDLERS
    + """
on run argv
    set needle to item 1 of argv
    set maxCount to (item 2 of argv) as integer
    set out to ""
    set found to 0
    tell application "Notes"
        repeat with theNote in (every note whose name contains needle or plaintext contains needle)
            set entry to my describe(contents of theNote, character id 31, character id 30)
            if entry is not "" then
                set out to out & entry
                set found to found + 1
                if found is maxCount then exit repeat
            end if
        end repeat
    end tell
    return out
end run
"""
)

READ_SCRIPT = (
    _HANDLERS
    + """
on run argv
    set wantedId to item 1 of argv
    set wantedTitle to item 2 of argv
    set out to ""
    set found to 0
    tell application "Notes"
        if wantedId is not "" then
            set matches to every note whose id is wantedId
        else
            set matches to every note whose name contains wantedTitle
        end if
        repeat with theNote in matches
            set entry to my describe(contents of theNote, character id 31, character id 30)
            if entry is not "" then
                set out to out & entry
                set found to found + 1
                if found is 10 then exit repeat
            end if
        end repeat
    end tell
    return out
end run
"""
)


@dataclass(frozen=True)
class Note:
    id: str
    title: str
    changed: str
    text: str


def run_command(args: list[str], app: str = "Notizen") -> str:
    """Ohne Shell; Fehler werden zu NotesError ohne Ausgabeinhalte."""
    try:
        done = subprocess.run(  # noqa: S603
            args, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=True
        )
    except subprocess.CalledProcessError as exc:
        if "-1743" in (exc.stderr or ""):  # Automation nicht erlaubt
            raise NotesError(denied(app)) from None
        raise NotesError(f"Die App {app} hat nicht geantwortet.") from None
    except (OSError, subprocess.SubprocessError):
        raise NotesError(f"Die App {app} hat nicht geantwortet.") from None
    return done.stdout


def _run(script: str, *args: str) -> list[Note]:
    output = run_command(["/usr/bin/osascript", "-e", script, "--", *args])
    notes: list[Note] = []
    for chunk in output.split(RECORD):
        parts = chunk.lstrip("\n").split(FIELD)
        if len(parts) == 4:
            notes.append(Note(*parts))
    return notes


def search(words: str, limit: int) -> list[Note]:
    return _run(SEARCH_SCRIPT, words, str(limit))


def read(note_id: str, title: str) -> list[Note]:
    return _run(READ_SCRIPT, note_id, title)
