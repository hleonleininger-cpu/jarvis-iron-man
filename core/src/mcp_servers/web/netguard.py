"""Schutz für Webzugriffe (M5.6, SSRF): jede Adresse, die das Modell, eine Seite oder Master nennt,
wird geprüft, bevor JARVIS sie abruft.

- nur http und https, keine Zugangsdaten in der Adresse, nur die Standard-Ports 80 und 443;
- der Name wird aufgelöst, und ALLE Adressen müssen öffentlich sein: kein localhost, kein
  Heimnetz, kein Link-Local (auch nicht 169.254.169.254), kein Tailnet (100.64.0.0/10), keine
  Multicast- oder reservierten Adressen, auch nicht als IPv4 in IPv6 verpackt;
- verbunden wird genau mit der geprüften Adresse (sonst könnte ein zweites Auflösen nach innen
  zeigen, DNS-Rebinding); TLS prüft trotzdem den echten Namen;
- Weiterleitungen höchstens 5, jede wird neu geprüft; höchstens 3 MB und 30 s je Abruf (15 s ohne
  ein einziges Zeichen); nur Text, HTML, XML/RSS, JSON und PDF.
Ein Proxy wird bewusst nicht benutzt: er würde selbst auflösen, und die Prüfung liefe ins Leere.
"""

import contextlib
import http.client
import ipaddress
import socket
import ssl
import threading
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from functools import partial

MAX_BYTES = 3_000_000
TIMEOUT_SECONDS = 15.0  # ohne ein einziges Zeichen
TOTAL_SECONDS = 30.0  # für die ganze Seite, auch wenn sie nur tröpfelt
DOWNLOAD_SECONDS = 80.0  # der Core wartet höchstens 90 s auf ein Werkzeug
URL_SAFE = "%/:=&?~#+!$,;'@()*[]"
MAX_REDIRECTS = 5
PORTS = {"http": 80, "https": 443}
ALLOWED_TYPES = (
    "text/", "application/xhtml", "application/xml", "application/rss", "application/atom",
    "application/pdf", "application/json",
)  # fmt: skip
ACCEPT = "text/html,application/xhtml+xml,application/xml,application/pdf,*/*;q=0.5"
USER_AGENT = "Mozilla/5.0 (compatible; lokaler-assistent)"  # neutral, ohne Name oder Version
TAILNET = ipaddress.ip_network("100.64.0.0/10")
# Nur hier liegen öffentliche IPv6-Adressen; außerhalb stecken z. B. NAT64-Umwege ins Heimnetz.
GLOBAL_IPV6 = ipaddress.ip_network("2000::/3")
INSIDE_MESSAGE = (
    "Diese Adresse zeigt ins eigene Netz oder auf diesen Rechner. Das rufe ich nicht ab."
)


class NetError(Exception):
    """Abruf geht nicht oder ist nicht erlaubt (deutsche Meldung ohne Seiteninhalt)."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status  # HTTP-Status, wenn die Seite selbst abgelehnt hat


@dataclass(frozen=True)
class Page:
    url: str  # nach Weiterleitungen
    content_type: str  # klein geschrieben, ohne Parameter
    charset: str | None
    body: bytes
    truncated: bool


Resolver = Callable[[str, int], list[str]]
# (Schema, Name, Port, geprüfte IP, Pfad mit Abfrage) -> (Status, Kopfzeilen klein, Körper)
Opener = Callable[[str, str, int, str, str], tuple[int, dict[str, str], bytes]]


def is_public(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        mapped = ip.ipv4_mapped or ip.sixtofour
        if mapped is not None:
            ip = mapped
        elif ip not in GLOBAL_IPV6:
            return False
    if ip.is_multicast or (isinstance(ip, ipaddress.IPv4Address) and ip in TAILNET):
        return False
    return ip.is_global


def system_resolver(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError):
        raise NetError("Die Adresse ist unbekannt (Name nicht gefunden).") from None
    return list(dict.fromkeys(str(info[4][0]) for info in infos))


def check_url(url: str, resolver: Resolver = system_resolver) -> tuple[str, str, int, str, str]:
    """(Schema, Name, Port, IP, Pfad) einer erlaubten Adresse, sonst NetError."""
    try:
        parts = urllib.parse.urlsplit(url.strip())
        port = parts.port
    except ValueError:
        raise NetError("Die Adresse ist ungültig.") from None
    scheme = parts.scheme.lower()
    if scheme not in PORTS:
        raise NetError("Nur Adressen mit http:// oder https:// sind erlaubt.")
    if parts.username or parts.password:
        raise NetError("Adressen mit Zugangsdaten rufe ich nicht ab.")
    host = (parts.hostname or "").rstrip(".")
    if not host:
        raise NetError("In der Adresse fehlt der Name der Seite.")
    if port is not None and port != PORTS[scheme]:
        raise NetError("Nur die üblichen Ports (80, 443) sind erlaubt.")
    port = PORTS[scheme]
    try:
        ipaddress.ip_address(host)
        addresses = [host]
    except ValueError:
        if host.lower() == "localhost" or host.lower().endswith(
            (".localhost", ".local", ".internal", ".lan", ".home.arpa")
        ):
            raise NetError(INSIDE_MESSAGE) from None
        addresses = resolver(host, port)
    if not addresses or not all(is_public(a) for a in addresses):
        raise NetError(INSIDE_MESSAGE)
    path = urllib.parse.urlunsplit(("", "", parts.path or "/", parts.query, ""))
    path = urllib.parse.quote(path, safe=URL_SAFE)  # "/wiki/Köln": Umlaute und Leerzeichen
    return scheme, host, port, addresses[0], path


class _PinnedHTTP(http.client.HTTPConnection):
    def __init__(self, host: str, ip: str, port: int) -> None:
        super().__init__(host, port, timeout=TIMEOUT_SECONDS)
        self._ip = ip

    def connect(self) -> None:
        self.sock = socket.create_connection((self._ip, self.port), TIMEOUT_SECONDS)


class _PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self, host: str, ip: str, port: int) -> None:
        self._tls = ssl.create_default_context()
        super().__init__(host, port, timeout=TIMEOUT_SECONDS, context=self._tls)
        self._ip = ip

    def connect(self) -> None:
        raw = socket.create_connection((self._ip, self.port), TIMEOUT_SECONDS)
        self.sock = self._tls.wrap_socket(raw, server_hostname=self.host)


def direct_open(
    scheme: str,
    host: str,
    port: int,
    ip: str,
    path: str,
    limit: int = MAX_BYTES,
    seconds: float = TOTAL_SECONDS,
) -> tuple[int, dict[str, str], bytes]:
    connection = (_PinnedHTTPS if scheme == "https" else _PinnedHTTP)(host, ip, port)
    late = threading.Event()
    timer: threading.Timer | None = None
    try:
        connection.connect()
        line = connection.sock

        def cut() -> None:
            late.set()
            with contextlib.suppress(OSError):
                line.shutdown(socket.SHUT_RDWR)

        timer = threading.Timer(seconds, cut)
        timer.daemon = True
        timer.start()
        connection.request(
            "GET",
            path,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": ACCEPT,
                "Accept-Encoding": "identity",
                "Accept-Language": "de,en;q=0.7",
            },
        )
        response = connection.getresponse()
        headers = {k.lower(): v for k, v in response.getheaders()}
        body = response.read(limit + 1)
        if late.is_set():
            raise NetError("Die Seite ist zu langsam.")
        return response.status, headers, body
    except (OSError, http.client.HTTPException):
        if late.is_set():
            raise NetError("Die Seite ist zu langsam.") from None
        raise NetError("Die Seite ist gerade nicht erreichbar.") from None
    finally:
        if timer is not None:
            timer.cancel()
        connection.close()


def _follow(url: str, resolver: Resolver, opener: Opener) -> tuple[str, dict[str, str], bytes]:
    """(Adresse, Kopfzeilen, Körper) nach Weiterleitungen; jede Station wird geprüft."""
    current = url.strip()
    for _ in range(MAX_REDIRECTS + 1):
        scheme, host, port, ip, path = check_url(current, resolver)
        status, headers, body = opener(scheme, host, port, ip, path)
        if status in (301, 302, 303, 307, 308):
            location = headers.get("location", "")
            if not location:
                raise NetError("Die Seite leitet weiter, nennt aber kein Ziel.")
            # Kopfzeilen kommen als Latin-1 an, gemeint ist meist UTF-8.
            location = urllib.parse.quote(location.encode("latin-1", "replace"), safe=URL_SAFE)
            current = urllib.parse.urljoin(current, location)
            continue
        if status >= 400:
            raise NetError(f"Die Seite antwortet mit Fehler {status}.", status)
        return current, headers, body
    raise NetError("Zu viele Weiterleitungen.")


def fetch(url: str, resolver: Resolver = system_resolver, opener: Opener = direct_open) -> Page:
    current, headers, body = _follow(url, resolver, opener)
    raw_type = headers.get("content-type", "text/html")
    content_type = raw_type.split(";", 1)[0].strip().lower()
    if not content_type.startswith(ALLOWED_TYPES):
        raise NetError("Diese Art von Datei lese ich nicht (nur Text, Webseiten und PDF).")
    charset = None
    for part in raw_type.split(";")[1:]:
        key, _, value = part.partition("=")
        if key.strip().lower() == "charset" and value.strip():
            charset = value.strip().strip('"').lower()
    truncated = len(body) > MAX_BYTES
    return Page(current, content_type, charset, body[:MAX_BYTES], truncated)


def download(
    url: str, limit: int, resolver: Resolver = system_resolver, opener: Opener | None = None
) -> bytes:
    """Datei bis `limit` Bytes, mit denselben Adressprüfungen. Zu groß ist ein Fehler, nie eine
    abgeschnittene Datei."""
    _, _, body = _follow(
        url, resolver, opener or partial(direct_open, limit=limit, seconds=DOWNLOAD_SECONDS)
    )
    if len(body) > limit:
        raise NetError(f"Die Datei ist größer als {limit // 1_000_000} MB.")
    return body
