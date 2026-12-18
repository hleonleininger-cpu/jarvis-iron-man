"""Seiten-Server: Namen, Adressprüfung, Tabs, Bildersuche. Kein Browser (Öffner wird ersetzt)."""

from collections.abc import Iterator

import pytest

from mcp_servers.seiten import server
from mcp_servers.seiten.server import (
    check_url,
    configure,
    open_images_data,
    open_site_data,
    open_tabs_data,
    site_key,
)


@pytest.fixture
def opened() -> Iterator[list[str]]:
    urls: list[str] = []

    def opener(url: str) -> bool:
        urls.append(url)
        return True

    configure([])
    server.set_opener(opener)
    server.TAB_DELAY_SECONDS = 0
    yield urls
    server.set_opener(None)


def test_site_key_ignores_app_word_and_punctuation() -> None:
    assert site_key("Schach-App") == "schach"
    assert site_key("die Schach App") == "dieschach"
    assert site_key("Chess.com") == "chesscom"
    assert site_key("App") == "app"  # nur ein Wort: nicht leer machen


def test_open_known_site(opened: list[str]) -> None:
    result = open_site_data("Netflix")
    assert result["ok"] is True
    assert opened == ["https://www.netflix.com"]
    assert open_site_data("Schach-App")["adresse"] == "https://www.chess.com"
    assert opened[-1] == "https://www.chess.com"


def test_unknown_site_is_not_found_and_opens_nothing(opened: list[str]) -> None:
    result = open_site_data("Zaubertrank")
    assert result["ok"] is False
    assert result["grund"] == "not_found"
    assert opened == []


def test_own_sites_from_config(opened: list[str]) -> None:
    configure(["Schule=https://schule.example/start"])
    assert open_site_data("Schule")["ok"] is True
    assert opened == ["https://schule.example/start"]
    with pytest.raises(ValueError):
        configure(["kaputt"])
    with pytest.raises(ValueError):
        configure(["Heim=http://192.168.1.5/"])


@pytest.mark.parametrize(
    "address",
    [
        "javascript:alert(1)",
        "file:///C:/Windows/win.ini",
        "http://localhost:8765/v1/stop",
        "http://127.0.0.1:8765",
        "http://192.168.0.1",
        "http://100.72.218.104:8765",
        "https://user:pass@beispiel.example/",
        "http://nas.local/",
        "",
        "https://beispiel.example/" + "a" * 900,
    ],
)
def test_unsafe_addresses_are_refused(address: str) -> None:
    result = check_url(address)
    assert isinstance(result, dict)
    assert result["ok"] is False


def test_https_is_assumed_without_scheme() -> None:
    assert check_url("beispiel.example/a?b=1") == "https://beispiel.example/a?b=1"


def test_open_tabs_opens_each_and_validates_all_first(opened: list[str]) -> None:
    result = open_tabs_data(["https://a.example", "https://b.example"])
    assert result["anzahl"] == 2
    assert opened == ["https://a.example", "https://b.example"]
    opened.clear()
    bad = open_tabs_data(["https://a.example", "http://localhost"])
    assert bad["ok"] is False
    assert opened == []  # nichts geöffnet, wenn eine Adresse nicht geht


def test_open_tabs_limits(opened: list[str]) -> None:
    assert open_tabs_data([])["ok"] is False
    assert open_tabs_data([f"https://s{i}.example" for i in range(9)])["ok"] is False
    assert opened == []


def test_open_images_builds_a_search_url(opened: list[str]) -> None:
    result = open_images_data("Audi A1 & Co")
    assert result["ok"] is True
    assert opened == ["https://www.google.com/search?tbm=isch&q=Audi+A1+%26+Co"]
    assert open_images_data("   ")["ok"] is False


def test_failing_browser_is_reported() -> None:
    configure([])
    server.set_opener(lambda _url: False)
    try:
        assert open_site_data("netflix")["grund"] == "failed"
        assert open_tabs_data(["https://a.example"])["grund"] == "failed"
    finally:
        server.set_opener(None)
