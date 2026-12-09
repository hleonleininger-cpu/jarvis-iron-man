"""MCP-Server `disziplin`: liest den Stand von Masters Disziplin-App (M6.10), nur lesend.

Ruft die Edge Function `jarvis-heute` der App auf (GET, Header x-jarvis-secret). Adresse und
Geheimnis stehen im OS-Schlüsselbund (Dienst "jarvis", Eintrag "disziplin", JSON {"url", "secret"}).
Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core. Das ist der einzige
Weg dieses Servers ins Internet; er schreibt nichts.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

import keyring
from keyring.errors import KeyringError
from mcp.server.mcpserver import MCPServer

KEYRING_SERVICE = "jarvis"
KEYRING_ENTRY = "disziplin"
TIMEOUT_SECONDS = 10
MAX_BYTES = 200_000

mcp = MCPServer("disziplin", log_level="WARNING")

Fetch = Callable[[str, str], bytes]


def _fail(message: str, reason: str) -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def load_access() -> tuple[str, str] | None:
    try:
        raw = keyring.get_password(KEYRING_SERVICE, KEYRING_ENTRY)
        data: Any = json.loads(raw) if raw else None
        return (str(data["url"]), str(data["secret"])) if data else None
    except (KeyringError, ValueError, KeyError, TypeError):
        return None


def http_fetch(url: str, secret: str) -> bytes:
    request = urllib.request.Request(url, headers={"x-jarvis-secret": secret})  # noqa: S310
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
        return response.read(MAX_BYTES)


def today_data(fetch: Fetch = http_fetch) -> dict[str, Any]:
    access = load_access()
    if access is None:
        return _fail(
            "Die Disziplin-App ist nicht eingerichtet (jarvis secrets set disziplin).",
            "not_configured",
        )
    url, secret = access
    if not url.startswith("https://"):
        return _fail("Die Adresse muss mit https:// beginnen.", "invalid_input")
    try:
        data: Any = json.loads(fetch(url, secret))
    except urllib.error.HTTPError as exc:
        reason = "forbidden" if exc.code in (401, 403) else "http_error"
        return _fail(f"Die Disziplin-App antwortet mit Status {exc.code}.", reason)
    except (OSError, ValueError):
        return _fail("Die Disziplin-App ist nicht erreichbar.", "unreachable")
    if not isinstance(data, dict):
        return _fail("Unerwartete Antwort der Disziplin-App.", "bad_response")
    return {"ok": True, "quelle": "Disziplin-App (live)", **data}


@mcp.tool()
def disziplin_heute() -> dict[str, Any]:
    """Liest aus Masters Disziplin-App: Tageslog von heute (erledigte Blöcke, Wasser, Lernzeit),
    Serie/Punkte und offene Hausaufgaben. Nur lesend."""
    return today_data()


def main() -> None:
    mcp.run(transport="stdio")
