"""Fehlerlogs auswerten (M13.6): welche Fehlerarten wie oft, und was dagegen hilft.

Gelesen werden nur Zahlen und Namen: Fehlerklassen und Ereignisnamen aus den Server-Logs sowie
Werkzeugname, Status und Anzahl aus dem Audit-Log. Meldungstexte, Argumente und Inhalte werden nie
übernommen, weder in die Auswertung noch in die Vorschläge.
"""

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

# Letzte Zeile eines Tracebacks: nur der Klassenname zählt, nie der Text dahinter.
_TRACEBACK = re.compile(r"^(?:[\w.]+\.)?([A-Z]\w*(?:Error|Exception|Timeout))\b")
_EVENT = re.compile(r"^[a-z][a-z0-9_]{2,59}$")
_KIND = re.compile(r"^[A-Za-z][A-Za-z0-9_]{2,59}$")
_STAMP = re.compile(r'"timestamp": ?"([^"]{10,40})"')
_BAD_LEVELS = {"error", "warning", "critical"}
MAX_LINES = 20_000  # je Logdatei: nur das Ende zählt, und es bleibt schnell

FAILED = {"error", "timeout"}


@dataclass(frozen=True)
class Analysis:
    days: int
    calls: int  # Werkzeugaufrufe im Zeitraum
    by_tool: dict[str, Counter[str]]  # Werkzeug -> Status -> Anzahl
    chat: Counter[str]  # Status der Chat-Zeilen (ohne Werkzeug)
    log_kinds: Counter[tuple[str, str]]  # (Quelle, Art) -> Anzahl


def read_logs(log_dir: Path, since: datetime | None = None) -> Counter[tuple[str, str]]:
    """Fehlerarten je Logdatei (`<server>.log`, Quelle `<server>`): nur Klassen-/Ereignisnamen.
    Mit `since` nur ab dann; Zeilen ohne Zeit (Tracebacks) gehören zur letzten Zeile mit Zeit."""
    kinds: Counter[tuple[str, str]] = Counter()
    if not log_dir.is_dir():
        return kinds
    for file in sorted(log_dir.glob("*.log")):
        try:
            lines = file.read_text(encoding="utf-8", errors="replace").splitlines()[-MAX_LINES:]
        except OSError:
            continue
        recent = True
        for line in lines:
            stamp = _time_of(line) if since is not None else None
            if stamp is not None and since is not None:
                recent = stamp >= since
            if not recent:
                continue
            kind = _kind_of(line.strip())
            if kind:
                kinds[(file.stem, kind)] += 1
    return kinds


def _time_of(line: str) -> datetime | None:
    match = _STAMP.search(line)
    try:
        stamp = datetime.fromisoformat(match.group(1)) if match else None
    except ValueError:
        return None
    return stamp if stamp is not None and stamp.tzinfo is not None else None


def _kind_of(line: str) -> str | None:
    if line.startswith("{"):
        try:
            raw: object = json.loads(line)
        except ValueError:
            return None
        if not isinstance(raw, dict):
            return None
        entry: dict[str, object] = raw  # pyright: ignore[reportUnknownVariableType]
        if str(entry.get("level", "")).lower() not in _BAD_LEVELS:
            return None
        event = str(entry.get("event", ""))
        error = str(entry.get("error", ""))
        name = event if _EVENT.fullmatch(event) else "ereignis"
        return f"{name}:{error}" if _KIND.fullmatch(error) else name
    match = _TRACEBACK.match(line)
    return match.group(1) if match else None


def analyse(
    outcomes: list[tuple[str | None, str, int]], log_kinds: Counter[tuple[str, str]], days: int
) -> Analysis:
    by_tool: dict[str, Counter[str]] = {}
    chat: Counter[str] = Counter()
    calls = 0
    for tool, status, count in outcomes:
        if tool is None:
            chat[status] += count
        else:
            by_tool.setdefault(tool, Counter())[status] += count
            calls += count
    return Analysis(days, calls, by_tool, chat, log_kinds)


# Fehlerart (Teilstring, kleingeschrieben) -> Hinweis
_KIND_HINTS = (
    (("connecterror", "connectionerror", "readtimeout", "connecttimeout", "remoteprotocol"),
     "Verbindung zu Ollama oder einem Dienst fehlgeschlagen: läuft Ollama? `jarvis doctor`."),
    (("modulenotfound", "importerror"),
     "Ein Paket fehlt: im Ordner core `uv sync` ausführen."),
    (("permissionerror",),
     "Zugriff verweigert: Rechte der betroffenen Datei oder des Ordners prüfen."),
    (("operationalerror", "databaseerror"),
     "Datenbank gesperrt oder beschädigt: `jarvis backup pruefen`, ggf. wiederherstellen."),
    (("timeouterror",),
     "Zeitüberschreitung: Modell oder Dienst zu langsam; kleineres Modell oder weniger Werkzeuge."),
)  # fmt: skip


def suggestions(a: Analysis) -> list[str]:
    """Regelbasierte Vorschläge, nur aus Zahlen und Namen."""
    found: list[str] = []
    for tool, counts in sorted(a.by_tool.items()):
        total = sum(counts.values())
        failed = sum(counts[s] for s in FAILED)
        if failed >= 3 and failed / total >= 0.3:
            found.append(
                f"Werkzeug {tool}: {failed} von {total} Aufrufen schlugen fehl. "
                "Log des zugehörigen Servers unter data/logs prüfen, dann `jarvis doctor --voll`."
            )
        if counts["timeout"] >= 2:
            found.append(
                f"Werkzeug {tool}: {counts['timeout']} Zeitüberschreitungen. Läuft der Dienst "
                "dahinter langsam oder hängt er?"
            )
        if counts["blocked"] >= 5:
            found.append(
                f"Werkzeug {tool}: {counts['blocked']}-mal von der Policy blockiert. Das Modell "
                "wählt es wiederholt ohne Erlaubnis; Werkzeugauswahl (`tool_select_limit`) prüfen."
            )
        if counts["denied"] >= 3:
            found.append(
                f"Werkzeug {tool}: {counts['denied']}-mal abgelehnt. Wird es zu oft ohne Bedarf "
                "angestoßen? Dann die Anweisung oder die Rückfrage-Vorschau verbessern."
            )
        if counts["invalid"] >= 2:
            found.append(
                f"Werkzeug {tool}: Bestätigungsantworten waren {counts['invalid']}-mal ungültig."
            )
    if a.chat["error"] >= 3:
        found.append(
            f"{a.chat['error']} Chat-Anfragen endeten mit Fehler: Modell und Ollama prüfen "
            "(`jarvis doctor`)."
        )
    hinted: set[str] = set()
    for (_source, kind), count in a.log_kinds.most_common():
        lowered = kind.lower()
        for needles, hint in _KIND_HINTS:
            if any(n in lowered for n in needles) and hint not in hinted:
                hinted.add(hint)
                found.append(f"{kind} ({count}-mal im Server-Log): {hint}")
    return found


def format_analysis(a: Analysis, suggested: list[str]) -> str:
    lines = [f"Auswertung der letzten {a.days} Tage: {a.calls} Werkzeugaufrufe."]
    problems = [
        (tool, counts)
        for tool, counts in sorted(a.by_tool.items())
        if any(s not in {"ok", "idle", "on", "off", "pending"} for s in counts)
    ]
    if problems:
        lines.append("\nWerkzeuge mit Auffälligkeiten (Status: Anzahl):")
        for tool, counts in problems:
            shown = ", ".join(f"{s} {n}" for s, n in sorted(counts.items()))
            lines.append(f"  {tool}: {shown}")
    if a.chat:
        lines.append("\nChat-Anfragen: " + ", ".join(f"{s} {n}" for s, n in sorted(a.chat.items())))
    if a.log_kinds:
        lines.append("\nFehlerarten in den Server-Logs:")
        for (source, kind), count in a.log_kinds.most_common(10):
            lines.append(f"  {source}: {kind} ({count}-mal)")
    lines.append("\nVorschläge:" if suggested else "\nKeine Auffälligkeiten, nichts zu verbessern.")
    lines += [f"  - {text}" for text in suggested]
    return "\n".join(lines)
