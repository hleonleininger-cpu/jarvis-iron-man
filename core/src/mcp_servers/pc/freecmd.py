"""Freie Befehle am Mac mit Erlaubnis (M15.5, ADR-029).

Für alles, wofür es kein festes Werkzeug gibt: ein frei geschriebener Shell-Befehl. Der Core holt
vorher die Rückfrage (Klasse IRREVERSIBLE) mit der Vorschau aus diesem Modul: Erklärung zuerst,
darunter der vollständige Befehl. Der Sperrfilter hier prüft den Befehl selbst, nie das Modell,
und gilt auch nach einem Ja. Er ist keine Sandbox: ein erlaubter Befehl kann ein Skript starten,
das mehr tut (ADR-029, Folgen).

Ins Audit gehört nur der Werkzeugname; Befehl und Ausgabe stehen dort nie."""

import re
import subprocess
import sys
import unicodedata
from collections.abc import Callable

MAX_COMMAND_CHARS = 1000
MAX_EXPLANATION_CHARS = 300
MAX_OUTPUT_CHARS = 1500
TIMEOUT_SECONDS = 60
SHELL = "/bin/zsh"
# > verweigert vorhandene Dateien, >> darf weiter neue anlegen
NO_OVERWRITE = ("-o", "noclobber", "-o", "appendcreate")

type Runner = Callable[[list[str]], tuple[int, str]]

# (Muster, Grund). Geprüft auf dem Befehl in Kleinschreibung, einmal im Original und einmal ohne
# Anführungszeichen und Rückstriche (damit `r\m` oder `"su"do` nicht durchrutschen).
_RULES: tuple[tuple[str, str], ...] = (
    # Kaufen und Bezahlen macht Master selbst.
    (
        r"paypal|stripe|klarna|bezahl|kaufen|purchase|checkout|bestell|apple\s*pay|amazon",
        "Kaufen und Bezahlen macht Master selbst.",
    ),
    # Passwörter, Schlüssel, Tokens.
    (
        r"keychain|schluesselbund|schlüsselbund|password|passwort|passwd|token|secret|credential"
        r"|api[_-]?key|id_rsa|id_ed25519|\.ssh|\.aws|\.gnupg|\.netrc|\.env\b|jarvis\.toml"
        r"|printenv|\benv\b|\bsecurity\b",
        "Passwörter, Schlüssel und Tokens fasst JARVIS nie an.",
    ),
    # Administratorrechte.
    (
        r"\bsudo\b|\bdoas\b|\bsu\b|administrator privileges|with administrator",
        "Administratorrechte (sudo) gibt es für freie Befehle nie.",
    ),
    # Sicherheits- und Datenschutzeinstellungen.
    (
        r"\bspctl\b|\bcsrutil\b|socketfilterfw|\btccutil\b|\bpfctl\b|\bdscl\b|\bsysadminctl\b"
        r"|\bfdesetup\b|\bsystemsetup\b|\bprofiles\b|com\.apple\.(alf|security|tcc)|\bgatekeeper\b",
        "Sicherheits- und Datenschutzeinstellungen ändert JARVIS nicht.",
    ),
    # Löschen ohne Papierkorb, Formatieren, Datenträger.
    (
        r"\brm\b|\brmdir\b|\bunlink\b|\bshred\b|\bsrm\b|-delete\b|\bdiskutil\b|\bnewfs|\bmkfs"
        r"|\bdd\b|\bfdisk\b|\bhdiutil\s+(erase|secure)|\btrash\s+-",
        "Löschen ohne Papierkorb und Formatieren macht JARVIS nicht. Dateien in den Papierkorb "
        "legen geht mit einem eigenen Werkzeug.",
    ),
    # Umwege zum Löschen: Skriptsprachen mit Code in der Zeile, Papierkorb leeren, Ziel /dev.
    (
        r"\b(python\d*|perl|ruby|node|php)\s+-[a-z]*[ce]\b|shutil|rmtree|os\.remove"
        r"|os\.system|subprocess|empty\s+(the\s+)?trash|\bmv\b[^|;&]*\s/dev/"
        r"|/(s?bin)/\S*[?*\[]|/usr/(s?bin)/\S*[?*\[]",
        "Skripte mit Code in der Zeile, Papierkorb leeren und Platzhalter in Programmpfaden "
        "sind gesperrt.",
    ),
    # Dauerhaft Code einschleusen oder Befehle verschleiern.
    (
        r"\blaunchctl\b|\bcrontab\b|\bat\s+-|\beval\b|base64\s+(-d|--decode|-D)|\|\s*(ba|z|k)?sh\b"
        r"|\bsource\s+/dev|<\(\s*(curl|wget)",
        "Dauerhafte Dienste und verschleierte Befehle sind gesperrt.",
    ),
    # Dasselbe über Umwege: eine zweite Shell, ein Interpreter hinter |, ein Befehlsname, der erst
    # beim Ausführen entsteht ($a$b, r$@m, $(...), `...`), Startdateien der Shell.
    (
        r"\|\s*(exec\s+|command\s+|nohup\s+|env\s+)?(\S*/)?((ba|z|k|da|c|tc)?sh|python[\d.]*|perl|ruby"
        r"|node|php|osascript|xargs\s+(-\S+\s+)*(\S*/)?(ba|z|k|da)?sh)\b"
        r"|\b(ba|z|k|da|c|tc)?sh\s+(-\w*[cs]\b|<)|(^|[;|&({\n])\s*[\"']?[\w./~-]*[$`]"
        r"|\.(zshrc|zprofile|zshenv|zlogin|profile|bash\w*|gitconfig)\b|launch(agents|daemons)",
        "Dauerhafte Dienste und verschleierte Befehle sind gesperrt.",
    ),
    # Leeren und Überschreiben ist auch Löschen. Ein einfaches > verweigert die Shell selbst
    # (noclobber), wenn es die Datei schon gibt.
    (
        r"\btruncate\b|>\s*[|!]|clobber|\bset\s+\+|\bcp\b[^|;&\n]*\s/dev/|\btee\b(?!\s+-a\b)"
        r"|\bgit\b[^|;&\n]*\s(clean\b|reset\b.*--hard|push\b.*(--force|\s-f\b))",
        "Dateien leeren oder überschreiben macht JARVIS nicht.",
    ),
    (
        r"\bosascript\b[\s\S]*(\bdelete\b|\bsend\b|keystroke|key code|shut\s*down|\brestart\b"
        r"|log\s*out|\s-l\b)",
        "Löschen, Senden, Tippen und Ausschalten gehen nicht über AppleScript.",
    ),
    (
        r"\b(scp|sftp|ftp|ssh|nc|ncat|netcat|telnet|socat)\b|\brsync\b[^|;&\n]*\s\S+:|--post-(file|data)"
        r"|--(upload-file|form|data|json|url-query)",
        "Dateien an andere Rechner schicken geht nicht über freie Befehle.",
    ),
    (
        r"\b(shutdown|reboot|halt|killall|pkill|kill)\b",
        "Herunterfahren und Programme beenden gehen mit eigenen Werkzeugen und Rückfrage.",
    ),
    (
        r"\.jarvis\b|library/([^\s/]*[*?\[]|messages|mail\b|safari|cookies|calendars"
        r"|group containers|containers|accounts)|/(chrome|firefox|brave\S*|edge)/"
        r"|_history\b|\bhistory\b|\bpbpaste\b"
        r"|(^|[;|&\n])\s*(set|export|typeset|declare)\s*($|[;|&\n])",
        "Mails, Nachrichten, Browserdaten, die Zwischenablage und JARVIS' eigene Daten lesen freie "
        "Befehle nie.",
    ),
    # ~/.jarv*/ meint denselben Ordner wie der gesperrte Name
    (r"(?:^|[\s/])\.[\w-]*[*?\[]", "Platzhalter in versteckten Ordnern sind gesperrt."),
    (r"\bxattr\b", "Sicherheits- und Datenschutzeinstellungen ändert JARVIS nicht."),
)
# curl unterscheidet -f (Fehler melden) von -F (Datei schicken): im Original geprüft.
_UPLOAD = re.compile(r"\bcurl\b[^|;&\n]*\s-[a-zA-Z]*[TFd]")
_COMPILED = tuple((re.compile(pattern), reason) for pattern, reason in _RULES)
_QUOTES = re.compile(r"[\\'\"`]")


def _unreadable(command: str) -> str | None:
    if not command.strip():
        return "Der Befehl ist leer."
    if len(command) > MAX_COMMAND_CHARS:
        return f"Der Befehl ist zu lang (höchstens {MAX_COMMAND_CHARS} Zeichen)."
    # Unsichtbares und Steuerzeichen (auch umgekehrte Schreibrichtung): sonst zeigt die Rückfrage
    # etwas anderes, als läuft.
    for char in command.replace("\r\n", "\n"):
        if char not in "\n\t" and unicodedata.category(char) in {"Cc", "Cf", "Cs", "Zl", "Zp"}:
            return "Der Befehl enthält ungültige Zeichen."
    return None


def check(command: str) -> str | None:
    """Grund, warum der Befehl nie läuft, oder None."""
    reason = _unreadable(command)
    if reason is not None:
        return reason
    if _UPLOAD.search(_QUOTES.sub("", command)):
        return "Dateien an andere Rechner schicken geht nicht über freie Befehle."
    low = command.casefold()
    for text in (low, _QUOTES.sub("", low)):
        for pattern, reason in _COMPILED:
            if pattern.search(text):
                return reason
    return None


def preview(command: str, explanation: str) -> str:
    """Text für die Rückfrage: Erklärung zuerst, der Befehl vollständig darunter."""
    words = " ".join(explanation.split())[:MAX_EXPLANATION_CHARS] or "(keine Erklärung genannt)"
    return f"{words}\nBefehl: {command.strip()}"


def _run(args: list[str]) -> tuple[int, str]:
    try:
        done = subprocess.run(  # noqa: S603
            args, capture_output=True, text=True, timeout=TIMEOUT_SECONDS, check=False
        )
    except subprocess.TimeoutExpired:
        return 124, f"Abgebrochen nach {TIMEOUT_SECONDS} Sekunden."
    except OSError:
        return 127, "Die Shell ließ sich nicht starten."
    return done.returncode, (done.stdout + done.stderr)


def execute(command: str, runner: Runner = _run) -> dict[str, object]:
    """Führt den Befehl aus, wenn der Sperrfilter ihn zulässt. Nur am Mac."""
    reason = check(command)
    if reason is not None:
        return {"ok": False, "fehler": reason, "grund": "blocked"}
    if runner is _run and sys.platform != "darwin":
        return {"ok": False, "fehler": "Freie Befehle gehen nur am Mac.", "grund": "not_supported"}
    code, output = runner([SHELL, *NO_OVERWRITE, "-c", command])
    text = output.strip()
    clipped = len(text) > MAX_OUTPUT_CHARS
    return {
        "ok": code == 0,
        "ausgabe": text[:MAX_OUTPUT_CHARS],
        "gekuerzt": clipped,
        "exitcode": code,
        "privat": True,  # wie unter Windows: nie an ein Cloud-Modell
        **({} if code == 0 else {"fehler": "Der Befehl meldete einen Fehler.", "grund": "failed"}),
    }


# ------------------------------------------------------------ Windows (M17.18, ADR-029)
# Strenger als am Mac: PowerShell lässt sich leicht verschleiern, deshalb sind auch Aufrufzeichen,
# Methodenaufrufe und Typzugriffe gesperrt. Der Filter ist keine Sandbox; die Rückfrage mit dem
# vollständigen Befehl bleibt die eigentliche Sicherung.
POWERSHELL = "powershell.exe"
_UTF8 = "[Console]::OutputEncoding=[Text.Encoding]::UTF8; "
_NO_WINDOW = 0x08000000  # CREATE_NO_WINDOW

_WINDOWS_RULES: tuple[tuple[str, str], ...] = (
    (
        r"`|&|\$\(|::|\.\w+\s*\(|\binvoke\b|invoke-|\biex\b|\bicm\b|encodedcommand|\s-e(nc|c)?\s"
        r"|frombase64|scriptblock|add-type|\[char|\breflection\b|^\s*\.\s|[;|]\s*\.\s"
        # "gci | % Delete" ruft die Methode auch ohne Klammern auf; "$_.X = ..." ändert die Datei
        r"|(?:%|\bforeach(?:-object)?)\s+[^\s{(]|\$_[\w.]*\s*[-+*/%]?=",
        "Verschleierte oder zusammengesetzte Aufrufe sind gesperrt.",
    ),
    (
        r"\bremove-|\bclear-|\b(rm|del|erase|rmdir|rd|ri|rp|clc|cli|clp|clv)\b"
        r"|(?<!-)\bformat\b(?!-(table|list|wide))|\bdiskpart\b|\bcipher\b|\bsdelete\b"
        r"|-delete\b|\brobocopy\b.*/(mir|purge)",
        "Löschen und Formatieren macht JARVIS nicht.",
    ),
    (
        r">|\bset-(content|item|itemproperty)|\badd-content|\bout-file|\btee\b|tee-object|\bsc\b"
        r"|\b(new|rename|move|copy)-item\b|\b(move|copy|ren|mv|cp|mi|cpi|rni|ni)\s|-force\b"
        r"|export-",
        "Dateien schreiben, verschieben oder überschreiben geht nicht über freie Befehle.",
    ),
    (
        r"runas|\bsudo\b|\bgsudo\b|executionpolicy|mppreference|defender|advfirewall|firewall"
        r"|bcdedit|\breg(\.exe)?\s|hklm|hkcu|\bregistry\b|\bnet\s+(user|localgroup)|localuser"
        r"|localgroup|\btakeown\b|\bicacls\b|set-acl",
        "Rechte, Sicherheit und Registry ändert JARVIS nicht.",
    ),
    (
        r"schtasks|scheduledtask|new-service|set-service|start-service|stop-service|startup"
        r"|\bwmic\b|win32_process|\bmshta\b|rundll32|regsvr32|wscript|cscript|\bcmd\b|\bbash\b"
        r"|\bwsl\b|powershell|\bpwsh\b|start-job|start-process|\bsaps\b|\bstart\s",
        "Dauerhafte Aufgaben, Dienste und das Starten weiterer Programme sind gesperrt.",
    ),
    (
        r"\\\\|(?:^|[\s\"'(=,])//|invoke-webrequest|invoke-restmethod|\b(iwr|irm|curl|wget|ftp|tftp|scp|ssh)\b"
        r"|bitsadmin|certutil|bitstransfer|webclient|-outfile|-computername|pssession"
        r"|\bwinget\s+(install|uninstall|upgrade)|\bpip\s+install|\bnpm\s+(i|install)\b",
        "Herunterladen, installieren und auf andere Rechner zugreifen geht nicht.",
    ),
    (
        r"paypal|stripe|klarna|bezahl|kaufen|purchase|checkout|bestell|amazon",
        "Kaufen und Bezahlen macht Master selbst.",
    ),
    (
        r"cmdkey|vaultcmd|credential|password|passwort|passwd|token|secret|api[_-]?key|id_rsa"
        r"|id_ed25519|\.ssh|\.aws|\.gnupg|\.netrc|\.env\b|jarvis\.toml|\benv:|\$env:|securestring"
        r"|protecteddata|get-clipboard|\bgcb\b",
        "Passwörter, Schlüssel, Tokens und die Zwischenablage fasst JARVIS nie an.",
    ),
    (
        r"(?:^|[\s\\/])\.[\w-]*[*?\[]|[*?\]]\.?(?:jarv|ssh|aws|gnupg|env|netrc)",
        "Platzhalter in versteckten Ordnern sind gesperrt.",
    ),
    (
        r"stop-computer|restart-computer|\bshutdown\b|\blogoff\b|stop-process|\bkill\b|\bspps\b"
        r"|taskkill|\btskill\b",
        "Herunterfahren und Programme beenden gehen mit eigenen Werkzeugen und Rückfrage.",
    ),
)
_WINDOWS_COMPILED = tuple((re.compile(pattern), reason) for pattern, reason in _WINDOWS_RULES)

# Die eigentliche Grenze: an jeder Befehlsstelle (Anfang, nach ; | { ( und Zeilenwechsel) darf
# nur ein bekannter, lesender Befehl stehen. Alles andere läuft nie, auch keine Programme per Pfad.
_COMMAND_POSITION = re.compile(r"(?:^|[;|{(\n])\s*([^\s;|{}()]+)")
_READING_TEXT = (
    "compare-object convertfrom-json convertto-csv convertto-json foreach-object format-list "
    "format-table format-wide group-object join-path measure-object out-string resolve-dnsname "
    "resolve-path select-object select-string sort-object split-path test-connection test-path "
    "where-object write-output cat dir echo fl foreach ft fw gc gci gcm gl gm gps gsv ls measure "
    "ps pwd select sort type where hostname ipconfig nslookup ping systeminfo tasklist tracert "
    "whoami winget % ?"
)
_READING = frozenset(_READING_TEXT.split())
_SECRET_FOLDER = ".jarvis"


def _only_reading(text: str) -> str | None:
    if _SECRET_FOLDER in text:
        return "Den Ordner mit JARVIS' eigenen Daten lesen freie Befehle nie."
    for name in _COMMAND_POSITION.findall(text):
        if name in _READING or name.startswith(("get-", "$_")):
            continue
        return "Freie Befehle dürfen nur lesen; dieser Befehl steht nicht auf der Liste."
    if re.search(r"\bwinget\s+(?!list\b|search\b|show\b)", text):
        return "Von winget gehen nur list, search und show."
    return None


def check_windows(command: str) -> str | None:
    """Grund, warum der PowerShell-Befehl nie läuft, oder None."""
    reason = _unreadable(command)
    if reason is not None:
        return reason
    low = command.casefold()
    for text in (low, low.replace('"', "").replace("'", "")):
        for pattern, reason in _WINDOWS_COMPILED:
            if pattern.search(text):
                return reason
    return _only_reading(low)


def _run_windows(args: list[str]) -> tuple[int, str]:
    try:
        done = subprocess.run(  # noqa: S603
            args,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=TIMEOUT_SECONDS,
            check=False,
            creationflags=_NO_WINDOW if sys.platform == "win32" else 0,
        )
    except subprocess.TimeoutExpired:
        return 124, f"Abgebrochen nach {TIMEOUT_SECONDS} Sekunden."
    except OSError:
        return 127, "PowerShell ließ sich nicht starten."
    return done.returncode, (done.stdout + done.stderr)


def execute_windows(command: str, runner: Runner = _run_windows) -> dict[str, object]:
    """Führt den Befehl aus, wenn der Sperrfilter ihn zulässt. Nur unter Windows."""
    reason = check_windows(command)
    if reason is not None:
        return {"ok": False, "fehler": reason, "grund": "blocked"}
    if runner is _run_windows and sys.platform != "win32":
        return {"ok": False, "fehler": "Das geht nur am Windows-PC.", "grund": "not_supported"}
    code, output = runner(
        [POWERSHELL, "-NoProfile", "-NonInteractive", "-Command", _UTF8 + command]
    )
    text = output.strip()
    return {
        "ok": code == 0,
        "ausgabe": text[:MAX_OUTPUT_CHARS],
        "gekuerzt": len(text) > MAX_OUTPUT_CHARS,
        "exitcode": code,
        "privat": True,  # Ausgaben können Persönliches enthalten: nie an ein Cloud-Modell
        **({} if code == 0 else {"fehler": "Der Befehl meldete einen Fehler.", "grund": "failed"}),
    }
