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
from collections.abc import Callable

MAX_COMMAND_CHARS = 1000
MAX_EXPLANATION_CHARS = 300
MAX_OUTPUT_CHARS = 1500
TIMEOUT_SECONDS = 60
SHELL = "/bin/zsh"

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
)
_COMPILED = tuple((re.compile(pattern), reason) for pattern, reason in _RULES)
_QUOTES = re.compile(r"[\\'\"`]")


def check(command: str) -> str | None:
    """Grund, warum der Befehl nie läuft, oder None."""
    if not command.strip():
        return "Der Befehl ist leer."
    if len(command) > MAX_COMMAND_CHARS:
        return f"Der Befehl ist zu lang (höchstens {MAX_COMMAND_CHARS} Zeichen)."
    if "\x00" in command:
        return "Der Befehl enthält ungültige Zeichen."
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
    code, output = runner([SHELL, "-c", command])
    text = output.strip()
    clipped = len(text) > MAX_OUTPUT_CHARS
    return {
        "ok": code == 0,
        "ausgabe": text[:MAX_OUTPUT_CHARS],
        "gekuerzt": clipped,
        "exitcode": code,
        **({} if code == 0 else {"fehler": "Der Befehl meldete einen Fehler.", "grund": "failed"}),
    }
