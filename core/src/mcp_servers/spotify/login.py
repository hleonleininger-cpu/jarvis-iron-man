"""Anmeldung bei Spotify (OAuth mit PKCE, ADR-026): `jarvis spotify login`.

Der Rücksprung-Port öffnet nur auf 127.0.0.1, nur für diese eine Anmeldung und nur bis zum ersten
gültigen Aufruf oder zur Frist. Die Antwort wird nur angenommen, wenn `state` stimmt. Das
Spotify-Passwort sieht JARVIS nie; im Schlüsselbund landet nur das Refresh-Token.
"""

import secrets
import threading
import urllib.parse
import webbrowser
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

from mcp_servers.spotify.client import (
    SpotifyError,
    Transport,
    authorize_url,
    challenge_for,
    exchange_code,
    new_verifier,
    save_refresh_token,
    urllib_transport,
)

DEFAULT_PORT = 8888
LOGIN_TIMEOUT_SECONDS = 180.0
HOST = "127.0.0.1"

OK_PAGE = (
    "<html><body><h3>JARVIS ist mit Spotify verbunden.</h3>"
    "Du kannst dieses Fenster schließen.</body></html>"
)
BAD_PAGE = (
    "<html><body><h3>Anmeldung abgebrochen oder ungültig.</h3>"
    "Bitte 'jarvis spotify login' erneut ausführen.</body></html>"
)


class LoginError(Exception):
    """Anmeldung gescheitert (deutsche Meldung für die Ausgabe)."""


def redirect_uri(port: int) -> str:
    return f"http://{HOST}:{port}/callback"


def _handler(
    state: str, result: dict[str, str], done: threading.Event
) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        timeout = 5  # leere Vorab-Verbindungen des Browsers dürfen den Listener nicht blockieren

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlsplit(self.path)
            query = urllib.parse.parse_qs(parsed.query)
            if parsed.path != "/callback":
                self.send_response(404)
                self.end_headers()
                return
            # Ein Aufruf mit falschem state (fremdes Programm, alter Tab) beendet nichts:
            # die Anmeldung wartet weiter auf die echte Antwort oder die Frist.
            matches = secrets.compare_digest(query.get("state", [""])[0], state)
            code = query.get("code", [""])[0]
            valid = matches and bool(code) and "error" not in query
            if matches:
                result["code" if valid else "error"] = code if valid else "abgelehnt"
            body = (OK_PAGE if valid else BAD_PAGE).encode()
            self.send_response(200 if valid else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            if matches:
                done.set()

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return  # nichts mitschreiben: die Adresse enthält den Code

    return Handler


def run_login(
    client_id: str,
    port: int = DEFAULT_PORT,
    *,
    transport: Transport = urllib_transport,
    open_browser: Callable[[str], object] = webbrowser.open,
    announce: Callable[[str], None] = print,
    save: Callable[[str], None] = save_refresh_token,
    timeout: float = LOGIN_TIMEOUT_SECONDS,
) -> None:
    """Öffnet die Spotify-Anmeldung im Browser und speichert das Refresh-Token."""
    if not client_id.strip():
        raise LoginError(
            "Keine Client-ID. In jarvis.toml unter [mcp_servers.spotify] env "
            "SPOTIFY_CLIENT_ID eintragen."
        )
    verifier, state = new_verifier(), secrets.token_urlsafe(24)
    uri = redirect_uri(port)
    result: dict[str, str] = {}
    done = threading.Event()
    try:
        httpd = HTTPServer((HOST, port), _handler(state, result, done))
    except OSError:
        raise LoginError(
            f"Port {port} ist belegt. Anderen Port wählen (--port) und in der Spotify-App "
            "als Redirect-URI eintragen."
        ) from None
    url = authorize_url(client_id.strip(), uri, challenge_for(verifier), state)
    worker = threading.Thread(target=httpd.serve_forever, daemon=True)
    worker.start()
    try:
        announce("Spotify-Anmeldung: Der Browser öffnet sich. Falls nicht, diese Adresse öffnen:")
        announce(url)
        open_browser(url)
        if not done.wait(timeout):
            raise LoginError("Keine Antwort von Spotify innerhalb von drei Minuten. Abgebrochen.")
    finally:
        httpd.shutdown()
        httpd.server_close()
    if "code" not in result:
        raise LoginError("Spotify hat die Anmeldung abgelehnt oder abgebrochen.")
    try:
        refresh = exchange_code(client_id.strip(), result["code"], uri, verifier, transport)
        save(refresh)
    except SpotifyError as exc:
        raise LoginError(exc.text) from None
