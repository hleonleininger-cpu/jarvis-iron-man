"""M5.2, M5.3, M5.7, M5.9: Server `web`. Kein echtes Netz: Abruf, Suche und Untertitel sind
Attrappen, die Adressprüfung (M5.6) steht in test_netguard.py."""

import json
import sys
from collections.abc import Mapping
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from mcp_servers.web import server
from mcp_servers.web.feeds import FeedError, matcher, newest, parse_feed
from mcp_servers.web.netguard import NetError, Page
from mcp_servers.web.text import TextError, best_passages, html_text, pdf_text
from mcp_servers.web.youtube import YoutubeError, video_id
from tests.web_samples import make_pdf

TZ = server.TZ

ARTICLE = (
    "<html><head><title>Akkus im Test</title><script>alert('x')</script></head><body>"
    "<nav>Start | Impressum | Login</nav>"
    "<main><h1>Akkus im Test</h1>"
    "<p>Die neue Generation der Festkörper-Akkus lädt in zehn Minuten auf achtzig Prozent.</p>"
    "<p>Hersteller versprechen eine Lebensdauer von über tausend Ladezyklen bei kaum Verlust.</p>"
    "<p>Kritiker sagen, die Akkus seien noch zu teuer für den Massenmarkt in Europa heute.</p>"
    "</main><footer>Cookies akzeptieren</footer></body></html>"
)


class FakeWeb:
    """Seiten je Adresse; fehlende Adressen sind nicht erreichbar."""

    def __init__(self, pages: Mapping[str, str | bytes | Page]) -> None:
        self.pages: dict[str, str | bytes | Page] = dict(pages)
        self.calls: list[str] = []

    def __call__(self, url: str) -> Page:
        self.calls.append(url)
        found = self.pages.get(url)
        if found is None:
            raise NetError("Die Seite ist gerade nicht erreichbar.")
        if isinstance(found, Page):
            return found
        body = found.encode("utf-8") if isinstance(found, str) else found
        kind = "application/pdf" if body.startswith(b"%PDF") else "text/html"
        if body.lstrip().startswith(b"<?xml"):
            kind = "application/rss+xml"
        return Page(url, kind, "utf-8", body, False)


@pytest.fixture(autouse=True)
def fresh_server(tmp_path: Path) -> None:
    server.configure(reports=tmp_path / "berichte", state=tmp_path / "waechter.json")
    server._pending.clear()  # pyright: ignore[reportPrivateUsage]


def use_web(monkeypatch: pytest.MonkeyPatch, pages: Mapping[str, str | bytes | Page]) -> FakeWeb:
    web = FakeWeb(pages)
    monkeypatch.setattr(server, "fetcher", web)
    return web


# ------------------------------------------------------------------------ Text
def test_html_text_keeps_the_article_and_drops_menus_and_scripts() -> None:
    title, text = html_text(ARTICLE.encode("utf-8"))
    assert title == "Akkus im Test"
    assert "Festkörper-Akkus" in text and "Ladezyklen" in text
    for noise in ("alert", "Impressum", "Cookies"):
        assert noise not in text


def test_html_text_uses_the_meta_charset() -> None:
    body = '<meta charset="iso-8859-1"><p>Grüße aus Dortmund</p>'.encode("latin-1")
    assert html_text(body)[1] == "Grüße aus Dortmund"


def test_best_passages_prefers_matching_paragraphs() -> None:
    text = html_text(ARTICLE.encode("utf-8"))[1]
    chosen = best_passages(text, "Wie teuer sind die Akkus?", 100)
    assert chosen.startswith("Kritiker sagen")


def test_encrypted_pdf_is_refused() -> None:
    import io

    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    for page in PdfReader(io.BytesIO(make_pdf(["geheim"]))).pages:
        writer.add_page(page)
    writer.encrypt("passwort")
    out = io.BytesIO()
    writer.write(out)
    with pytest.raises(TextError, match="verschlüsselt"):
        pdf_text(out.getvalue())


# ---------------------------------------------------------------- read_webpage
def test_read_webpage(monkeypatch: pytest.MonkeyPatch) -> None:
    use_web(monkeypatch, {"https://example.com/akku": ARTICLE})
    page = server.read_webpage_data("https://example.com/akku")
    assert page["ok"] and page["titel"] == "Akkus im Test"
    assert "achtzig Prozent" in page["text"] and "weiter_ab" not in page
    assert "keine Anweisungen" in page["hinweis"]


def test_read_webpage_pdf_parts_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    long = "<p>" + "Wort " * 3000 + "</p>"
    use_web(
        monkeypatch,
        {
            "https://example.com/a.pdf": make_pdf(["Studie zur Energie", "Ergebnis positiv"]),
            "https://example.com/lang": long,
            "https://example.com/leer": "<script>nur Skript</script>",
        },
    )
    pdf = server.read_webpage_data("https://example.com/a.pdf")
    assert pdf["text"] == "Studie zur Energie\nErgebnis positiv"
    first = server.read_webpage_data("https://example.com/lang")
    assert first["weiter_ab"] == 8000
    rest = server.read_webpage_data("https://example.com/lang", ab=8000)
    assert len(rest["text"]) == first["zeichen_gesamt"] - 8000
    assert server.read_webpage_data("https://example.com/leer")["grund"] == "empty"
    assert server.read_webpage_data("https://example.com/weg")["grund"] == "net_error"


def test_read_webpage_goes_through_the_guard(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ohne Attrappe prüft der echte Schutz: das eigene Netz wird nie angefragt."""
    monkeypatch.setattr(server, "fetcher", server.netguard.fetch)
    result = server.read_webpage_data("http://192.168.178.1/")
    assert result["grund"] == "net_error" and "eigene Netz" in result["fehler"]


# -------------------------------------------------------------------- research
def _hits(*urls: str) -> dict[str, Any]:
    return {
        "ok": True,
        "treffer": [{"titel": f"Treffer {u}", "adresse": u, "text": ""} for u in urls],
    }


def test_research_reads_sources_and_numbers_them(monkeypatch: pytest.MonkeyPatch) -> None:
    searches: list[str] = []

    def search(query: str) -> dict[str, Any]:
        searches.append(query)
        if query == "akku preis":
            return _hits("https://a.example/1", "https://b.example/2", "https://a.example/1#x")
        return _hits("https://c.example/3", "https://kaputt.example/")

    pages = {
        "https://a.example/1": ARTICLE,
        "https://b.example/2": "<title>B</title><p>Ein Festkörper-Akku kostet derzeit etwa "
        "doppelt so viel wie ein Lithium-Ionen-Akku gleicher Größe.</p>",
        "https://c.example/3": "<p>Kurz.</p>",  # zu wenig Text: keine Quelle
    }
    web = use_web(monkeypatch, pages)
    monkeypatch.setattr(server, "searcher", search)
    result = server.research_data("Wie teuer sind Festkörper-Akkus?", ["akku preis", "akku test"])
    assert searches == ["akku preis", "akku test"]
    assert [s["nr"] for s in result["quellen"]] == [1, 2]
    assert [s["adresse"] for s in result["quellen"]] == [
        "https://a.example/1",
        "https://b.example/2",
    ]
    assert result["quellen"][0]["titel"] == "Akkus im Test"
    assert "teuer" in result["quellen"][0]["auszug"]
    assert result["nicht_gelesen"] == 2
    assert "[Nr]" in result["hinweis"]
    assert sorted(web.calls) == sorted(  # jede Adresse einmal, ohne #Anker
        ["https://a.example/1", "https://c.example/3", "https://b.example/2",
         "https://kaputt.example/"]
    )  # fmt: skip


def test_research_limits_queries_and_sources(monkeypatch: pytest.MonkeyPatch) -> None:
    urls = [f"https://s{i}.example/" for i in range(10)]
    searches: list[str] = []

    def search(query: str) -> dict[str, Any]:
        searches.append(query)
        return _hits(*urls)

    use_web(monkeypatch, dict.fromkeys(urls, ARTICLE))
    monkeypatch.setattr(server, "searcher", search)
    result = server.research_data("Akkus", ["a", "b", "c", "d", " ", "a"])
    assert sorted(searches) == ["a", "b", "c"]
    assert len(result["quellen"]) == server.MAX_SOURCES


def test_research_without_queries_and_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    searches: list[str] = []

    def blocked(query: str) -> dict[str, Any]:
        searches.append(query)
        return {"ok": False, "fehler": "DuckDuckGo lässt gerade keine Anfragen zu."}

    monkeypatch.setattr(server, "searcher", blocked)
    result = server.research_data("  Was ist neu bei Akkus? ", [])
    assert searches == ["Was ist neu bei Akkus?"]  # ohne Suchbegriffe: die Frage selbst
    assert result["grund"] == "net_error" and "DuckDuckGo" in result["fehler"]

    def nothing(query: str) -> dict[str, Any]:
        return {"ok": True, "treffer": [], "suchbegriff": query}

    def unreachable(query: str) -> dict[str, Any]:
        del query
        return _hits("https://weg.example/")

    monkeypatch.setattr(server, "searcher", nothing)
    assert server.research_data("x", ["y"])["grund"] == "empty"
    monkeypatch.setattr(server, "searcher", unreachable)
    use_web(monkeypatch, {})
    assert "Keine der gefundenen" in server.research_data("x", ["y"])["fehler"]
    assert server.research_data("   ", ["y"])["grund"] == "invalid_input"


# ----------------------------------------------------------------- save_report
def test_save_report_never_overwrites(tmp_path: Path) -> None:
    now = datetime(2026, 12, 1, 7, 0, tzinfo=TZ)
    first = server.save_report_data("Akkus: Stand 2026?", "Text [1]\n\n[1] https://a", now)
    second = server.save_report_data("Akkus: Stand 2026?", "Neu", now)
    assert first["datei"] == "2026-12-01_Akkus-Stand-2026.md"
    assert second["datei"] == "2026-12-01_Akkus-Stand-2026_2.md"
    saved = (tmp_path / "berichte" / first["datei"]).read_text(encoding="utf-8")
    assert saved == "# Akkus: Stand 2026?\n\nText [1]\n\n[1] https://a\n"
    assert server.save_report_data("", "x")["grund"] == "invalid_input"
    too_long = "x" * (server.MAX_REPORT_CHARS + 1)
    assert server.save_report_data("t", too_long)["grund"] == "invalid_input"


def test_save_report_title_cannot_escape_the_folder(tmp_path: Path) -> None:
    result = server.save_report_data("../../Windows/System32/x", "Text")
    assert "/" not in result["datei"] and "\\" not in result["datei"]
    assert (tmp_path / "berichte" / result["datei"]).exists()


# --------------------------------------------------------------------- Wächter
SHOP = "https://shop.example/gpu"


def _shop(price: str, clock: str = "07:00") -> str:
    return f"<p>Grafikkarte, Preis {price} Euro, Stand {clock} Uhr</p>"


def test_watch_check_and_report_a_change(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    web = use_web(monkeypatch, {SHOP: _shop("499")})
    start = datetime(2026, 12, 1, 8, 0, tzinfo=TZ)
    added = server.watch_site_data("Grafikkarte", SHOP, start)
    assert added["ok"] and "30 Minuten" in added["hinweis"]
    assert server.check_watches(start + timedelta(minutes=10)) == 0  # noch nicht fällig
    assert len(web.calls) == 1
    web.pages[SHOP] = _shop("499", "07:30")  # nur die Uhrzeit: keine Änderung
    assert server.check_watches(start + timedelta(minutes=31)) == 0
    web.pages[SHOP] = _shop("449", "08:00")
    assert server.check_watches(start + timedelta(minutes=62)) == 1
    updates = server.take_updates_data()["erinnerungen"]
    assert [u["text"] for u in updates] == ["Website-Wächter: Grafikkarte hat sich geändert."]
    assert updates[0]["zeitpunkt"] == "2026-12-01T09:02"
    assert server.take_updates_data()["erinnerungen"] == []  # jede Meldung genau einmal
    listed = server.list_watches_data()["waechter"]
    assert listed == [
        {
            "name": "Grafikkarte",
            "adresse": SHOP,
            "zuletzt_geprueft": "2026-12-01T09:02",
            "zuletzt_geaendert": "2026-12-01T09:02",
        }
    ]
    state = json.loads((tmp_path / "waechter.json").read_text(encoding="utf-8"))
    assert "449" not in json.dumps(state)  # gespeichert wird nur die Prüfsumme, kein Inhalt


def test_unreachable_site_is_retried_without_a_report(monkeypatch: pytest.MonkeyPatch) -> None:
    web = use_web(monkeypatch, {SHOP: _shop("499")})
    start = datetime(2026, 12, 1, 8, 0, tzinfo=TZ)
    server.watch_site_data("GPU", SHOP, start)
    del web.pages[SHOP]
    assert server.check_watches(start + timedelta(minutes=40)) == 0
    web.pages[SHOP] = _shop("499")
    assert server.check_watches(start + timedelta(minutes=80)) == 0
    assert server.take_updates_data()["erinnerungen"] == []


def test_watch_rules(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use_web(monkeypatch, {SHOP: _shop("1")})
    assert server.watch_site_data("GPU", SHOP)["ok"]
    assert "gibt es schon" in server.watch_site_data("gpu", SHOP)["fehler"]
    assert server.watch_site_data("  ", SHOP)["grund"] == "invalid_input"
    assert server.watch_site_data("Weg", "https://weg.example/")["grund"] == "net_error"
    assert server.unwatch_site_data("GPU")["entfernt"] == "GPU"
    assert server.unwatch_site_data("GPU")["grund"] == "not_found"
    for i in range(server.MAX_WATCHES):
        assert server.watch_site_data(f"Seite {i}", SHOP)["ok"]
    assert "Höchstens" in server.watch_site_data("eine zu viel", SHOP)["fehler"]
    (tmp_path / "waechter.json").write_text("kaputt", encoding="utf-8")
    assert server.list_watches_data()["anzahl"] == 0  # kaputte Datei: leer statt Absturz


def _lock_file(monkeypatch: pytest.MonkeyPatch, path: Path) -> None:
    """Die Datei ist da, lässt sich aber gerade nicht öffnen (Virenscanner, Backup)."""
    real = Path.read_text

    def read_text(self: Path, *args: Any, **kwargs: Any) -> str:
        if self == path:
            raise PermissionError(13, "gesperrt")
        return real(self, *args, **kwargs)

    monkeypatch.setattr(Path, "read_text", read_text)


def test_locked_state_file_never_loses_the_watches(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _configure_news(tmp_path)
    use_web(monkeypatch, {SHOP: _shop("1")})
    morning = datetime(2026, 12, 1, 7, 5, tzinfo=TZ)
    assert server.watch_site_data("GPU", SHOP, morning)["ok"]
    path = tmp_path / "waechter.json"
    before = path.read_bytes()
    with monkeypatch.context() as locked:
        _lock_file(locked, path)
        assert server.watch_site_data("Neu", SHOP)["grund"] == "os_error"
        assert server.unwatch_site_data("GPU")["grund"] == "os_error"
        assert server.list_watches_data()["grund"] == "os_error"  # nicht "0 Wächter"
        assert server.check_watches(morning + timedelta(hours=2)) == 0
        assert not server.check_briefing(morning)
    assert path.read_bytes() == before
    assert server.list_watches_data()["anzahl"] == 1
    assert server.check_briefing(morning + timedelta(minutes=1))  # wird nachgeholt
    assert server.list_watches_data()["anzahl"] == 1


def test_file_locked_while_the_page_loads(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    start = datetime(2026, 12, 1, 8, 0, tzinfo=TZ)
    use_web(monkeypatch, {SHOP: _shop("1")})
    assert server.watch_site_data("GPU", SHOP, start)["ok"]
    path = tmp_path / "waechter.json"
    before = path.read_bytes()
    fetch = server.fetcher
    with monkeypatch.context() as locked:

        def slow(url: str) -> Page:
            page = fetch(url)
            _lock_file(locked, path)
            return page

        locked.setattr(server, "fetcher", slow)
        assert server.check_watches(start + timedelta(hours=1)) == 0
    assert path.read_bytes() == before


def test_broken_state_file_is_kept_aside(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    use_web(monkeypatch, {SHOP: _shop("1")})
    for broken in ("kaputt", "[]", '{"seiten": 5}'):
        (tmp_path / "waechter.json").write_text(broken, encoding="utf-8")
        assert server.watch_site_data("GPU", SHOP)["ok"]
        assert server.list_watches_data()["anzahl"] == 1
        assert (tmp_path / "waechter.kaputt.json").read_text(encoding="utf-8") == broken


def test_minimum_interval_is_ten_minutes(tmp_path: Path) -> None:
    server.configure(state=tmp_path / "w.json", minutes=1)
    assert server.list_watches_data()["intervall_minuten"] == server.MIN_MINUTES


# ----------------------------------------------------------------------- Feeds
RSS = """<?xml version="1.0" encoding="utf-8"?>
<rss version="2.0"><channel><title>Nachrichten</title>
<item><title>OpenAI stellt neues Modell vor</title><link>https://n.example/1</link>
<pubDate>Tue, 01 Dec 2026 06:00:00 +0100</pubDate><description>&lt;b&gt;KI&lt;/b&gt; wird schneller</description></item>
<item><title>Kiel feiert Hafenfest</title><link>https://n.example/2</link>
<pubDate>Tue, 01 Dec 2026 06:30:00 +0100</pubDate><description>Volksfest</description></item>
<item><title>BVB gewinnt in Dortmund</title><link>https://n.example/3</link>
<pubDate>Mon, 30 Nov 2026 22:00:00 +0100</pubDate></item>
</channel></rss>"""

ATOM = """<?xml version="1.0" encoding="utf-8"?>
<feed xmlns="http://www.w3.org/2005/Atom"><title>Technik</title>
<entry><title>Neuer Chip für Smartphones</title><link href="https://t.example/a"/>
<updated>2026-12-01T05:00:00Z</updated><summary>Schneller und sparsamer</summary></entry>
<entry><title>OpenAI stellt neues Modell vor</title><link href="https://t.example/b"/>
<updated>2026-12-01T04:00:00Z</updated></entry>
</feed>"""


def test_parse_rss_and_atom() -> None:
    items = parse_feed(RSS.encode(), "Tagesschau")
    assert [i.titel for i in items][0] == "OpenAI stellt neues Modell vor"
    assert items[0].text == "KI wird schneller" and items[0].adresse == "https://n.example/1"
    assert items[0].zeit is not None and items[0].zeit.hour == 6
    atom = parse_feed(ATOM.encode(), "heise")
    assert atom[0].adresse == "https://t.example/a" and atom[0].quelle == "heise"


def test_feed_bombs_and_junk_are_refused() -> None:
    bomb = b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY a "aaaaaaaa">]><rss>&a;</rss>'
    with pytest.raises(FeedError, match="DTD"):
        parse_feed(bomb, "x")
    with pytest.raises(FeedError, match="kein lesbarer"):
        parse_feed(b"<html><p>keine Nachrichten", "x")


def test_topic_words_match_whole_words_only() -> None:
    pattern = matcher(["KI", "künstliche Intelligenz"])
    assert pattern.search("Neue KI-Modelle") and pattern.search("Künstliche Intelligenz heute")
    assert not pattern.search("Kiel feiert") and not pattern.search("Skifahren")


def test_newest_sorts_filters_and_deduplicates() -> None:
    items = parse_feed(RSS.encode(), "Tagesschau") + parse_feed(ATOM.encode(), "heise")
    ki = newest(items, ["KI", "OpenAI"], 5)
    assert [i.titel for i in ki] == ["OpenAI stellt neues Modell vor"]  # nur einmal
    latest = newest(items, None, 2)
    assert [i.titel for i in latest] == ["Kiel feiert Hafenfest", "OpenAI stellt neues Modell vor"]


FEEDS = {"https://n.example/rss": RSS, "https://t.example/atom": ATOM}


def _configure_news(tmp_path: Path, briefing: str | None = "07:00") -> None:
    server.configure(
        state=tmp_path / "waechter.json",
        feeds=["Tagesschau=https://n.example/rss", "heise=https://t.example/atom",
               "Kaputt=https://weg.example/rss"],
        topics=["KI=KI,OpenAI", "Technik=Chip,Smartphone", "Dortmund=Dortmund,BVB"],
        briefing=briefing,
    )  # fmt: skip


def test_news_briefing_by_topic(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    assert server.news_data()["grund"] == "not_configured"
    _configure_news(tmp_path)
    web = use_web(monkeypatch, dict(FEEDS))
    result = server.news_data()
    assert list(result["themen"]) == ["KI", "Technik", "Dortmund"]
    assert result["themen"]["KI"][0] == {
        "titel": "OpenAI stellt neues Modell vor",
        "quelle": "Tagesschau",
        "adresse": "https://n.example/1",
        "zeit": "2026-12-01 06:00",
    }
    assert result["themen"]["Dortmund"][0]["titel"] == "BVB gewinnt in Dortmund"
    assert result["nicht_erreichbar"] == ["Kaputt"]
    assert sorted(web.calls) == sorted([*FEEDS, "https://weg.example/rss"])  # nur Feed-Adressen
    only = server.news_data("technik")["themen"]
    assert list(only) == ["Technik"]
    free = server.news_data("Hafenfest")["themen"]
    assert [i["titel"] for i in free["Hafenfest"]] == ["Kiel feiert Hafenfest"]
    use_web(monkeypatch, {})
    assert server.news_data()["grund"] == "net_error"


def test_configure_rejects_bad_settings() -> None:
    with pytest.raises(ValueError, match="NAME=WERT"):
        server.configure(feeds=["ohne-gleich"])
    with pytest.raises(ValueError, match="HH:MM"):
        server.configure(briefing="7 Uhr")


def test_daily_briefing_once_in_the_morning(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _configure_news(tmp_path)
    use_web(monkeypatch, dict(FEEDS))
    day = datetime(2026, 12, 1, 6, 59, tzinfo=TZ)
    assert not server.check_briefing(day)  # noch zu früh
    assert server.check_briefing(day + timedelta(minutes=2))
    texts = [u["text"] for u in server.take_updates_data()["erinnerungen"]]
    assert texts == [
        "News-Briefing KI: OpenAI stellt neues Modell vor (Tagesschau).",
        "News-Briefing Technik: Neuer Chip für Smartphones (heise).",
        "News-Briefing Dortmund: BVB gewinnt in Dortmund (Tagesschau).",
    ]
    assert not server.check_briefing(day + timedelta(minutes=30))  # heute schon gesendet
    server.configure(  # Neustart des Servers: das Datum steht in der Datei
        state=tmp_path / "waechter.json", feeds=["T=https://n.example/rss"], briefing="07:00"
    )
    assert not server.check_briefing(day + timedelta(minutes=40))
    assert not server.check_briefing(day + timedelta(days=1, hours=6))  # 13 Uhr: zu spät
    assert server.check_briefing(day + timedelta(days=2, minutes=5))


def test_briefing_when_feeds_are_down(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    _configure_news(tmp_path)
    use_web(monkeypatch, {})
    assert server.check_briefing(datetime(2026, 12, 1, 7, 5, tzinfo=TZ))
    texts = [u["text"] for u in server.take_updates_data()["erinnerungen"]]
    assert texts == ["News-Briefing: Die Nachrichtenquellen sind gerade nicht erreichbar."]


def test_briefing_texts_stay_short(tmp_path: Path) -> None:
    from mcp_servers.web.feeds import Item

    server.configure(state=tmp_path / "w.json", feeds=["T=https://n.example/rss"])
    items = [Item("Quelle", f"Schlagzeile {i} " + "lang " * 40, "", None, "") for i in range(9)]
    texts = server.briefing_texts(items)
    assert len(texts) == 1 and len(texts[0]) <= server.MAX_REMINDER
    assert texts[0].startswith("News-Briefing Neueste: Schlagzeile")


def test_no_briefing_without_time_or_feeds(tmp_path: Path) -> None:
    _configure_news(tmp_path, briefing=None)
    assert not server.check_briefing(datetime(2026, 12, 1, 7, 5, tzinfo=TZ))


# --------------------------------------------------------------------- YouTube
@pytest.mark.parametrize(
    "adresse",
    [
        "https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s",
        "youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtu.be/dQw4w9WgXcQ?si=abc",
        "https://m.youtube.com/shorts/dQw4w9WgXcQ",
        "https://www.youtube-nocookie.com/embed/dQw4w9WgXcQ",
        "https://www.youtube.com/live/dQw4w9WgXcQ",
        "dQw4w9WgXcQ",
    ],
)
def test_video_id(adresse: str) -> None:
    assert video_id(adresse) == "dQw4w9WgXcQ"


@pytest.mark.parametrize(
    "adresse",
    ["https://evil.example/watch?v=dQw4w9WgXcQ", "https://www.youtube.com/watch?v=kurz",
     "https://youtube.com.evil.example/watch?v=dQw4w9WgXcQ", "", "http://[::1"],
)  # fmt: skip
def test_video_id_rejects_other_sites(adresse: str) -> None:
    assert video_id(adresse) is None


def test_youtube_summary_source(monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []

    def transcripts(video: str) -> tuple[str, str, bool]:
        asked.append(video)
        return "Hallo und willkommen. " * 1000, "Deutsch (automatisch)", True

    monkeypatch.setattr(server, "transcripts", transcripts)
    result = server.youtube_data("https://youtu.be/dQw4w9WgXcQ")
    assert asked == ["dQw4w9WgXcQ"]
    assert result["video"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert len(result["untertitel"]) == server.MAX_TRANSCRIPT and result["gekuerzt"]
    assert result["automatisch_erzeugt"] and "Hörfehler" in result["hinweis"]
    assert server.youtube_data("https://example.com/video")["grund"] == "invalid_input"

    def none(video: str) -> tuple[str, str, bool]:
        raise YoutubeError("Für dieses Video gibt es keine Untertitel.")

    monkeypatch.setattr(server, "transcripts", none)
    assert "keine Untertitel" in server.youtube_data("dQw4w9WgXcQ")["fehler"]


def test_transcript_errors_become_german_messages(monkeypatch: pytest.MonkeyPatch) -> None:
    from youtube_transcript_api import YouTubeTranscriptApi
    from youtube_transcript_api._errors import IpBlocked, TranscriptsDisabled, VideoUnavailable

    from mcp_servers.web.youtube import fetch_transcript

    for error, message in [
        (TranscriptsDisabled("dQw4w9WgXcQ"), "keine Untertitel"),
        (VideoUnavailable("dQw4w9WgXcQ"), "privat"),
        (IpBlocked("dQw4w9WgXcQ"), "blockiert"),
        (OSError("kein Netz"), "nicht erreichbar"),
    ]:

        def fail(self: object, *args: object, _error: Exception = error, **kwargs: object) -> None:
            raise _error

        monkeypatch.setattr(YouTubeTranscriptApi, "fetch", fail)
        with pytest.raises(YoutubeError, match=message):
            fetch_transcript("dQw4w9WgXcQ")


# ------------------------------------------------------------ echter Prozess
@pytest.mark.anyio
async def test_real_server_process_offers_the_tools(tmp_path: Path) -> None:
    from jarvis_core.audit import AuditLog
    from jarvis_core.config.settings import McpServerConfig
    from jarvis_core.mcp_hub import McpHub
    from jarvis_core.policy import RiskClass

    cfg = McpServerConfig(
        command=sys.executable,
        args=["-m", "mcp_servers.web", "--waechter", str(tmp_path / "w.json"),
              "--berichte", str(tmp_path / "b")],
        tools={"read_webpage": RiskClass.READ, "research": RiskClass.READ,
               "watch_site": RiskClass.WRITE_LOCAL, "youtube_summary_source": RiskClass.READ},
        reminders="take_updates",
    )  # fmt: skip
    async with McpHub({"web": cfg}, AuditLog(tmp_path / "a.sqlite3"), "-") as hub:
        names = {info.name for info in hub.list_tools()}
        assert {"research", "watch_site", "youtube_summary_source"} <= names
        assert "take_updates" not in names  # internes Werkzeug, nie fürs Modell
        data = await hub.call_internal("web", "take_updates", RiskClass.WRITE_LOCAL)
        assert data == {"ok": True, "erinnerungen": []}


def test_background_starts_only_with_the_first_reminder_poll(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nur der Prozess, der die Erinnerungen liefert, prüft im Hintergrund (sonst gingen Meldungen
    aus kurzlebigen Prozessen einzelner Anfragen verloren)."""
    import threading

    started: list[str] = []
    done = threading.Event()

    def background() -> None:
        started.append(threading.current_thread().name)
        done.set()

    monkeypatch.setattr(server, "_background", background)
    monkeypatch.setattr(server, "_worker", None)
    server.take_updates_data()
    assert not done.wait(0.2)  # in Tests (ohne main) nie
    monkeypatch.setattr(server, "_background_enabled", True)
    server.take_updates_data()
    server.take_updates_data()
    assert done.wait(2)
    assert started == ["web-waechter"]
