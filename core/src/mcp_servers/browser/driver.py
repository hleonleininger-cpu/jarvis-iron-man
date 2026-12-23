"""Browser-Steuerung mit Playwright (M5.5): ein sichtbarer Chromium mit frischem, leerem Profil.

- Jede Anfrage des Browsers (Seite, Bilder, Skripte, neue Fenster) und jeder Schritt einer
  Weiterleitung läuft durch `check`; zeigt eine Adresse ins eigene Netz oder auf diesen Rechner,
  wird sie abgebrochen (netguard, M5.6). Weiterleitungen holt der Handler selbst, weil Playwright
  `route` sonst nur für die erste Adresse aufruft; WebSockets sind ganz gesperrt. Nicht
  abgedeckt: ein Namenswechsel nach der Prüfung (DNS-Rebinding), weil der Browser selbst
  auflöst; deshalb nur Seiten aus dem öffentlichen Netz und kein Dauerprofil.
- Kein Login-Profil, keine Downloads, keine Berechtigungen (Kamera, Standort), Dialoge werden
  abgelehnt. Passwortfelder füllt JARVIS nie.
- Bedient wird über Nummern aus der Elementliste der letzten Ansicht (nicht über frei gewählte
  Selektoren); ändert sich die Seite, muss neu gelesen werden.
- Playwright läuft in einem eigenen Arbeits-Thread: die Sync-API verträgt keine laufende
  Ereignisschleife, und alle Aufrufe gehören in denselben Thread.
"""

import contextlib
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Protocol, cast
from urllib.parse import urljoin

MAX_TEXT = 6000
MAX_ELEMENTS = 60
MAX_PAGES = 4
NAVIGATION_TIMEOUT_MS = 20_000
ACTION_TIMEOUT_MS = 8_000
CALL_TIMEOUT_SECONDS = 45.0
HOST_CACHE_SECONDS = 30.0
TEXT_TYPES = ("", "text", "search", "email", "url", "tel", "number")

MAX_REDIRECTS = 5
FETCH_TIMEOUT_MS = 15_000
REDIRECT_CODES = (301, 302, 303, 307, 308)
# Dieselbe Beschreibung für die Liste und für die Prüfung beim Klicken/Tippen.
_DESCRIBE_JS = r"""
const describe = (el) => {
  const tag = el.tagName.toLowerCase();
  const type = (el.getAttribute('type') || '').toLowerCase();
  const label = (el.innerText || el.value || el.getAttribute('aria-label')
    || el.getAttribute('placeholder') || el.getAttribute('title')
    || el.getAttribute('name') || '').trim().replace(/\s+/g, ' ').slice(0, 80);
  const hint = ((el.getAttribute('autocomplete') || '') + ' ' + (el.getAttribute('name') || '')
    + ' ' + (el.id || '')).toLowerCase();
  const security = getComputedStyle(el).webkitTextSecurity;
  const secret = type === 'password'
    || /pass|pwd|\bpw\b|secret|kennwort|\bpin\b|otp|token|cvc|cvv|iban/.test(hint)
    || (!!security && security !== 'none');
  return {tag, type, label, href: tag === 'a' ? el.href : '', secret};
};
"""
_LIST_JS = (
    "() => {"
    + _DESCRIBE_JS
    + r"""
  const sel = 'a[href], button, input, textarea, select, [role=button], [role=link]';
  document.querySelectorAll('[data-jarvis-n]').forEach(e => e.removeAttribute('data-jarvis-n'));
  const out = [];
  for (const el of document.querySelectorAll(sel)) {
    if (out.length >= __MAX__) break;
    const r = el.getBoundingClientRect();
    const st = getComputedStyle(el);
    if (r.width < 1 || r.height < 1) continue;
    if (st.visibility === 'hidden' || st.display === 'none') continue;
    if (el.disabled) continue;
    const n = out.length + 1;
    el.setAttribute('data-jarvis-n', String(n));
    out.push({n, ...describe(el)});
  }
  return out;
}"""
)
LIST_ELEMENTS_JS = _LIST_JS.replace("__MAX__", str(MAX_ELEMENTS))
DESCRIBE_ONE_JS = "(el) => {" + _DESCRIBE_JS + "return describe(el); }"


class BrowserError(Exception):
    """Erwarteter Fehler mit nutzerlesbarer Meldung."""


@dataclass(frozen=True)
class Element:
    n: int
    tag: str
    type: str
    label: str
    href: str
    secret: bool = False

    @property
    def is_field(self) -> bool:
        return self.tag == "textarea" or (self.tag == "input" and self.type in TEXT_TYPES)

    @property
    def is_password(self) -> bool:
        return self.secret or (self.tag == "input" and self.type == "password")


@dataclass(frozen=True)
class Snapshot:
    url: str
    title: str
    text: str
    truncated: bool
    elements: tuple[Element, ...]


class Driver(Protocol):
    """Was der Server vom Browser braucht (in Tests durch eine Attrappe ersetzt)."""

    def open(self, url: str) -> Snapshot: ...
    def read(self, offset: int = 0) -> Snapshot: ...
    def click(self, element: Element, url: str) -> Snapshot: ...
    def type_text(self, element: Element, url: str, text: str) -> Snapshot: ...
    def close(self) -> None: ...

    @property
    def broken(self) -> bool: ...


class PlaywrightDriver:
    def __init__(
        self,
        check: Callable[[str], None],
        *,
        visible: bool = True,
        executable: str | None = None,
    ) -> None:
        self._check = check
        self._visible = visible
        self._executable = executable
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jarvis-browser")
        self._pw: Any = None
        self._browser: Any = None
        self._context: Any = None
        self._page: Any = None
        self._ok_hosts: dict[str, float] = {}
        self._lock = threading.Lock()
        self._adopted: list[Any] = []
        self.blocked = 0
        self.broken = False  # ein Aufruf hing: nichts mehr anstoßen, Server hart beenden

    # --- Aufrufe laufen immer im Arbeits-Thread
    def _run[T](self, fn: Callable[[], T]) -> T:
        if self.broken:
            raise BrowserError("Der Browser reagiert nicht mehr. Bitte schließen und neu öffnen.")
        try:
            return self._pool.submit(fn).result(CALL_TIMEOUT_SECONDS)
        except BrowserError:
            raise
        except TimeoutError:
            self.broken = True  # die Arbeit läuft im Thread womöglich noch weiter
            raise BrowserError("Der Browser hat nicht rechtzeitig geantwortet.") from None
        except Exception as exc:
            raise BrowserError(_friendly(exc)) from None

    def _allow(self, url: str) -> None:
        """Wirft, wenn die Adresse nicht erlaubt ist (netguard); Host-Merker spart Auflösungen."""
        host = url.split("/", 3)[2] if "://" in url else url
        now = time.monotonic()
        if self._ok_hosts.get(host, 0.0) < now:
            self._check(url)
            self._ok_hosts[host] = now + HOST_CACHE_SECONDS

    def _guard(self, route: Any) -> None:
        """Jede Anfrage und jeder Weiterleitungsschritt wird geprüft. Weiterleitungen folgt der
        Browser sonst ungeprüft: darum holt dieser Handler sie selbst (Schritt für Schritt) und
        gibt dem Browser nur noch den geprüften Endpunkt (Playwright ruft `route` nur für die
        erste Adresse einer Weiterleitung auf)."""
        request = route.request
        url = str(request.url)
        if url.startswith(("data:", "about:blank")):
            route.continue_()
            return
        try:
            self._allow(url)
            first = response = route.fetch(max_redirects=0, timeout=FETCH_TIMEOUT_MS)
            target, hops = url, 0
            while response.status in REDIRECT_CODES and response.headers.get("location"):
                if request.method != "GET" or hops >= MAX_REDIRECTS:
                    raise BrowserError("Weiterleitung nicht erlaubt")
                hops += 1
                target = urljoin(target, response.headers["location"])
                self._allow(target)
                response = route.fetch(url=target, max_redirects=0, timeout=FETCH_TIMEOUT_MS)
            if hops:
                route.fulfill(response=first, headers={**first.headers, "location": target})
            else:
                route.fulfill(response=response)
        except Exception:  # NetError, Zeitüberschreitung, alles andere: lieber abbrechen
            if request.is_navigation_request() and request.frame.parent_frame is None:
                with self._lock:
                    self.blocked += 1
            with contextlib.suppress(Exception):
                route.abort("blockedbyclient")

    def _start(self) -> None:
        if self._page is not None:
            return
        from playwright.sync_api import sync_playwright

        self._pw = sync_playwright().start()
        options: dict[str, Any] = {
            "headless": not self._visible,
            # WebRTC verriete oder erreichte sonst Adressen im eigenen Netz
            "args": ["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
        }
        if self._executable:
            options["executable_path"] = self._executable
        try:
            self._browser = self._pw.chromium.launch(**options)
        except Exception as exc:
            self._pw.stop()
            self._pw = None
            raise BrowserError(
                "Der Browser lässt sich nicht starten. Bitte einmal 'jarvis browser setup' "
                f"ausführen ({type(exc).__name__})."
            ) from None
        self._context = self._browser.new_context(
            accept_downloads=False, service_workers="block", permissions=[]
        )
        self._context.set_default_timeout(ACTION_TIMEOUT_MS)
        self._context.route("**/*", self._guard)
        self._context.route_web_socket("**/*", _close_socket)  # Sockets wären ungeprüft
        self._context.on("page", self._adopt)
        self._adopt(self._context.new_page())

    def _adopt(self, page: Any) -> None:
        """Neue Fenster (z. B. target=_blank) übernehmen; Dialoge ablehnen; Zahl begrenzen."""
        if any(known is page for known in self._adopted):
            return
        self._adopted.append(page)
        page.on("dialog", _dismiss)
        pages = self._context.pages
        if len(pages) > MAX_PAGES:
            pages[0].close()
        self._page = page

    # --- Öffentliche Aufrufe
    def open(self, url: str) -> Snapshot:
        def work() -> Snapshot:
            self._start()
            self.blocked = 0
            try:
                self._page.goto(url, wait_until="domcontentloaded", timeout=NAVIGATION_TIMEOUT_MS)
            except Exception as exc:
                if self.blocked:
                    raise BrowserError("Diese Adresse ist nicht erlaubt (eigenes Netz).") from None
                raise BrowserError(_friendly(exc)) from None
            return self._snapshot(0)

        return self._run(work)

    def read(self, offset: int = 0) -> Snapshot:
        def work() -> Snapshot:
            if self._page is None:
                raise BrowserError("Es ist keine Seite offen. Erst browser_open aufrufen.")
            return self._snapshot(offset)

        return self._run(work)

    def click(self, element: Element, url: str) -> Snapshot:
        def work() -> Snapshot:
            before = self.blocked
            self._locate(element, url).click()
            with contextlib.suppress(Exception):  # Fehlerseite nach abgebrochener Navigation
                self._page.wait_for_load_state("domcontentloaded")
            if self.blocked > before:
                with contextlib.suppress(Exception):
                    self._page.go_back()
                raise BrowserError("Dieses Ziel ist nicht erlaubt (eigenes Netz).")
            return self._snapshot(0)

        return self._run(work)

    def type_text(self, element: Element, url: str, text: str) -> Snapshot:
        def work() -> Snapshot:
            self._locate(element, url).fill(text)  # füllt nur; abgeschickt wird nie von hier
            return self._snapshot(0)

        return self._run(work)

    def close(self) -> None:
        def work() -> None:
            for closer in (self._context, self._browser):
                if closer is not None:
                    with contextlib.suppress(Exception):
                        closer.close()
            if self._pw is not None:
                with contextlib.suppress(Exception):
                    self._pw.stop()
            self._pw = self._browser = self._context = self._page = None

        if not self.broken:
            with contextlib.suppress(Exception):  # beim Beenden nie scheitern
                self._pool.submit(work).result(CALL_TIMEOUT_SECONDS)
        self._pool.shutdown(wait=False)

    # --- intern (nur im Arbeits-Thread)
    def _locate(self, element: Element, url: str) -> Any:
        if self._page is None or str(self._page.url) != url:
            raise BrowserError("Die Seite hat sich geändert. Bitte neu lesen (browser_read).")
        locator = self._page.locator(f'[data-jarvis-n="{element.n}"]')
        if locator.count() != 1:
            raise BrowserError("Das Element ist nicht mehr da. Bitte neu lesen (browser_read).")
        now = _element(
            {"n": element.n, **cast("dict[str, Any]", locator.evaluate(DESCRIBE_ONE_JS))}
        )
        if now != element:  # Beschriftung, Ziel, Art oder Geheimfeld haben sich verändert
            raise BrowserError("Das Element hat sich geändert. Bitte neu lesen (browser_read).")
        return locator

    def _snapshot(self, offset: int) -> Snapshot:
        page = self._page
        raw = cast("list[Any]", page.evaluate(LIST_ELEMENTS_JS))
        elements = tuple(_element(cast("dict[str, Any]", e)) for e in raw if isinstance(e, dict))
        full = str(page.inner_text("body"))
        text = " ".join(full.split())
        start = max(0, offset)
        return Snapshot(
            str(page.url),
            str(page.title())[:200],
            text[start : start + MAX_TEXT],
            len(text) > start + MAX_TEXT,
            elements,
        )


def _element(data: dict[str, Any]) -> Element:
    return Element(
        int(data["n"]),
        str(data["tag"]),
        str(data["type"]),
        str(data["label"]),
        str(data["href"]),
        bool(data.get("secret")),
    )


def _close_socket(socket: Any) -> None:
    socket.close(code=1008, reason="blockiert")


def _dismiss(dialog: Any) -> None:
    dialog.dismiss()


def _friendly(exc: Exception) -> str:
    name = type(exc).__name__
    message = str(exc)
    if "Timeout" in name:
        return "Die Seite hat nicht rechtzeitig reagiert."
    if "ERR_NAME_NOT_RESOLVED" in message:
        return "Die Adresse ist unbekannt (Name nicht gefunden)."
    if "net::ERR" in message:
        return "Die Seite ist nicht erreichbar."
    return f"Der Browser meldet einen Fehler ({name})."
