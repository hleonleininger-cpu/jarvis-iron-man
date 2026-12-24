"""Kaputte und langsame Seiten: sie dürfen nie die Recherche, die Wächter oder die Nachrichten
mitreißen. Ohne Netz; nur ein kleiner Server auf diesem Rechner."""

import socket
import threading
import time
from collections.abc import Iterator
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from mcp_servers.web import netguard, server
from mcp_servers.web.feeds import FeedError, parse_feed
from mcp_servers.web.netguard import NetError, Page, check_url
from mcp_servers.web.text import TextError, decode, html_text, pdf_text

NOW = datetime(2026, 12, 24, 8, 0, tzinfo=server.TZ)


@pytest.fixture(autouse=True)
def own_state(tmp_path: Path) -> None:
    server.configure(tmp_path / "berichte", tmp_path / "waechter.json")
    server._pending.clear()  # pyright: ignore[reportPrivateUsage]


def _public(_host: str, _port: int) -> list[str]:
    return ["93.184.216.34"]


@pytest.fixture
def dripping() -> Iterator[int]:
    """Ein Server, der alle 50 ms ein Byte schickt und nie fertig wird."""
    listener = socket.create_server(("127.0.0.1", 0))
    done = threading.Event()

    def serve() -> None:
        try:
            client, _ = listener.accept()
            client.sendall(b"HTTP/1.1 200 OK\r\nContent-Type: text/html\r\n\r\n")
            while not done.is_set():
                client.sendall(b"x")
                time.sleep(0.05)
        except OSError:
            pass

    threading.Thread(target=serve, daemon=True).start()
    yield listener.getsockname()[1]
    done.set()
    listener.close()


def test_a_dripping_page_ends_after_the_time_limit(dripping: int) -> None:
    started = time.monotonic()
    with pytest.raises(NetError, match="zu langsam"):
        netguard.direct_open("http", "example.com", dripping, "127.0.0.1", "/", 100, seconds=0.5)
    assert time.monotonic() - started < 3


@pytest.mark.parametrize(
    ("address", "path"),
    [
        ("https://de.wikipedia.org/wiki/Köln", "/wiki/K%C3%B6ln"),
        ("https://example.org/a b?q=grün", "/a%20b?q=gr%C3%BCn"),
        ("https://example.org/K%C3%B6ln?a=1&b=2%20", "/K%C3%B6ln?a=1&b=2%20"),
    ],
)
def test_umlauts_in_an_address_are_encoded_once(address: str, path: str) -> None:
    assert check_url(address, _public)[4] == path


def test_a_redirect_with_raw_umlauts_is_followed() -> None:
    raw = "/wiki/Köln".encode().decode("latin-1")  # so liefert http.client die Kopfzeile
    seen: list[str] = []

    def opener(
        scheme: str, host: str, port: int, ip: str, path: str
    ) -> tuple[int, dict[str, str], bytes]:
        del scheme, host, port, ip
        seen.append(path)
        return (301, {"location": raw}, b"") if len(seen) == 1 else (200, {}, b"da")

    assert netguard.fetch("https://example.org/", _public, opener).body == b"da"
    assert seen == ["/", "/wiki/K%C3%B6ln"]


def test_unknown_charsets_are_read_as_utf8() -> None:
    assert decode(b"abc", "undefined") == "abc"


def test_a_broken_pdf_is_a_readable_error(monkeypatch: pytest.MonkeyPatch) -> None:
    import pypdf

    def boom(_stream: object) -> None:
        raise AttributeError("kaputt")

    monkeypatch.setattr(pypdf, "PdfReader", boom)
    with pytest.raises(TextError, match="beschädigt"):
        pdf_text(b"%PDF-1.7")


def test_the_title_of_an_icon_is_not_the_title_of_the_page() -> None:
    page = b"<title>Grafikkarte</title><svg><title>Menue</title></svg><p>199 Euro</p>"
    assert html_text(page) == ("Grafikkarte", "199 Euro")


@pytest.mark.parametrize("encoding", ["shift_jis", "quatsch"])
def test_a_feed_with_a_strange_encoding_is_a_feed_error(encoding: str) -> None:
    with pytest.raises(FeedError):
        parse_feed(f'<?xml version="1.0" encoding="{encoding}"?><rss/>'.encode(), "x")


def test_entities_are_refused_in_utf16_too() -> None:
    bomb = '<?xml version="1.0" encoding="utf-16"?><!DOCTYPE a [<!ENTITY b "c">]><rss/>'
    with pytest.raises(FeedError):
        parse_feed(bomb.encode("utf-16"), "x")


def test_atom_takes_the_article_and_no_other_link() -> None:
    feed = (
        '<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Neu</title>'
        '<link rel="replies" href="https://e.org/kommentare"/>'
        '<link rel="alternate" href="https://e.org/artikel"/></entry></feed>'
    )
    assert parse_feed(feed.encode(), "x")[0].adresse == "https://e.org/artikel"


def test_impossible_dates_do_not_break_the_headlines() -> None:
    feed = (
        "<rss><channel><item><title>Neu</title><pubDate>9999-12-31T23:59:59Z</pubDate></item>"
        "</channel></rss>"
    )
    assert parse_feed(feed.encode(), "x")[0].zeit is None


def _html(text: str) -> Page:
    return Page("https://e.org/", "text/html", "utf-8", text.encode(), False)


def _use(monkeypatch: pytest.MonkeyPatch, *texts: str) -> None:
    left = list(texts)

    def fetch(url: str) -> Page:
        del url
        return _html(left.pop(0))

    monkeypatch.setattr(server, "fetcher", fetch)


def test_a_page_without_text_cannot_be_watched(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, "<script>app()</script>")
    result = server.watch_site_data("Karte", "https://e.org/", NOW)
    assert result["ok"] is False and result["grund"] == "empty"
    assert server.list_watches_data()["anzahl"] == 0


def test_a_moment_without_text_is_not_a_change(monkeypatch: pytest.MonkeyPatch) -> None:
    _use(monkeypatch, "<p>199 Euro</p>", "", "<p>199 Euro</p>")
    server.watch_site_data("Karte", "https://e.org/", NOW)
    assert server.check_watches(NOW + timedelta(hours=1)) == 0
    assert server.check_watches(NOW + timedelta(hours=2)) == 0
