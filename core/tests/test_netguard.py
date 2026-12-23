"""M5.6: Schutz für alle Webzugriffe (SSRF). Kein echtes Netz: Auflösen und Abrufen sind Attrappen."""

import pytest

from mcp_servers.web import netguard
from mcp_servers.web.netguard import NetError, check_url, fetch, is_public

PUBLIC = "93.184.216.34"


def resolver_for(table: dict[str, list[str]]) -> netguard.Resolver:
    def resolve(host: str, port: int) -> list[str]:
        del port
        if host not in table:
            raise NetError("Die Adresse ist unbekannt (Name nicht gefunden).")
        return table[host]

    return resolve


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.1.2.3",
        "172.16.0.5",
        "192.168.178.1",
        "169.254.169.254",  # Cloud-Metadaten
        "100.64.1.2",  # Tailnet
        "100.127.255.254",
        "0.0.0.0",
        "224.0.0.1",
        "255.255.255.255",
        "::1",
        "fc00::1",
        "fe80::1",
        "::ffff:127.0.0.1",  # IPv4 in IPv6 verpackt
        "::ffff:192.168.0.1",
        "2002:7f00:1::",  # 6to4 auf 127.0.0.1
        "64:ff9b::a00:1",  # NAT64 auf 10.0.0.1
        "::127.0.0.1",
        "::ffff:0:10.0.0.1",
        "fec0::1",
        "198.18.0.1",  # Benchmark-Netz
        "kein-ip",
    ],
)
def test_inside_addresses_are_not_public(address: str) -> None:
    assert not is_public(address)


@pytest.mark.parametrize("address", [PUBLIC, "1.1.1.1", "2606:4700:4700::1111"])
def test_public_addresses(address: str) -> None:
    assert is_public(address)


@pytest.mark.parametrize(
    ("url", "message"),
    [
        ("http://localhost/", "eigene Netz"),
        ("http://LOCALHOST./admin", "eigene Netz"),
        ("http://drucker.local/", "eigene Netz"),
        ("http://fritz.box.lan/", "eigene Netz"),
        ("http://nas.home.arpa/", "eigene Netz"),
        ("http://127.0.0.1/", "eigene Netz"),
        ("http://[::1]/", "eigene Netz"),
        ("http://169.254.169.254/latest/meta-data/", "eigene Netz"),
        ("http://100.100.1.1/", "eigene Netz"),
        ("http://rebind.example/", "eigene Netz"),  # Name zeigt (auch) nach innen
        ("https://example.com:8080/", "Ports"),
        ("https://nutzer:passwort@example.com/", "Zugangsdaten"),
        ("ftp://example.com/datei", "http"),
        ("file:///etc/passwd", "http"),
        ("javascript:alert(1)", "http"),
        ("https:///ohne-namen", "Name"),
        ("http://[::1/", "ungültig"),
        ("https://unbekannt.example/", "unbekannt"),
    ],
)
def test_blocked_urls(url: str, message: str) -> None:
    resolve = resolver_for({"example.com": [PUBLIC], "rebind.example": [PUBLIC, "10.0.0.7"]})
    with pytest.raises(NetError, match=message):
        check_url(url, resolve)


def test_allowed_url_pins_the_checked_address() -> None:
    resolve = resolver_for({"example.com": [PUBLIC]})
    assert check_url("https://Example.com/a?b=1#teil", resolve) == (
        "https",
        "example.com",
        443,
        PUBLIC,
        "/a?b=1",
    )
    assert check_url("http://example.com", resolve)[2:] == (80, PUBLIC, "/")
    assert check_url("https://example.com:443/", resolve)[2] == 443


class FakeWeb:
    """Antworten je (Name, Pfad); merkt sich, wohin verbunden wurde."""

    def __init__(self, replies: dict[tuple[str, str], tuple[int, dict[str, str], bytes]]) -> None:
        self.replies = replies
        self.calls: list[tuple[str, str, int, str, str]] = []

    def __call__(
        self, scheme: str, host: str, port: int, ip: str, path: str
    ) -> tuple[int, dict[str, str], bytes]:
        self.calls.append((scheme, host, port, ip, path))
        return self.replies[(host, path)]


RESOLVE = resolver_for({"example.com": [PUBLIC], "boese.example": [PUBLIC]})


def test_fetch_follows_redirects_and_reads_charset() -> None:
    web = FakeWeb(
        {
            ("example.com", "/alt"): (301, {"location": "/neu"}, b""),
            ("example.com", "/neu"): (
                200,
                {"content-type": 'text/html; charset="ISO-8859-1"'},
                "Grüße".encode("latin-1"),
            ),
        }
    )
    page = fetch("https://example.com/alt", RESOLVE, web)
    assert page.url == "https://example.com/neu"
    assert page.content_type == "text/html" and page.charset == "iso-8859-1"
    assert page.body.decode(page.charset) == "Grüße"
    assert [c[3] for c in web.calls] == [PUBLIC, PUBLIC]  # immer die geprüfte Adresse


def test_redirect_into_the_home_network_is_blocked() -> None:
    web = FakeWeb({("boese.example", "/"): (302, {"location": "http://192.168.178.1/admin"}, b"")})
    with pytest.raises(NetError, match="eigene Netz"):
        fetch("https://boese.example/", RESOLVE, web)
    assert len(web.calls) == 1  # das innere Ziel wurde nie angefragt


def test_too_many_redirects_and_errors() -> None:
    loop = FakeWeb({("example.com", "/"): (302, {"location": "/"}, b"")})
    with pytest.raises(NetError, match="Zu viele"):
        fetch("https://example.com/", RESOLVE, loop)
    assert len(loop.calls) == netguard.MAX_REDIRECTS + 1
    missing = FakeWeb({("example.com", "/"): (404, {}, b"")})
    with pytest.raises(NetError, match="404"):
        fetch("https://example.com/", RESOLVE, missing)
    nowhere = FakeWeb({("example.com", "/"): (302, {}, b"")})
    with pytest.raises(NetError, match="kein Ziel"):
        fetch("https://example.com/", RESOLVE, nowhere)


def test_only_text_like_content_and_size_limit() -> None:
    binary = FakeWeb({("example.com", "/x"): (200, {"content-type": "application/zip"}, b"PK")})
    with pytest.raises(NetError, match="Art von Datei"):
        fetch("https://example.com/x", RESOLVE, binary)
    big = b"a" * (netguard.MAX_BYTES + 1)
    huge = FakeWeb({("example.com", "/"): (200, {"content-type": "text/plain"}, big)})
    page = fetch("https://example.com/", RESOLVE, huge)
    assert page.truncated and len(page.body) == netguard.MAX_BYTES
    pdf = FakeWeb({("example.com", "/a.pdf"): (200, {"content-type": "application/pdf"}, b"%")})
    assert fetch("https://example.com/a.pdf", RESOLVE, pdf).content_type == "application/pdf"


def test_direct_open_connects_to_the_pinned_address_with_the_real_name() -> None:
    """Gegen DNS-Rebinding: verbunden wird mit der geprüften IP, der Host-Kopf bleibt der Name."""
    import http.server
    import threading

    seen: list[str] = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            seen.append(self.headers.get("Host", ""))
            body = b"<p>Hallo</p>"
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: object) -> None:
            del format, args

    httpd = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        port = httpd.server_address[1]
        status, headers, body = netguard.direct_open("http", "example.com", port, "127.0.0.1", "/")
    finally:
        httpd.shutdown()
        httpd.server_close()
    assert status == 200 and body == b"<p>Hallo</p>"
    assert headers["content-type"].startswith("text/html")
    assert seen == [f"example.com:{port}"]


def test_direct_open_reports_unreachable() -> None:
    with pytest.raises(NetError, match="nicht erreichbar"):
        netguard.direct_open("http", "example.com", 9, "127.0.0.1", "/")
