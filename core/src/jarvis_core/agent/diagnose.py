"""Volldiagnose auf Zuruf (M4.12): "Jarvis, Diagnose" oder "/diagnose".

Läuft ohne Modell, damit sie auch dann antwortet, wenn genau das Modell das Problem ist, und in
wenigen Sekunden fertig ist. Geprüft werden Ollama und die konfigurierten Modelle, das
Kontextfenster, alle Werkzeug-Server und die Systemwerte mit Warnungen (M4.10). Der Bericht
enthält nur Namen, Zustände und Zahlen, nie Gesprächsinhalte.
"""

import os
import re
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from jarvis_core.hardware.ollama import OllamaStatus, is_installed
from jarvis_core.mcp_hub import ToolInfo

OLLAMA_DEFAULT_CONTEXT = 4096
# Ganze Äußerungen, die die Diagnose auslösen (klein, ohne Satzzeichen, ohne "Jarvis" davor).
_PHRASES = frozenset(
    {
        "/diagnose",
        "diagnose",
        "volldiagnose",
        "systemdiagnose",
        "diagnose starten",
        "starte die diagnose",
        "starte eine diagnose",
        "mach eine diagnose",
        "mach die diagnose",
        "führe eine diagnose durch",
        "run diagnostics",
        "diagnostics",
    }
)


@dataclass(frozen=True)
class Check:
    name: str
    ok: bool | None  # None = nur Hinweis (weder gut noch schlecht)
    detail: str


# So spricht Master den Assistenten an (M17.13); "Altron" schreibt die Diktierfunktion.
NAME_LEADS = ("hey jarvis ", "jarvis ", "hey ultron ", "ultron ", "hey altron ", "altron ")


def normalized(message: str) -> str:
    """Eine Äußerung als Phrase: klein, ohne Satzzeichen, ohne "Jarvis" davor oder "bitte" dahinter.
    Befehle mit "/" geben nur das erste Wort zurück ("/diagnose"). Gemeinsam für alle festen
    Sprachbefehle (Diagnose, M6.7), damit sie gleich erkannt werden."""
    text = unicodedata.normalize("NFC", message).casefold().strip()
    if text.startswith("/"):
        return text.split()[0]
    text = re.sub(r"[^\w\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for lead in NAME_LEADS:
        if text.startswith(lead):
            text = text[len(lead) :]
    for tail in (" bitte", " jarvis"):
        if text.endswith(tail):
            text = text[: -len(tail)]
    return text


def is_diagnose_request(message: str) -> bool:
    """True nur, wenn die GANZE Nachricht eine Diagnose-Phrase ist (wie bei den Sprachbefehlen):
    "Wie stelle ich eine Diagnose?" ist keine."""
    return normalized(message) in _PHRASES


def model_checks(status: OllamaStatus, base_url: str, models: Mapping[str, str]) -> list[Check]:
    if not status.running:
        return [Check("Ollama", False, f"nicht erreichbar ({base_url}). Ollama starten.")]
    checks = [Check("Ollama", True, f"läuft, {len(status.models)} Modelle installiert")]
    for role, name in models.items():
        if is_installed(name, status.models):
            checks.append(Check(role, True, f"{name} installiert"))
        else:
            checks.append(Check(role, False, f"{name} FEHLT. Installieren: ollama pull {name}"))
    return checks


def context_check(context_tokens: int, environ: Mapping[str, str] | None = None) -> Check:
    """Was Ollama (über die Umgebung dieses Prozesses) als Kontextfenster nutzt. Das ist nur ein
    Hinweis: Ollama läuft als eigener Dienst und kann andere Werte haben."""
    raw = (environ if environ is not None else os.environ).get("OLLAMA_CONTEXT_LENGTH", "").strip()
    actual = int(raw) if raw.isdigit() else OLLAMA_DEFAULT_CONTEXT
    if actual < context_tokens:
        found = f"OLLAMA_CONTEXT_LENGTH={raw}" if raw else "OLLAMA_CONTEXT_LENGTH fehlt"
        return Check(
            "Kontextfenster",
            False,
            f"jarvis.toml: {context_tokens}, aber {found} (Ollama nutzt {actual} und kürzt still)",
        )
    return Check("Kontextfenster", True, f"{context_tokens} Tokens")


def server_checks(
    configured: Sequence[str], tools: Sequence[ToolInfo], failures: Sequence[str]
) -> list[Check]:
    if not configured:
        return [Check("Werkzeug-Server", None, "keine in jarvis.toml eingetragen")]
    checks: list[Check] = []
    for server in configured:
        count = sum(1 for tool in tools if tool.server == server)
        failed = any(f"'{server}'" in failure for failure in failures)
        if failed or count == 0:
            checks.append(Check(f"Server {server}", False, "startet nicht oder ohne Werkzeuge"))
        else:
            checks.append(Check(f"Server {server}", True, f"{count} Werkzeuge"))
    return checks


def system_checks() -> list[Check]:
    from mcp_servers.system.monitor import read_status  # dieselbe Quelle wie Werkzeug und HUD

    try:
        status = read_status(cpu_interval=0.3)
    except Exception:
        return [Check("System", None, "Systemwerte nicht lesbar")]
    disks = ", ".join(f"{d['laufwerk']} {d['frei_gb']} GB frei" for d in status["festplatten"])
    checks = [
        Check("CPU", True, f"{status['cpu']['last_prozent']} % Last"),
        Check("RAM", True, f"{status['ram']['frei_gb']} GB frei"),
        Check("Festplatten", True, disks or "keine Daten"),
    ]
    active = status["netz"]["aktive_verbindungen"]
    checks.append(
        Check("Netz", bool(active), ", ".join(active) if active else "keine aktive Verbindung")
    )
    checks += [Check("Warnung", False, text) for text in status["warnungen"]]
    return checks


def report(checks: Sequence[Check]) -> str:
    """Kurzer Bericht: erst das Urteil, dann je Prüfung eine Zeile."""
    problems = [c for c in checks if c.ok is False]
    head = (
        "Diagnose: alles in Ordnung."
        if not problems
        else f"Diagnose: {len(problems)} Problem{'e' if len(problems) != 1 else ''} gefunden."
    )
    marks = {True: "✓", False: "✗", None: "–"}
    lines = [f"- {marks[c.ok]} {c.name}: {c.detail}" for c in checks]
    return head + "\n\n" + "\n".join(lines)


def spoken(checks: Sequence[Check]) -> str:
    """Fürs Vorlesen: Urteil und nur die Probleme, ohne Zeichen und Listen."""
    problems = [c for c in checks if c.ok is False]
    if not problems:
        return "Diagnose abgeschlossen. Alles in Ordnung."
    parts = [f"{c.name}: {c.detail}." for c in problems[:4]]
    more = f" Und {len(problems) - 4} weitere." if len(problems) > 4 else ""
    count = "ein Problem" if len(problems) == 1 else f"{len(problems)} Probleme"
    return f"Diagnose abgeschlossen, {count}. " + " ".join(parts) + more
