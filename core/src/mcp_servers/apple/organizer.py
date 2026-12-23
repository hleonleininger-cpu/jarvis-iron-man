"""Erinnerungen und Kontakte über `osascript`: feste Skripte, die nur lesen.

Gleiches Muster wie `notes`: Suchwörter nur als Argument, Fehler ohne Ausgaben."""

from mcp_servers.apple import notes

# Offene Erinnerungen je Liste. Namen und Termine werden am Stück geholt, einzeln ist
# die App sehr langsam.
REMINDERS_SCRIPT = """
on pad(n)
    return text -2 thru -1 of ("0" & (n as integer))
end pad
on stamp(moment)
    if moment is missing value then return ""
    set dayText to ((year of moment) as text) & "-" & my pad(month of moment) & "-" & ¬
        my pad(day of moment)
    return dayText & " " & my pad(hours of moment) & ":" & my pad(minutes of moment)
end stamp
on run argv
    set wanted to item 1 of argv
    set maxCount to (item 2 of argv) as integer
    set out to ""
    set total to 0
    tell application "Reminders"
        repeat with theList in every list
            set listName to name of theList
            if wanted is "" or listName is wanted then
                set titles to name of (reminders of theList whose completed is false)
                set dueDates to due date of (reminders of theList whose completed is false)
                repeat with i from 1 to count of titles
                    if total is maxCount then return out
                    set out to out & (item i of titles) & (character id 31) & ¬
                        my stamp(item i of dueDates) & (character id 31) & listName & ¬
                        (character id 30)
                    set total to total + 1
                end repeat
            end if
        end repeat
    end tell
    return out
end run
"""

CONTACTS_SCRIPT = """
on joined(theValues)
    set previous to AppleScript's text item delimiters
    set AppleScript's text item delimiters to ", "
    set textValue to theValues as text
    set AppleScript's text item delimiters to previous
    return textValue
end joined
on run argv
    set needle to item 1 of argv
    set maxCount to (item 2 of argv) as integer
    set out to ""
    set total to 0
    tell application "Contacts"
        repeat with thePerson in (every person whose name contains needle)
            set phoneValues to value of every phone of thePerson
            set mailValues to value of every email of thePerson
            set out to out & (name of thePerson) & (character id 31) & ¬
                my joined(phoneValues) & (character id 31) & my joined(mailValues) & ¬
                (character id 30)
            set total to total + 1
            if total is maxCount then exit repeat
        end repeat
    end tell
    return out
end run
"""


def _rows(app: str, script: str, *args: str) -> list[list[str]]:
    output = notes.run_command(["/usr/bin/osascript", "-e", script, "--", *args], app=app)
    rows = [chunk.lstrip("\n").split(notes.FIELD) for chunk in output.split(notes.RECORD)]
    return [row for row in rows if len(row) == 3]


def reminders(list_name: str, limit: int) -> list[list[str]]:
    """Je offene Erinnerung: Titel, Fälligkeit (oder leer), Liste."""
    return _rows("Erinnerungen", REMINDERS_SCRIPT, list_name, str(limit))


def contacts(name: str, limit: int) -> list[list[str]]:
    """Je Treffer: Name, Telefonnummern, Mailadressen."""
    return _rows("Kontakte", CONTACTS_SCRIPT, name, str(limit))
