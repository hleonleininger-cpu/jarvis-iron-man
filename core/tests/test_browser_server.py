"""Browser (M5.5): Serverlogik mit Attrappe, Schutzregeln und ein echter Chromium-Lauf.

Der echte Lauf braucht einen installierten Chromium (`jarvis browser setup`); fehlt er, wird er
übersprungen. Er läuft gegen einen lokalen Testserver und mit gelockerter Adressprüfung, nur
im Test; der Server selbst prüft immer mit netguard.
"""

import http.server
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest

from mcp_servers.browser import server
from mcp_servers.browser.driver import BrowserError, Element, PlaywrightDriver, Snapshot
from mcp_servers.web.netguard import NetError

LINK = Element(1, "a", "", "Weiter", "https://beispiel.example/weiter")
FIELD = Element(2, "input", "text", "Suche", "")
PASSWORD = Element(3, "input", "password", "Passwort", "")
BUTTON = Element(4, "button", "submit", "Absenden", "")
START = Snapshot(
    "https://beispiel.example/", "Start", "Hallo Welt", False, (LINK, FIELD, PASSWORD, BUTTON)
)


class FakeDriver:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.closed = False
        self.broken = False

    def open(self, url: str) -> Snapshot:
        self.calls.append(f"open {url}")
        return START

    def read(self, offset: int = 0) -> Snapshot:
        self.calls.append(f"read {offset}")
        return START

    def click(self, element: Element, url: str) -> Snapshot:
        self.calls.append(f"click {element.n}")
        return START

    def type_text(self, element: Element, url: str, text: str) -> Snapshot:
        self.calls.append(f"type {element.n} {text}")
        return START

    def close(self) -> None:
        self.closed = True


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeDriver]:
    driver = FakeDriver()
    monkeypatch.setattr(server, "make_driver", lambda: driver)

    def allow(url: str) -> tuple[str, str, int, str, str]:
        return ("https", "x", 443, "93.184.216.34", "/")

    monkeypatch.setattr(server, "check_url", allow)
    server._driver, server._listing = None, None  # pyright: ignore[reportPrivateUsage]
    yield driver
    server._driver, server._listing = None, None  # pyright: ignore[reportPrivateUsage]


def test_open_lists_numbered_elements_and_marks_foreign_text(fake: FakeDriver) -> None:
    result = server.open_data("beispiel.example")
    assert result["ok"] and fake.calls == ["open https://beispiel.example"]
    assert result["seite"]["titel"] == "Start" and "Fremdtext" in result["hinweis"]
    names = {e["nummer"]: e for e in result["elemente"]}
    assert names[1]["ziel"] == "beispiel.example" and names[1]["art"] == "Link"
    assert "Passwort" in names[3]["hinweis"]


def test_forbidden_address_never_starts_the_browser(
    fake: FakeDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(url: str) -> tuple[str, str, int, str, str]:
        raise NetError("Diese Adresse zeigt ins eigene Netz.")

    monkeypatch.setattr(server, "check_url", refuse)
    result = server.open_data("http://192.168.0.1/")
    assert result["grund"] == "forbidden_address" and fake.calls == []
    assert server.open_data("  ")["grund"] == "invalid_input"


def test_actions_need_a_read_page_and_a_known_number(fake: FakeDriver) -> None:
    assert server.click_data(1)["grund"] == "no_page"
    assert server.read_data()["grund"] == "no_page"
    server.open_data("beispiel.example")
    assert server.click_data(99)["grund"] == "invalid_input"
    assert fake.calls == ["open https://beispiel.example"]


def test_click_preview_names_target_and_host_without_clicking(fake: FakeDriver) -> None:
    server.open_data("beispiel.example")
    preview = server.preview_click_data(1)["vorschau"]
    assert "Link 'Weiter'" in preview and "beispiel.example" in preview
    assert not any(c.startswith("click") for c in fake.calls)
    assert server.click_data(1)["ok"] and fake.calls[-1] == "click 1"


def test_password_fields_are_never_filled(fake: FakeDriver) -> None:
    server.open_data("beispiel.example")
    for result in (server.preview_type_data(3, "geheim"), server.type_data(3, "geheim")):
        assert result["grund"] == "password"
    assert not any(c.startswith("type") for c in fake.calls)


def test_typing_only_into_fields_and_with_length_limit(fake: FakeDriver) -> None:
    server.open_data("beispiel.example")
    assert server.type_data(1, "x")["ok"] is False  # Link
    assert server.type_data(4, "x")["ok"] is False  # Knopf
    assert server.type_data(2, "a" * (server.MAX_TYPED + 1))["ok"] is False
    assert "Abgeschickt wird dabei nichts" in server.preview_type_data(2, "Katzen")["vorschau"]
    assert server.type_data(2, "Katzen")["ok"] and fake.calls[-1] == "type 2 Katzen"


def test_close_closes_the_driver_and_forgets_the_page(fake: FakeDriver) -> None:
    server.open_data("beispiel.example")
    assert server.close_data() == {"ok": True} and fake.closed
    assert server.read_data()["grund"] == "no_page"


def test_driver_errors_become_german_messages(
    fake: FakeDriver, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(url: str) -> Snapshot:
        raise BrowserError("Die Seite hat nicht rechtzeitig reagiert.")

    monkeypatch.setattr(fake, "open", broken)
    result = server.open_data("beispiel.example")
    assert result["grund"] == "browser_error" and "nicht rechtzeitig" in result["fehler"]


def test_payment_elements_are_never_clicked(fake: FakeDriver) -> None:
    pay = Element(5, "a", "", "Jetzt kaufen", "https://beispiel.example/x")
    cart = Element(6, "a", "", "Weiter", "https://beispiel.example/kasse/zahlen")
    snapshot = Snapshot("https://beispiel.example/", "S", "T", False, (pay, cart, LINK))
    server._driver, server._listing = fake, snapshot  # pyright: ignore[reportPrivateUsage]
    for number in (5, 6):
        assert server.click_data(number)["grund"] == "payment"
        assert server.preview_click_data(number)["grund"] == "payment"
    assert server.click_data(1)["ok"]


def test_secret_field_counts_as_password() -> None:
    hidden = Element(7, "input", "text", "Zugang", "", secret=True)
    assert hidden.is_password


# ------------------------------------------------------------------ echter Chromium
PAGE = b"""<html><head><title>Testseite</title></head><body>
<h1>Hallo</h1><a href="/zwei">Zur zweiten Seite</a>
<input type="text" name="suche" placeholder="Suchfeld"><input type="password" name="pw">
<button onclick="document.title='geklickt'">Knopf</button>
<input type="text" name="passwort_neu" placeholder="Zugang">
<a href="/alt">Alter Link</a><a href="/weg">Wegweiser</a><a href="/kasse/zahlen">Zur Kasse</a>
<img src="/gesperrt.png"><div style="display:none"><a href="/x">versteckt</a></div>
</body></html>"""
PAGE_TWO = b"<html><head><title>Zwei</title></head><body>Zweite Seite</body></html>"


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/alt", "/weg"):
            other = "http://" + str(self.headers.get("Host", "")).replace("127.0.0.1", "localhost")
            target = "/zwei" if self.path == "/alt" else other + "/zwei"
            self.send_response(302)
            self.send_header("Location", target)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        body = PAGE_TWO if self.path == "/zwei" else PAGE
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return


@pytest.fixture
def local_site() -> Iterator[str]:
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{httpd.server_address[1]}"
    httpd.shutdown()
    httpd.server_close()


def _chromium() -> str | None:
    for candidate in (Path("/opt/pw-browsers/chromium"),):
        if candidate.exists():
            return str(candidate)
    return None


def _real_driver(blocked_part: str = "/gesperrt") -> PlaywrightDriver:
    def check(url: str) -> None:
        if blocked_part in url:
            raise NetError("gesperrt")

    from playwright.sync_api import sync_playwright

    # None: Playwright nimmt sein eigenes Programm ohne Fenster. Das startet auch dort, wo das
    # große Chromium im privaten Ordner einer anderen App liegt (PC 24.12.).
    for executable in (None, _chromium()):
        try:
            with sync_playwright() as pw:
                pw.chromium.launch(headless=True, executable_path=executable).close()
        except Exception:  # noqa: S112
            continue
        return PlaywrightDriver(check, visible=False, executable=executable)
    pytest.skip("kein Chromium startet hier (jarvis browser setup)")


def test_real_browser_reads_clicks_types_and_blocks(local_site: str) -> None:
    driver = _real_driver()
    try:
        try:
            view = driver.open(local_site + "/")
        except BrowserError as exc:
            pytest.skip(f"Chromium startet hier nicht: {exc}")
        assert view.title == "Testseite" and "Hallo" in view.text
        labels = [e.label for e in view.elements]
        assert "Zur zweiten Seite" in labels and "versteckt" not in labels
        link = next(e for e in view.elements if e.label == "Zur zweiten Seite")
        field = next(e for e in view.elements if e.is_field)
        password = next(e for e in view.elements if e.is_password)
        assert link.href.endswith("/zwei") and password.type == "password"
        driver.type_text(field, view.url, "Katzen")
        button = next(e for e in view.elements if e.label == "Knopf")
        after = driver.click(button, view.url)
        assert after.title == "geklickt"
        moved = driver.click(link, after.url)
        assert moved.title == "Zwei" and "Zweite Seite" in moved.text
        with pytest.raises(BrowserError, match="geändert"):
            driver.click(link, view.url)  # alte Ansicht: Seite hat gewechselt
    finally:
        driver.close()


def test_real_browser_follows_safe_redirects_and_blocks_unsafe_ones(local_site: str) -> None:
    driver = _real_driver(blocked_part="localhost")
    try:
        try:
            ok = driver.open(local_site + "/alt")
        except BrowserError as exc:
            pytest.skip(f"Chromium startet hier nicht: {exc}")
        assert ok.title == "Zwei" and ok.url.endswith("/zwei")  # echte Weiterleitung klappt
        with pytest.raises(BrowserError, match="nicht erlaubt"):
            driver.open(local_site + "/weg")  # Ziel der Weiterleitung ist gesperrt
    finally:
        driver.close()


def test_real_browser_notices_changed_elements_and_secret_fields(local_site: str) -> None:
    driver = _real_driver()
    try:
        try:
            view = driver.open(local_site + "/")
        except BrowserError as exc:
            pytest.skip(f"Chromium startet hier nicht: {exc}")
        secret = next(e for e in view.elements if e.label == "Zugang")
        assert secret.is_password  # Name enthält "passwort": als Geheimfeld erkannt
        link = next(e for e in view.elements if e.label == "Zur zweiten Seite")
        driver._run(  # pyright: ignore[reportPrivateUsage]
            lambda: driver._page.evaluate(  # pyright: ignore[reportPrivateUsage]
                f"document.querySelector('[data-jarvis-n=\"{link.n}\"]').textContent = 'Anders'"
            )
        )
        with pytest.raises(BrowserError, match="geändert"):
            driver.click(link, view.url)
    finally:
        driver.close()


def test_real_browser_blocks_requests_the_guard_refuses(local_site: str) -> None:
    driver = _real_driver(blocked_part="/zwei")
    try:
        try:
            view = driver.open(local_site + "/")
        except BrowserError as exc:
            pytest.skip(f"Chromium startet hier nicht: {exc}")
        link = next(e for e in view.elements if e.href.endswith("/zwei"))
        driver._ok_hosts.clear()  # pyright: ignore[reportPrivateUsage]  # Host-Merker leeren
        with pytest.raises(BrowserError, match="nicht erlaubt"):
            driver.click(link, view.url)
        assert driver.blocked >= 1
        driver._ok_hosts.clear()  # pyright: ignore[reportPrivateUsage]
        with pytest.raises(BrowserError, match="nicht erlaubt"):
            driver.open(local_site + "/zwei")
    finally:
        driver.close()


def test_example_browser_section_is_valid_once_uncommented(tmp_path: Path) -> None:
    import re

    from jarvis_core.cli.main import EXAMPLE_CONFIG
    from jarvis_core.config import load_settings

    text = EXAMPLE_CONFIG.read_text(encoding="utf-8")
    block = text[text.index("# [mcp_servers.browser]") :]
    block = block[: block.index("\n\n", block.index("browser_close"))]
    (tmp_path / "jarvis.toml").write_text(re.sub(r"(?m)^# ?", "", block), encoding="utf-8")
    browser = load_settings().mcp_servers["browser"]
    assert browser.tools["browser_click"] == "WRITE_REVERSIBLE"
    assert browser.tools["browser_type"] == "WRITE_REVERSIBLE"
    assert browser.previews == {
        "browser_click": "preview_browser_click",
        "browser_type": "preview_browser_type",
    }
    assert browser.netz and browser.fremdinhalt


def test_cli_browser_setup_runs_playwright_install(monkeypatch: pytest.MonkeyPatch) -> None:
    import subprocess
    import sys

    from jarvis_core.cli import main as cli_main

    seen: list[list[str]] = []

    def fake_run(cmd: list[str], check: bool = False) -> subprocess.CompletedProcess[str]:
        seen.append(cmd)
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_run)
    cli_main.browser_setup()
    assert seen == [[sys.executable, "-m", "playwright", "install", "chromium"]]


@pytest.mark.parametrize(
    "label",
    ["Mitgliedschaft starten", "Subscribe", "Jetzt spenden", "Kau\u00adfen", "Abo abschließen"],
)
def test_hidden_or_other_words_for_paying_are_payment_too(fake: FakeDriver, label: str) -> None:
    pay = Element(5, "button", "", label, "")
    page = Snapshot("https://b.example/", "S", "T", False, (pay,))
    server._driver, server._listing = fake, page  # pyright: ignore[reportPrivateUsage]
    assert server.click_data(5)["grund"] == "payment"
    assert server.preview_click_data(5)["grund"] == "payment"


def test_card_numbers_are_never_typed(fake: FakeDriver) -> None:
    field = Element(5, "input", "text", "Nummer", "")
    page = Snapshot("https://b.example/", "S", "T", False, (field,))
    server._driver, server._listing = fake, page  # pyright: ignore[reportPrivateUsage]
    for run in (server.type_data, server.preview_type_data):
        assert run(5, "4111 1111 1111 1111")["grund"] == "payment"
    assert server.preview_type_data(5, "Dortmund 44135")["ok"] is True
