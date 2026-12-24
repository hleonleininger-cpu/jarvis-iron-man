"""Seiten-Server: Namen, Adressprüfung, Tabs, Bildersuche. Kein Browser (Öffner wird ersetzt)."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest

from mcp_servers.seiten import server
from mcp_servers.seiten.server import (
    check_url,
    configure,
    open_images_data,
    open_preview_data,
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
        "http://nas.local./",
        "http://localhost.:8765",
        # Andere Schreibweisen von 127.0.0.1 und 192.168.1.1: der Browser löst sie auf.
        "http://127.1:8765",
        "http://2130706433/",
        "http://0x7f.1/",
        "http://192.168.257/",
        "http://127.0.0.1./",
        "http://127。0。0。1/",
        "http://１２７.0.0.1/",
        "http://[::ffff:127.0.0.1]/",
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


def _job(base: Path, files: dict[str, str], name: str = "0123abcd") -> str:
    work = base / name / "arbeit"
    for rel, text in files.items():
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text(text, encoding="utf-8")
    work.mkdir(parents=True, exist_ok=True)
    return name


def test_preview_opens_plain_index_but_never_guesses_a_build(
    opened: list[str], tmp_path: Path
) -> None:
    server.set_preview_base(str(tmp_path))
    try:
        plain = _job(tmp_path, {"index.html": "<h1>Hallo</h1>"}, "0123abcd")
        result = open_preview_data(plain)
        assert result["ok"] is True
        assert opened and opened[0].startswith("file:///") and opened[0].endswith("/index.html")
        opened.clear()
        built = _job(tmp_path, {"index.html": "x", "package.json": "{}"}, "1123abcd")
        assert open_preview_data(built)["grund"] == "needs_build"
        both = _job(
            tmp_path, {"index.html": "x", "package.json": "{}", "dist/index.html": "y"}, "2123abcd"
        )
        assert open_preview_data(both)["ok"] is True
        assert opened[-1].endswith("/dist/index.html")
        assert open_preview_data(_job(tmp_path, {"a.txt": "x"}, "3123abcd"))["grund"] == "not_found"
    finally:
        server.set_preview_base(None)


def test_preview_finds_the_site_in_its_own_folder(opened: list[str], tmp_path: Path) -> None:
    server.set_preview_base(str(tmp_path))
    try:
        job = _job(tmp_path, {"schule/index.html": "a", "README.md": "x", ".git/index.html": "g"})
        assert open_preview_data(job)["ok"] is True
        assert opened[-1].endswith("/schule/index.html")
        later = tmp_path / job / "arbeit" / "neu" / "index.html"
        later.parent.mkdir()
        later.write_text("b", encoding="utf-8")
        os.utime(later, (later.stat().st_atime, later.stat().st_mtime + 100))
        assert open_preview_data(job)["ok"] is True
        assert opened[-1].endswith("/neu/index.html")  # der neueste Ordner
        shop = _job(tmp_path, {"package.json": "{}", "src/index.html": "x"}, "4123abcd")
        assert open_preview_data(shop)["grund"] == "needs_build"  # nie raten
    finally:
        server.set_preview_base(None)


def test_preview_rejects_bad_ids_and_missing_setup(opened: list[str], tmp_path: Path) -> None:
    assert open_preview_data("0123abcd")["grund"] == "not_found"  # nicht eingerichtet
    server.set_preview_base(str(tmp_path))
    try:
        for bad in ("../x", "0123ABCD", "abc", "0123abcd/../..", ""):
            assert open_preview_data(bad)["ok"] is False, bad
        assert open_preview_data("deadbeef")["grund"] == "not_found"
        assert opened == []
    finally:
        server.set_preview_base(None)


FEED = """<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015" xmlns="http://www.w3.org/2005/Atom">
<title>Terra X</title><entry><yt:videoId>abcDEF12345</yt:videoId><title>Neue Folge</title></entry>
<entry><yt:videoId>zzzzzzzzzzz</yt:videoId><title>Alt</title></entry></feed>"""


@pytest.fixture
def youtube(opened: list[str]) -> Iterator[list[str]]:
    fetched: list[str] = []

    def fetcher(url: str) -> str:
        fetched.append(url)
        if "feeds/videos.xml" in url:
            return FEED
        return 'x"channelId":"UCabcdefghijklmnopqrstuv"y'

    server.set_fetcher(fetcher)
    yield fetched
    server.set_fetcher(None)


def test_youtube_search_only_opens_the_search(opened: list[str]) -> None:
    result = server.youtube_open_data("Schach & Co")
    assert result["ok"] is True and "Suche" in result["erledigt"]
    assert opened == ["https://www.youtube.com/results?search_query=Schach+%26+Co"]
    assert server.youtube_open_data("  ")["ok"] is False


def test_youtube_latest_opens_the_newest_video_of_the_channel(
    opened: list[str], youtube: list[str]
) -> None:
    result = server.youtube_open_data("Terra X", neuestes=True)
    assert result["ok"] is True and result["titel"] == "Neue Folge"
    assert "Terra X" in result["erledigt"]
    assert opened == ["https://www.youtube.com/watch?v=abcDEF12345"]
    assert any("videos.xml?channel_id=UCabcdefghijklmnopqrstuv" in url for url in youtube)


def test_youtube_latest_admits_an_unsure_channel(opened: list[str], youtube: list[str]) -> None:
    result = server.youtube_open_data("Anderer Kanal", neuestes=True)
    assert result["ok"] is True and result["unsicher"] is True
    assert "nicht sicher" in result["erledigt"] and "startet nicht von selbst" in result["erledigt"]
    assert opened == ["https://www.youtube.com/results?search_query=Anderer+Kanal"]


def test_youtube_latest_without_network_falls_back_to_the_search(opened: list[str]) -> None:
    def broken(url: str) -> str:
        raise OSError("kein Netz")

    server.set_fetcher(broken)
    try:
        result = server.youtube_open_data("Terra X", neuestes=True)
    finally:
        server.set_fetcher(None)
    assert result["unsicher"] is True
    assert opened == ["https://www.youtube.com/results?search_query=Terra+X"]


def test_youtube_latest_prefers_the_exact_channel_name(opened: list[str]) -> None:
    first, second = "UC" + "a" * 22, "UC" + "b" * 22

    def fetcher(url: str) -> str:
        if first in url:
            return FEED.replace("<title>Terra X</title>", "<title>Terra X History</title>")
        if second in url:
            return FEED.replace("abcDEF12345", "exact_12345")
        return f'"channelId":"{first}" "channelId":"{second}"'

    server.set_fetcher(fetcher)
    try:
        result = server.youtube_open_data("Terra X", neuestes=True)
    finally:
        server.set_fetcher(None)
    assert result["kanal"] == "Terra X"
    assert opened == ["https://www.youtube.com/watch?v=exact_12345"]
