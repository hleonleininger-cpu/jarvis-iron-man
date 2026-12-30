"""MCP-Server `pcnode`: der Mac schickt Aufträge an den Core des Windows-PCs (M2.14).

Der Mac ist die Zentrale (Mikrofon, Lautsprecher, Modell). Der PC behält seinen eigenen Core mit
allen PC-Werkzeugen und seiner Policy; dieser Server spricht nur dessen vorhandene Schnittstelle
an (`POST /v1/ask`, `POST /v1/stop`, `GET /health`) mit dem Zugangstoken. Es gibt keinen zweiten
Weg auf den PC: Was der PC-Core ablehnt oder bestätigen lässt, passiert nicht. Rückfragen kann
`/v1/ask` nicht beantworten; sie werden abgelehnt, bestätigt wird am PC selbst.

Adresse und Token stehen im OS-Schlüsselbund (Dienst "jarvis", Eintrag "pc_knoten", JSON
{"url", "token"}). Die Adresse muss localhost, privat oder im Tailnet liegen (ADR-003).
Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core. Nachrichteninhalte
kommen nie in Logs; Fehler nennen weder Token noch Adresse.
"""

import http.client
import ipaddress
import json
import socket
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any, cast
from urllib.parse import urlparse

import keyring
from keyring.errors import KeyringError
from mcp.server.mcpserver import MCPServer

from mcp_servers.redirect import UNCLEAR, UNCLEAR_STATUS, NoRedirect
from mcp_servers.tailnet import over_tailnet

KEYRING_SERVICE = "jarvis"
KEYRING_ENTRY = "pc_knoten"
TIMEOUT_SECONDS = 80  # der Hub bricht Werkzeugaufrufe nach 90 s ab
CONNECT_SECONDS = 5  # so lange darf der PC brauchen, bis er überhaupt da ist
STOP_TIMEOUT_SECONDS = 8
SHOW_TIMEOUT_SECONDS = 20  # Spotify darf am PC erst starten
MAX_BYTES = 200_000
MAX_TEXT = 2_000
SESSION_ID = "mac-zentrale"
ORDER_PATH = "/v1/ask"
UNREACHABLE = "Der PC ist nicht erreichbar (läuft sein Core, ist er im Tailnet?)."
NEW_SESSION_WORDS = ("/neu", "/new")  # wie im Core
PRIVATE_SUFFIXES = (".local", ".lan", ".home.arpa", ".internal", ".ts.net")
TAILNET = ipaddress.ip_network("100.64.0.0/10")
TAILNET_V6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")

mcp = MCPServer("pcnode", log_level="WARNING")

# Auch nie über einen System-Proxy: das Token bleibt im Heimnetz oder Tailnet.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)

Send = Callable[[str, str, str, dict[str, Any] | None, float], bytes]


def _fail(message: str, reason: str) -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _dotted(name: str) -> str:
    """ "134744072" und "0x08080808" sind für Betriebssysteme 8.8.8.8, kein Rechnername."""
    try:
        return socket.inet_ntoa(socket.inet_aton(name))
    except (OSError, UnicodeError):
        return name


def is_private_host(host: str) -> bool:
    name = host.strip("[]").lower().rstrip(".")
    if not name:
        return False
    try:
        ip = ipaddress.ip_address(_dotted(name))
    except ValueError:
        return name == "localhost" or "." not in name or name.endswith(PRIVATE_SUFFIXES)
    return ip.is_loopback or ip.is_private or ip in TAILNET


def is_tailnet_or_local(host: str) -> bool:
    name = host.strip("[]").lower().rstrip(".")
    try:
        ip = ipaddress.ip_address(_dotted(name))
    except ValueError:
        return name == "localhost" or name.endswith(".ts.net")
    return ip.is_loopback or ip in TAILNET or ip in TAILNET_V6


def load_access() -> tuple[str, str] | None:
    try:
        raw = keyring.get_password(KEYRING_SERVICE, KEYRING_ENTRY)
        data: Any = json.loads(raw) if raw else None
        return (str(data["url"]).rstrip("/"), str(data["token"])) if data else None
    except (KeyringError, ValueError, KeyError, TypeError):
        return None


def http_send(
    method: str, url: str, token: str, body: dict[str, Any] | None, timeout: float
) -> bytes:
    request = urllib.request.Request(  # noqa: S310
        url,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"authorization": f"Bearer {token}", "content-type": "application/json"},
        method=method,
    )
    # Erst anklopfen: Ist JARVIS am PC aus oder schläft der PC, kommt keine Absage, sondern nichts.
    # `urllib` wartete darauf so lange wie auf eine Antwort.
    parts = urlparse(url)
    port = parts.port or (443 if parts.scheme == "https" else 80)
    try:
        socket.create_connection(
            (parts.hostname or "", port), min(timeout, CONNECT_SECONDS)
        ).close()
    except OSError as exc:
        raise urllib.error.URLError("nicht erreichbar") from exc
    with _OPENER.open(request, timeout=timeout) as response:  # noqa: S310
        return response.read(MAX_BYTES)


def _call(
    method: str, path: str, body: dict[str, Any] | None, send: Send, timeout: float
) -> dict[str, Any]:
    access = load_access()
    if access is None:
        return _fail(
            "Der PC ist nicht eingerichtet (jarvis secrets set pc_knoten).", "not_configured"
        )
    url, token = access
    parts = urlparse(url)
    if parts.scheme not in ("http", "https") or not is_private_host(parts.hostname or ""):
        return _fail(
            "Die PC-Adresse muss http(s) sein und im Heimnetz oder Tailnet liegen.",
            "invalid_input",
        )
    # Ein Geräte-Token (<kennung>.<geheimnis>, ADR-047) geht nie unverschlüsselt ins Heimnetz.
    if "." in token and not is_tailnet_or_local(parts.hostname or ""):
        return _fail("Mit Geräte-Token muss die PC-Adresse im Tailnet liegen.", "invalid_input")
    if "." in token and not over_tailnet(url):
        return _fail("Tailscale ist nicht verbunden; nichts wurde gesendet.", "not_connected")
    try:
        raw = send(method, url + path, token, body, timeout)
    except urllib.error.HTTPError as exc:
        if path == ORDER_PATH and exc.code in UNCLEAR_STATUS:
            return _fail(f"Der PC antwortet mit Status {exc.code}. {UNCLEAR}", "unklar")
        reason = "forbidden" if exc.code in (401, 403) else "http_error"
        return _fail(f"Der PC antwortet mit Status {exc.code}.", reason)
    except (
        TimeoutError,
        ConnectionError,
        http.client.HTTPException,
    ):  # abgeschickt, aber keine Antwort
        hint = f" {UNCLEAR}" if path == ORDER_PATH else ""
        return _fail(f"Der PC hat nicht rechtzeitig geantwortet.{hint}", "timeout")
    except (OSError, ValueError):
        return _fail(UNREACHABLE, "unreachable")
    try:
        data: Any = json.loads(raw)
    except ValueError:  # z. B. mitten in der Antwort abgerissen: angekommen war der Auftrag
        if path == ORDER_PATH:
            return _fail(f"Die Antwort des PCs ist unvollständig. {UNCLEAR}", "unklar")
        return _fail(UNREACHABLE, "unreachable")
    if not isinstance(data, dict):
        return _fail("Unerwartete Antwort vom PC.", "bad_response")
    return cast("dict[str, Any]", data)


def order_data(text: str, send: Send = http_send) -> dict[str, Any]:
    text = text.strip()
    if not text or len(text) > MAX_TEXT:
        return _fail(f"Der Auftrag muss 1 bis {MAX_TEXT} Zeichen lang sein.", "invalid_input")
    # Am PC löst ein neues Gespräch die Mail-Sperre; das Modell darf sie sich nicht selbst lösen.
    if text.lower() in NEW_SESSION_WORDS:
        return _fail("Ein neues Gespräch am PC beginnt nur der Nutzer selbst.", "invalid_input")
    data = _call(
        "POST", ORDER_PATH, {"text": text, "session_id": SESSION_ID}, send, TIMEOUT_SECONDS
    )
    if data.get("ok") is False:
        return data
    return {
        "ok": True,
        "quelle": "PC (live)",
        "antwort": str(data.get("antwort", "")),
        "bestaetigung_noetig": data.get("bestaetigung_noetig") is True,
    }


def status_data(send: Send = http_send) -> dict[str, Any]:
    data = _call("GET", "/health", None, send, STOP_TIMEOUT_SECONDS)
    if data.get("ok") is False:
        return data
    return {"ok": True, "quelle": "PC (live)", "status": str(data.get("status", "")),
            "modell": str(data.get("model", ""))}  # fmt: skip


def stop_data(send: Send = http_send) -> dict[str, Any]:
    data = _call("POST", "/v1/stop", {}, send, STOP_TIMEOUT_SECONDS)
    if data.get("ok") is False:
        return data
    return {"ok": True, "erledigt": "Not-Aus an den PC geschickt.",
            "abgebrochen": data.get("abgebrochen", 0)}  # fmt: skip


def hud_data(send: Send = http_send, geste: bool = False) -> dict[str, Any]:
    path = "/v1/hud/open?geste=true" if geste else "/v1/hud/open"
    data = _call("POST", path, {}, send, STOP_TIMEOUT_SECONDS)
    if data.get("ok") is False:
        return data
    return {"ok": True, "hud": str(data.get("hud", ""))}


def hud_close_data(send: Send = http_send) -> dict[str, Any]:
    data = _call("POST", "/v1/hud/close", {}, send, STOP_TIMEOUT_SECONDS)
    if data.get("ok") is False:
        return data
    return {"ok": True}


def show_spotify_data(send: Send = http_send) -> dict[str, Any]:
    data = _call("POST", "/v1/spotify/show", {}, send, SHOW_TIMEOUT_SECONDS)
    if data.get("ok") is False:
        return data
    return {"ok": True, "spotify": str(data.get("spotify", ""))}


@mcp.tool()
def pc_auftrag(text: str) -> dict[str, Any]:
    """Schickt einen Auftrag an den Windows-PC, z. B. "Öffne Disziplin", "Stell die Lautstärke
    auf 30 Prozent" oder "Was läuft auf dem PC?". Der PC führt ihn mit seinen eigenen Regeln aus;
    Rückfragen kann er von hier aus nicht stellen, dann meldet er bestaetigung_noetig und der
    Master muss am PC bestätigen. Der Ablauf bleibt unverändert, Inhalte nie im Log."""
    return order_data(text)


@mcp.tool()
def pc_status() -> dict[str, Any]:
    """Prüft, ob der PC erreichbar ist und welches Modell dort läuft. Nur lesend."""
    return status_data()


@mcp.tool()
def pc_notaus() -> dict[str, Any]:
    """Not-Aus: bricht alle laufenden und wartenden Aufträge auf dem PC ab."""
    return stop_data()


def main() -> None:
    mcp.run(transport="stdio")
