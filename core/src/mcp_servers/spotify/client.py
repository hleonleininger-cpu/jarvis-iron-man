"""Spotify-Client nur für die Wiedergabe (ADR-026).

Zwei feste Hosts, eine feste Liste erlaubter Aufrufe: suchen, abspielen, pausieren, weiter,
zurück, Lautstärke, "was läuft". Bibliothek, Playlists, Konto und Folgen gibt es hier nicht.
Umleitungen werden nie befolgt (das Token geht nie an einen anderen Host). Token, Codes und
Antwortkörper stehen in keiner Meldung und in keinem Log.
"""

import base64
import hashlib
import http.client
import json
import re
import secrets
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, cast

import keyring
from keyring.errors import KeyringError

ACCOUNTS_HOST = "accounts.spotify.com"
API_HOST = "api.spotify.com"
ALLOWED_HOSTS = frozenset({ACCOUNTS_HOST, API_HOST})
AUTHORIZE_URL = f"https://{ACCOUNTS_HOST}/authorize"
TOKEN_URL = f"https://{ACCOUNTS_HOST}/api/token"
API_URL = f"https://{API_HOST}/v1"
# Playlists: auflisten, anlegen, einen Titel hinzufügen (Master 22.12.). Nichts wird gelöscht.
SCOPES = (
    "user-read-playback-state user-modify-playback-state user-read-currently-playing "
    "playlist-read-private playlist-modify-private playlist-modify-public"
)
TIMEOUT_SECONDS = 15.0
MAX_RESULTS = 5  # Spotify erlaubt im Entwicklungsmodus höchstens 10 (Stand 2026)
KEYRING_SERVICE = "jarvis"
KEYRING_ENTRY = "spotify"
SEARCH_KINDS = ("track", "artist", "album", "playlist")

# Erlaubte Aufrufe (Methode, Pfad ohne Query). Alles andere wird vor dem Netz verworfen.
ALLOWED_REQUESTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("GET", re.compile(r"^/search$")),
    ("GET", re.compile(r"^/me/player/currently-playing$")),
    ("GET", re.compile(r"^/me/player$")),  # Gerät und Lautstärke (ADR-062)
    ("PUT", re.compile(r"^/me/player/play$")),
    ("PUT", re.compile(r"^/me/player/pause$")),
    ("POST", re.compile(r"^/me/player/next$")),
    ("POST", re.compile(r"^/me/player/previous$")),
    ("PUT", re.compile(r"^/me/player/volume$")),
    ("GET", re.compile(r"^/me/player/devices$")),
    ("GET", re.compile(r"^/me/playlists$")),
    ("POST", re.compile(r"^/me/playlists$")),
    ("POST", re.compile(r"^/playlists/[A-Za-z0-9]+/items$")),
)

ERROR_TEXTS: dict[str, str] = {
    "mac_not_configured": (
        "Der Mac ist für Spotify nicht eingetragen (SPOTIFY_MAC_DEVICE in jarvis.toml)."
    ),
    "mac_not_open": "Spotify ist am Mac nicht offen. Bitte dort öffnen und noch einmal sagen.",
    "missing_scope": (
        "Für Playlists braucht Spotify einmal eine neue Anmeldung: jarvis spotify login."
    ),
    "not_configured": (
        "Spotify ist nicht angemeldet. Bitte 'jarvis spotify login' ausführen "
        "(Anleitung: docs/ANLEITUNG-TEST.md)."
    ),
    "keyring_unavailable": "Der OS-Schlüsselbund ist nicht verfügbar; Spotify ist nicht lesbar.",
    "unauthorized": (
        "Spotify hat die Anmeldung abgelehnt (widerrufen oder abgelaufen). "
        "Bitte 'jarvis spotify login' erneut ausführen."
    ),
    "no_device": (
        "Kein aktives Spotify-Gerät. Bitte Spotify am PC oder Handy öffnen und einen Titel "
        "kurz starten, dann erneut versuchen."
    ),
    "premium_required": "Spotify erlaubt diese Steuerung nur mit Premium-Konto.",
    "restricted": (
        "Spotify lässt das gerade nicht zu (zum Beispiel schon pausiert, oder das Gerät erlaubt "
        "keine Fernsteuerung)."
    ),
    "not_found": "Dazu hat Spotify nichts gefunden.",
    "invalid_request": "Spotify hat die Anfrage abgelehnt.",
    "rate_limited": "Spotify begrenzt gerade die Anfragen. Bitte später erneut versuchen.",
    "unavailable": "Spotify ist gerade nicht erreichbar.",
    "invalid_response": "Spotify lieferte eine unerwartete Antwort.",
    "forbidden_request": "Dieser Spotify-Zugriff ist nicht erlaubt.",
    "nothing_playing": "Gerade läuft nichts.",
}


def _dict(value: object) -> dict[str, Any]:
    return cast("dict[str, Any]", value) if isinstance(value, dict) else {}


def _list(value: object) -> list[Any]:
    return cast("list[Any]", value) if isinstance(value, list) else []


class SpotifyError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason

    @property
    def text(self) -> str:
        return ERROR_TEXTS.get(self.reason, ERROR_TEXTS["unavailable"])


@dataclass(frozen=True)
class Response:
    status: int
    body: str


# (Methode, Adresse, Köpfe, Körper) -> Response. In Tests ersetzt.
Transport = Callable[[str, str, dict[str, str], bytes | None], Response]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:  # noqa: ARG002
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None
) -> Response:
    host = urllib.parse.urlsplit(url).hostname
    if urllib.parse.urlsplit(url).scheme != "https" or host not in ALLOWED_HOSTS:
        raise SpotifyError("forbidden_request")
    request = urllib.request.Request(url, data=body, headers=headers, method=method)  # noqa: S310
    try:
        with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as resp:
            return Response(resp.status, resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as err:
        return Response(err.code, err.read().decode("utf-8", "replace"))


class KeptConnections:
    """Transport wie `urllib_transport`, hält aber die Verbindungen offen: jeder weitere Aufruf
    spart den Verbindungsaufbau. Nur im Speicher dieses Prozesses. Über einen Proxy wie bisher."""

    def __init__(
        self,
        make: Callable[[str], http.client.HTTPConnection] = lambda host: (
            http.client.HTTPSConnection(host, timeout=TIMEOUT_SECONDS)
        ),
        proxied: Callable[[], bool] = lambda: "https" in urllib.request.getproxies(),
    ) -> None:
        self._make, self._proxied = make, proxied
        self._free: list[tuple[str, http.client.HTTPConnection]] = []
        self._lock = threading.Lock()

    def _take(self, host: str) -> http.client.HTTPConnection | None:
        with self._lock:
            for i, (name, _) in enumerate(self._free):
                if name == host:
                    return self._free.pop(i)[1]
        return None

    def __call__(
        self, method: str, url: str, headers: dict[str, str], body: bytes | None
    ) -> Response:
        parts = urllib.parse.urlsplit(url)
        host = parts.hostname or ""
        if parts.scheme != "https" or host not in ALLOWED_HOSTS:
            raise SpotifyError("forbidden_request")
        if self._proxied():
            return urllib_transport(method, url, headers, body)
        target = parts.path + (f"?{parts.query}" if parts.query else "")
        kept = self._take(host)
        if kept is not None:
            try:
                return self._send(kept, host, method, target, headers, body)
            except (OSError, http.client.HTTPException):
                # Vom Server geschlossen. Nur Lesendes noch einmal: ein Startbefehl könnte schon
                # angekommen sein und liefe sonst doppelt.
                if method != "GET":
                    raise
        return self._send(self._make(host), host, method, target, headers, body)

    def _send(
        self,
        connection: http.client.HTTPConnection,
        host: str,
        method: str,
        target: str,
        headers: dict[str, str],
        body: bytes | None,
    ) -> Response:
        try:
            if body is None and method != "GET":
                headers = {**headers, "Content-Length": "0"}
            connection.request(method, target, body, headers)
            answer = connection.getresponse()
            text = answer.read().decode("utf-8", "replace")
        except BaseException:
            connection.close()
            raise
        if answer.will_close:
            connection.close()
        else:
            with self._lock:
                self._free.append((host, connection))
        return Response(answer.status, text)


def log_error(step: str, status: int | None, code: str) -> None:
    """Diagnose: nur Schritt, HTTP-Status und Kurzcode; nie Token, Titel oder Antworttexte."""
    print(f"[spotify:{step}] status={status if status is not None else 'n/a'} code={code}",
          file=sys.stderr)  # fmt: skip


# ----------------------------------------------------------------------------- PKCE
def new_verifier() -> str:
    """Zufälliger Code-Verifier (RFC 7636: 43 bis 128 Zeichen)."""
    return secrets.token_urlsafe(64)[:96]


def challenge_for(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def authorize_url(client_id: str, redirect_uri: str, challenge: str, state: str) -> str:
    query = urllib.parse.urlencode(
        {
            "client_id": client_id,
            "response_type": "code",
            "redirect_uri": redirect_uri,
            "code_challenge_method": "S256",
            "code_challenge": challenge,
            "state": state,
            "scope": SCOPES,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


# ----------------------------------------------------------------------------- Token
def load_refresh_token() -> str:
    try:
        raw = keyring.get_password(KEYRING_SERVICE, KEYRING_ENTRY)
    except KeyringError:
        raise SpotifyError("keyring_unavailable") from None
    if not raw:
        raise SpotifyError("not_configured")
    try:
        token = json.loads(raw)["refresh_token"]
    except (ValueError, KeyError, TypeError):
        raise SpotifyError("not_configured") from None
    if not isinstance(token, str) or not token:
        raise SpotifyError("not_configured")
    return token


def save_refresh_token(token: str) -> None:
    try:
        keyring.set_password(KEYRING_SERVICE, KEYRING_ENTRY, json.dumps({"refresh_token": token}))
    except KeyringError:
        raise SpotifyError("keyring_unavailable") from None


def _token_request(step: str, form: dict[str, str], transport: Transport) -> dict[str, Any]:
    headers = {"Content-Type": "application/x-www-form-urlencoded"}
    try:
        response = transport("POST", TOKEN_URL, headers, urllib.parse.urlencode(form).encode())
    except (OSError, TimeoutError, http.client.HTTPException) as exc:
        log_error(step, None, f"network_error:{type(exc).__name__}")
        raise SpotifyError("unavailable") from None
    if response.status in (400, 401):  # invalid_grant, invalid_client: neu anmelden
        log_error(step, response.status, "rejected")
        raise SpotifyError("unauthorized")
    if not 200 <= response.status < 300:
        log_error(step, response.status, "error")
        raise SpotifyError("unavailable")
    try:
        data = _dict(json.loads(response.body))
    except ValueError:
        data = {}
    if not isinstance(data.get("access_token"), str):
        log_error(step, response.status, "invalid_response")
        raise SpotifyError("invalid_response")
    return data


def exchange_code(
    client_id: str, code: str, redirect_uri: str, verifier: str, transport: Transport
) -> str:
    """Tauscht den Code gegen Tokens und gibt das Refresh-Token zurück."""
    data = _token_request(
        "login",
        {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "code_verifier": verifier,
        },
        transport,
    )
    refresh = data.get("refresh_token")
    if not isinstance(refresh, str) or not refresh:
        log_error("login", 200, "no_refresh_token")
        raise SpotifyError("invalid_response")
    return refresh


# ----------------------------------------------------------------------------- Client
@dataclass(frozen=True)
class Hit:
    kind: str
    name: str
    artist: str
    uri: str


@dataclass(frozen=True)
class NowPlaying:
    title: str
    artist: str
    playing: bool
    uri: str = ""


@dataclass(frozen=True)
class PlayerState:
    title: str
    artist: str
    playing: bool
    device_id: str
    device_name: str
    volume: int | None  # None: das Gerät nennt keine
    adjustable: bool
    progress_ms: int = 0  # Stelle im Titel


class SpotifyClient:
    def __init__(
        self,
        client_id: str,
        refresh_token: str,
        transport: Transport = urllib_transport,
        save_token: Callable[[str], None] = save_refresh_token,
    ) -> None:
        if not client_id.strip():
            raise SpotifyError("not_configured")
        self._client_id = client_id.strip()
        self._refresh = refresh_token
        self._transport = transport
        self._save = save_token
        self._access: str | None = None
        self._login = threading.Lock()  # gleichzeitige Aufrufe melden sich nur einmal an

    def connect(self) -> None:
        """Nur anmelden (Token holen), damit die nächsten Aufrufe schnell sind."""
        self._ensure_access()

    def _ensure_access(self) -> str:
        with self._login:
            return self._fetch_access()

    def _fetch_access(self) -> str:
        if self._access is None:
            data = _token_request(
                "refresh",
                {
                    "grant_type": "refresh_token",
                    "refresh_token": self._refresh,
                    "client_id": self._client_id,
                },
                self._transport,
            )
            self._access = str(data["access_token"])
            rotated = data.get("refresh_token")
            if isinstance(rotated, str) and rotated and rotated != self._refresh:
                self._refresh = rotated
                self._save(rotated)
        return self._access

    def _request(
        self,
        step: str,
        method: str,
        path: str,
        query: dict[str, str] | None = None,
        body: dict[str, Any] | None = None,
        *,
        retried: bool = False,
    ) -> dict[str, Any] | None:
        if not any(m == method and rx.match(path) for m, rx in ALLOWED_REQUESTS):
            log_error(step, None, "forbidden_request")
            raise SpotifyError("forbidden_request")
        url = f"{API_URL}{path}"
        if query:
            url += "?" + urllib.parse.urlencode(query)
        headers = {"Authorization": f"Bearer {self._ensure_access()}"}
        payload: bytes | None = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            payload = json.dumps(body).encode()
        try:
            response = self._transport(method, url, headers, payload)
        except (OSError, TimeoutError, http.client.HTTPException) as exc:
            log_error(step, None, f"network_error:{type(exc).__name__}")
            raise SpotifyError("unavailable") from None
        status = response.status
        if status == 401 and not retried:
            self._access = None  # abgelaufen: einmal neu holen
            return self._request(step, method, path, query, body, retried=True)
        if status == 401:
            log_error(step, 401, "unauthorized")
            raise SpotifyError("unauthorized")
        if status == 429:
            log_error(step, 429, "rate_limited")
            raise SpotifyError("rate_limited")
        if status == 404 and path.startswith("/me/player"):
            log_error(step, 404, "no_device")
            raise SpotifyError("no_device")
        if status == 403:
            # 403 heißt nicht immer "kein Premium": auch "Restriction violated" (z. B. Pause, obwohl
            # schon pausiert ist) kommt so.
            premium = "premium" in response.body.lower()
            reason = "premium_required" if premium else "restricted"
            if "scope" in response.body.lower():
                reason = "missing_scope"
            log_error(step, 403, reason)
            raise SpotifyError(reason)
        if status in (400, 404):
            log_error(step, status, "invalid_request")
            raise SpotifyError("invalid_request")
        if not 200 <= status < 300:
            log_error(step, status, "error")
            raise SpotifyError("unavailable")
        # Steuerbefehle (Pause, Weiter ...) antworten auch mit 200 und Text ohne JSON (Mac 17.12.:
        # Pause wirkte, gemeldet wurde "unerwartete Antwort").
        command = method != "GET" and path.startswith("/me/player")
        if command or status == 204 or not response.body.strip():
            return None
        try:
            data = _dict(json.loads(response.body))
        except ValueError:
            log_error(step, status, "invalid_response")
            raise SpotifyError("invalid_response") from None
        if not data:
            raise SpotifyError("invalid_response")
        return data

    def search(self, term: str, kind: str) -> list[Hit]:
        if kind not in SEARCH_KINDS:
            raise SpotifyError("invalid_request")
        data = self._request(
            "search", "GET", "/search", {"q": term, "type": kind, "limit": str(MAX_RESULTS)}
        )
        block = _dict(_dict(data).get(f"{kind}s"))
        if not isinstance(block.get("items"), list):
            raise SpotifyError("invalid_response")
        hits: list[Hit] = []
        for raw in _list(block["items"]):  # Playlists können null-Einträge enthalten
            item = _dict(raw)
            name, uri = item.get("name"), item.get("uri")
            if not isinstance(name, str) or not isinstance(uri, str):
                continue
            hits.append(Hit(kind, name, _artist_of(item, kind), uri))
        return hits[:MAX_RESULTS]

    def play(self, hit: Hit, device: str = "") -> None:
        """Ohne `device` auf dem aktiven Gerät (sonst auf dem ersten offenen)."""
        body = {"uris": [hit.uri]} if hit.kind == "track" else {"context_uri": hit.uri}
        if device:
            self._request("play", "PUT", "/me/player/play", {"device_id": device}, body=body)
            return
        try:
            self._request("play", "PUT", "/me/player/play", body=body)
        except SpotifyError as exc:
            device = self._device() if exc.reason == "no_device" else ""
            if not device:
                raise
            self._request("play", "PUT", "/me/player/play", {"device_id": device}, body=body)

    def device_named(self, name: str) -> str:
        """ID des offenen Geräts mit diesem Namen, sonst leer."""
        data = _dict(self._request("devices", "GET", "/me/player/devices"))
        for device in map(_dict, _list(data.get("devices"))):
            found = device.get("id")
            if str(device.get("name", "")).casefold() == name.casefold() and isinstance(found, str):
                return "" if device.get("is_restricted") else found
        return ""

    def _device(self) -> str:
        """Ist kein Gerät aktiv: das erste offene, ein Computer zuerst."""
        data = _dict(self._request("devices", "GET", "/me/player/devices"))
        devices = [_dict(d) for d in _list(data.get("devices"))]
        devices.sort(key=lambda d: d.get("type") != "Computer")
        for device in devices:
            found = device.get("id")
            if isinstance(found, str) and not device.get("is_restricted"):
                return found
        return ""

    def add_to_playlist(self, name: str, uri: str) -> str:
        """Fügt `uri` der eigenen Playlist `name` hinzu (legt sie sonst privat an)."""
        data = _dict(self._request("playlists", "GET", "/me/playlists", {"limit": "50"}))
        found = next(
            (
                p
                for p in map(_dict, _list(data.get("items")))
                if str(p.get("name", "")).casefold() == name.casefold()
            ),
            None,
        )
        if found is None:
            body = {"name": name, "public": False}
            found = _dict(self._request("create", "POST", "/me/playlists", body=body))
        ident = found.get("id")
        if not isinstance(ident, str) or not ident.isalnum():
            raise SpotifyError("invalid_response")
        self._request("add", "POST", f"/playlists/{ident}/items", body={"uris": [uri]})
        return str(found.get("name", name))

    def pause(self, device: str = "") -> None:
        query = {"device_id": device} if device else None
        self._request("pause", "PUT", "/me/player/pause", query)

    def next(self) -> None:
        self._request("next", "POST", "/me/player/next")

    def previous(self) -> None:
        self._request("previous", "POST", "/me/player/previous")

    def volume(self, percent: int, device: str = "") -> None:
        query = {"volume_percent": str(max(0, min(100, percent)))}
        if device:
            query["device_id"] = device
        self._request("volume", "PUT", "/me/player/volume", query)

    def player(self) -> PlayerState | None:
        """Was läuft, auf welchem Gerät und wie laut; in einem Aufruf."""
        data = _dict(self._request("player", "GET", "/me/player"))
        item, device = _dict(data.get("item")), _dict(data.get("device"))
        title = item.get("name")
        if not isinstance(title, str):
            return None
        volume, progress = device.get("volume_percent"), data.get("progress_ms")
        return PlayerState(
            title,
            _artist_of(item, "track"),
            bool(data.get("is_playing")),
            str(device.get("id") or ""),
            str(device.get("name") or ""),
            volume if isinstance(volume, int) else None,
            device.get("supports_volume") is not False,
            progress if isinstance(progress, int) else 0,
        )

    def now_playing(self) -> NowPlaying | None:
        data = _dict(self._request("now", "GET", "/me/player/currently-playing"))
        item = _dict(data.get("item"))
        title = item.get("name")
        if not isinstance(title, str):
            return None
        uri = item.get("uri")
        return NowPlaying(
            title,
            _artist_of(item, "track"),
            bool(data.get("is_playing")),
            uri if isinstance(uri, str) else "",
        )


def _artist_of(item: dict[str, Any], kind: str) -> str:
    if kind in ("track", "album"):
        names = [_dict(a).get("name") for a in _list(item.get("artists"))]
        return ", ".join([n for n in names if isinstance(n, str)][:3])
    if kind == "playlist":
        owner = _dict(item.get("owner")).get("display_name")
        return owner if isinstance(owner, str) else ""
    return ""
