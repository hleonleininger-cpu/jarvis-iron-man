"""MCP-Server `seiten`: öffnet Webseiten im normalen Browser (Chrome mit Masters Profil).

Werkzeuge: `open_site` (eine benannte Seite wie "Netflix" oder "Schach-App"), `open_tabs`
(mehrere Adressen, je ein Tab), `open_images` (Bildersuche), `youtube_open`, `open_preview` (die
fertige Seite eines Bau-Auftrags aus dem Auftragsordner, nur `index.html`) und `prepare_message`
(WhatsApp oder SMS mit fertigem Text, Senden drückt Master). Der Server öffnet nur: kein Klicken,
keine Anmeldung, kein Absenden. Adressen müssen http/https sein, ohne Zugangsdaten und nicht auf
den eigenen Rechner oder das Heimnetz zeigen.

Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core.
"""

import argparse
import contextlib
import ipaddress
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import urllib.parse
import urllib.request
import webbrowser
import xml.etree.ElementTree as ET
from collections.abc import Callable
from pathlib import Path
from typing import Any

from mcp.server.mcpserver import MCPServer

MAX_TABS = 8
JOB_ID = re.compile(r"[0-9a-f]{8}")  # Auftragsnummer des Servers `forge`
_preview_base: Path | None = None
MAX_URL_LENGTH = 800
MAX_QUERY_LENGTH = 200
MAX_MESSAGE_LENGTH = 1000
LINK_SECONDS = 30  # so lange bleibt die Verknüpfungsdatei mit einem Nachrichtentext liegen
TAB_DELAY_SECONDS = 0.35  # Chrome nimmt schnell aufeinanderfolgende Tabs sonst manchmal nicht an
IMAGES_URL = "https://www.google.com/search?tbm=isch&q="
YOUTUBE_SEARCH_URL = "https://www.youtube.com/results?search_query="
YOUTUBE_CHANNELS = "&sp=EgIQAg%253D%253D"  # YouTubes eigener Filter "Kanäle"
YOUTUBE_FEED = "https://www.youtube.com/feeds/videos.xml?channel_id="
CHANNEL_ID = re.compile(r'"channelId":"(UC[\w-]{22})"')
FETCH_TIMEOUT = 8
MAX_PAGE_BYTES = 1_500_000
MAX_CHANNELS = 3  # so viele Treffer der Kanalsuche werden nach dem genauen Namen geprüft

# Name (klein, ohne Sonderzeichen) -> Adresse. Eigene Einträge kommen per `--seite NAME=ADRESSE`.
BUILTIN_SITES: dict[str, str] = {
    "schach": "https://www.chess.com",
    "chess": "https://www.chess.com",
    "chesscom": "https://www.chess.com",
    "netflix": "https://www.netflix.com",
    "youtube": "https://www.youtube.com",
    "amazon": "https://www.amazon.de",
    "google": "https://www.google.com",
    "github": "https://github.com",
    "vercel": "https://vercel.com/dashboard",
    "wikipedia": "https://de.wikipedia.org",
    "maps": "https://www.google.com/maps",
}

mcp = MCPServer("seiten", log_level="WARNING")

_sites: dict[str, str] = {}
_opener: Callable[[str], bool] | None = None
_fetcher: Callable[[str], str] | None = None
_links = 0


def site_key(name: str) -> str:
    """'Schach-App' -> 'schach', 'Chess.com' -> 'chesscom': nur Buchstaben und Ziffern, ohne
    das Wort App oder Seite am Ende."""
    key = re.sub(r"[^a-z0-9äöüß]", "", name.casefold())
    for suffix in ("app", "seite", "webseite"):
        if key.endswith(suffix) and len(key) > len(suffix):
            key = key[: -len(suffix)]
    return key


def configure(specs: list[str]) -> None:
    _sites.clear()
    _sites.update(BUILTIN_SITES)
    for spec in specs:
        name, sep, address = spec.partition("=")
        if not sep or not site_key(name):
            raise ValueError(f"Seiten-Eintrag '{spec}' ist ungültig. Erwartet NAME=ADRESSE.")
        checked = check_url(address.strip())
        if isinstance(checked, dict):
            raise ValueError(f"Seiten-Eintrag '{spec}': {checked['fehler']}")
        _sites[site_key(name)] = checked


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def check_url(address: str) -> str | dict[str, Any]:
    """Prüft eine Adresse: nur http/https, ohne Zugangsdaten, nicht lokal oder im Heimnetz."""
    address = address.strip()
    if not address or len(address) > MAX_URL_LENGTH:
        return _fail("Die Adresse fehlt oder ist zu lang.")
    if "://" not in address:
        if re.match(r"^[a-z][a-z0-9+.-]*:(?!\d)", address, re.IGNORECASE):
            return _fail("Es werden nur Webadressen (http oder https) geöffnet.")
        address = f"https://{address}"
    parsed = urllib.parse.urlparse(address)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return _fail("Es werden nur Webadressen (http oder https) geöffnet.")
    if parsed.username or parsed.password:
        return _fail("Adressen mit Zugangsdaten öffne ich nicht.")
    host = _plain_host(parsed.hostname)
    if host == "localhost" or host.endswith((".local", ".internal", ".localhost")):
        return _fail("Adressen auf den eigenen Rechner oder das Heimnetz öffne ich nicht.")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        if not ip.is_global:
            return _fail("Adressen auf den eigenen Rechner oder das Heimnetz öffne ich nicht.")
    return parsed.geturl()


def _plain_host(name: str) -> str:
    """Rechnername so, wie ihn der Browser versteht: "127.1", "2130706433" und "127.0.0.1." sind
    für ihn dieselbe Adresse, `ipaddress` kennt aber nur die übliche Schreibweise."""
    host = unicodedata.normalize("NFKC", name).replace("\u3002", ".").casefold().rstrip(".")
    try:
        return socket.inet_ntoa(socket.inet_aton(host))
    except (OSError, UnicodeError):
        return host


def _chrome() -> str | None:
    return shutil.which("google-chrome") or shutil.which("chromium")


def open_in_browser(url: str, keep: bool = True) -> bool:
    """Öffnet die Adresse in Chrome (Masters normales Profil), unter Windows im Standardbrowser."""
    if _opener is not None:
        return _opener(url)
    try:
        if sys.platform == "darwin":
            if subprocess.run(["open", "-a", "Google Chrome", url], check=False).returncode == 0:  # noqa: S603, S607
                return True
            # Kein Chrome installiert: Standardbrowser des Macs
            return subprocess.run(["open", url], check=False).returncode == 0  # noqa: S603, S607
        if sys.platform == "win32":
            return _open_via_shell(url, keep)
        chrome = _chrome()
        if chrome:
            subprocess.Popen([chrome, url])  # noqa: S603
            return True
    except OSError:
        pass
    return webbrowser.open(url)


def _open_via_shell(url: str, keep: bool = True) -> bool:
    """Windows: über eine Verknüpfungsdatei und `explorer.exe`. Der Server läuft in einem Job, der
    beim Schließen alle Kindprozesse beendet; ein direkt gestarteter Browser verschwände sofort
    nach der Antwort (22.12. live gesehen). Über den Explorer startet ihn die Windows-Oberfläche.
    `explorer.exe <Adresse mit ?>` öffnet dagegen nur den Dokumente-Ordner. `keep=False`: in der
    Adresse steht eine Nachricht, die Datei verschwindet gleich wieder."""
    global _links
    folder = Path(tempfile.gettempdir()) / "jarvis-links"
    folder.mkdir(exist_ok=True)
    link = folder / (f"link{_links % MAX_TABS}.url" if keep else "nachricht.url")
    _links += 1
    safe = urllib.parse.quote(url, safe=":/?#[]@!$&'()*+,;=%-._~")  # ASCII, ohne Zeilenumbruch
    link.write_text(f"[InternetShortcut]\nURL={safe}\n", encoding="ascii")
    opener = subprocess.Popen(["explorer.exe", str(link)])  # noqa: S603, S607
    with contextlib.suppress(subprocess.TimeoutExpired):
        opener.wait(timeout=10)  # erst dann ist der Start übergeben; vorher stürbe er mit
    if not keep:
        threading.Timer(LINK_SECONDS, link.unlink, kwargs={"missing_ok": True}).start()
    return True


def fetch_text(url: str) -> str:
    """Öffentliche Seite als Text (nur YouTube-Adressen aus diesem Modul). Wird in Tests ersetzt."""
    if _fetcher is not None:
        return _fetcher(url)
    request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Jarvis)"})  # noqa: S310
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT) as response:  # noqa: S310
        return response.read(MAX_PAGE_BYTES).decode("utf-8", errors="replace")


def set_fetcher(fetcher: Callable[[str], str] | None) -> None:
    """Nur für Tests: statt des Netzes liefert dieser Aufruf den Seitentext."""
    global _fetcher
    _fetcher = fetcher


def set_opener(opener: Callable[[str], bool] | None) -> None:
    """Nur für Tests: statt eines Browsers wird dieser Aufruf benutzt."""
    global _opener
    _opener = opener


def _sites_now() -> dict[str, str]:
    return _sites or BUILTIN_SITES


def open_site_data(name: str) -> dict[str, Any]:
    address = _sites_now().get(site_key(name))
    if address is None:
        return _fail(f"Die Seite '{name}' kenne ich nicht.", "not_found")
    if not open_in_browser(address):
        return _fail("Der Browser ließ sich nicht öffnen.", "failed")
    return {"ok": True, "erledigt": f"{name.strip()} ist offen.", "adresse": address}


def open_tabs_data(adressen: list[str]) -> dict[str, Any]:
    if not adressen:
        return _fail("Es wurde keine Adresse angegeben.")
    if len(adressen) > MAX_TABS:
        return _fail(f"Höchstens {MAX_TABS} Tabs auf einmal.")
    checked: list[str] = []
    for address in adressen:
        result = check_url(address)
        if isinstance(result, dict):
            return result
        checked.append(result)
    opened = 0
    for index, url in enumerate(checked):
        if index:
            time.sleep(TAB_DELAY_SECONDS)
        if open_in_browser(url):
            opened += 1
    if opened == 0:
        return _fail("Der Browser ließ sich nicht öffnen.", "failed")
    return {"ok": True, "erledigt": f"{opened} Tabs sind offen.", "anzahl": opened}


def open_images_data(suchbegriff: str) -> dict[str, Any]:
    query = " ".join(suchbegriff.split())[:MAX_QUERY_LENGTH]
    if not query:
        return _fail("Es wurde kein Suchbegriff angegeben.")
    url = IMAGES_URL + urllib.parse.quote_plus(query)
    if not open_in_browser(url):
        return _fail("Der Browser ließ sich nicht öffnen.", "failed")
    return {"ok": True, "erledigt": f"Bilder zu {query} sind offen.", "suchbegriff": query}


def _latest_video(query: str) -> tuple[str, str, str] | None:
    """(Kanalname, Titel, Video-Id) des neuesten Videos des ersten Kanals, der zur Suche passt.
    Nur öffentliche Daten: die Kanalsuche von YouTube und der offizielle Feed des Kanals."""
    page = fetch_text(YOUTUBE_SEARCH_URL + urllib.parse.quote_plus(query) + YOUTUBE_CHANNELS)
    first: tuple[str, str, str] | None = None
    for channel_id in list(dict.fromkeys(CHANNEL_ID.findall(page)))[:MAX_CHANNELS]:
        found = _feed_video(channel_id)
        if found is None:
            continue
        if _squeezed(found[0]) == _squeezed(query):
            return found  # genau dieser Name geht vor "… History" oder "… Plus"
        first = first or found
    return first


def _squeezed(name: str) -> str:
    return re.sub(r"[^\w]", "", name.casefold())


def _feed_video(channel_id: str) -> tuple[str, str, str] | None:
    root = ET.fromstring(fetch_text(YOUTUBE_FEED + channel_id))  # noqa: S314
    ns = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
    channel = (root.findtext("a:title", default="", namespaces=ns) or "").strip()
    entry = root.find("a:entry", ns)
    if entry is None or not channel:
        return None
    title = (entry.findtext("a:title", default="", namespaces=ns) or "").strip()
    video = (entry.findtext("yt:videoId", default="", namespaces=ns) or "").strip()
    if not re.fullmatch(r"[\w-]{11}", video):
        return None
    return channel, title, video


def _same_channel(query: str, channel: str) -> bool:
    """Passt der gefundene Kanal zur Anfrage? Alle Wörter der Anfrage müssen im Namen vorkommen."""
    name = _squeezed(channel)
    words = [_squeezed(w) for w in query.split()]
    return all(w in name for w in words if w)


def youtube_open_data(suchbegriff: str, neuestes: bool = False) -> dict[str, Any]:
    """YouTube-Suche öffnen, oder das neueste Video eines Kanals. Sagt ehrlich, was geschah:
    "Suche geöffnet" heißt nicht, dass etwas abgespielt wird."""
    query = " ".join(suchbegriff.split())[:MAX_QUERY_LENGTH]
    if not query:
        return _fail("Es wurde kein Suchbegriff angegeben.")
    search = YOUTUBE_SEARCH_URL + urllib.parse.quote_plus(query)
    if neuestes:
        try:
            latest = _latest_video(query)
        except (OSError, ET.ParseError, ValueError):
            latest = None
        if latest is not None and _same_channel(query, latest[0]):
            channel, title, video = latest
            if not open_in_browser(f"https://www.youtube.com/watch?v={video}"):
                return _fail("Der Browser ließ sich nicht öffnen.", "failed")
            return {
                "ok": True,
                "erledigt": f"Das neueste Video von {channel} ist geöffnet: {title}.",
                "kanal": channel,
                "titel": title,
            }
        if not open_in_browser(search):
            return _fail("Der Browser ließ sich nicht öffnen.", "failed")
        return {
            "ok": True,
            "erledigt": f"Den Kanal „{query}“ habe ich nicht sicher gefunden. "
            "Die YouTube-Suche ist offen, ein Video startet nicht von selbst.",
            "unsicher": True,
        }
    if not open_in_browser(search):
        return _fail("Der Browser ließ sich nicht öffnen.", "failed")
    return {
        "ok": True,
        "erledigt": f"Die YouTube-Suche nach {query} ist offen.",
        "suchbegriff": query,
    }


def open_preview_data(auftrag_id: str) -> dict[str, Any]:
    """Öffnet die Seite eines fertigen Bau-Auftrags (`<Ordner>/<id>/arbeit`) im Browser. Nur diese
    Ordner, nur `index.html`; eine Seite, die erst gebaut werden muss, wird nicht geraten."""
    if _preview_base is None:
        return _fail("Eine Vorschau ist nicht eingerichtet.", "not_found")
    if not JOB_ID.fullmatch(auftrag_id.strip()):
        return _fail("Ungültige Auftragsnummer.")
    work = _preview_base / auftrag_id.strip() / "arbeit"
    if not work.is_dir():
        return _fail("Diesen Auftrag gibt es nicht.", "not_found")
    needs_build = (work / "package.json").is_file()
    built = work / "dist" / "index.html"
    plain = work / "index.html"
    if built.is_file():
        page = built
    elif plain.is_file() and not needs_build:
        page = plain
    elif needs_build:
        return _fail(
            "Die Seite braucht erst einen Build (npm), eine Vorschau ohne Build gibt es nicht.",
            "needs_build",
        )
    else:
        # Claude Code legt eine neue Seite oft in einen eigenen Ordner: der neueste zählt.
        found = [
            folder / "index.html"
            for folder in work.iterdir()
            if folder.is_dir()
            and not folder.name.startswith(".")
            and folder.name != "node_modules"
            and (folder / "index.html").is_file()
        ]
        if not found:
            return _fail("Der Auftrag hat keine index.html.", "not_found")
        page = max(found, key=lambda path: path.stat().st_mtime)
    if not open_in_browser(page.resolve().as_uri()):
        return _fail("Der Browser ließ sich nicht öffnen.", "failed")
    return {"ok": True, "erledigt": "Die Vorschau ist offen.", "datei": str(page)}


@mcp.tool()
def open_site(name: str) -> dict[str, Any]:
    """Öffnet eine bekannte Webseite im normalen Browser, z. B. "Netflix", "Schach-App" (chess.com),
    "YouTube". Nur öffnen: kein Anmelden, kein Klicken."""
    return open_site_data(name)


@mcp.tool()
def open_tabs(adressen: list[str]) -> dict[str, Any]:
    """Öffnet mehrere Webadressen (http/https), je einen Tab im normalen Browser, höchstens 8.
    Nur öffnen: nichts kaufen, nichts absenden."""
    return open_tabs_data(adressen)


@mcp.tool()
def open_images(suchbegriff: str) -> dict[str, Any]:
    """Öffnet die Bildersuche zu einem Begriff im Browser, wenn Master Bilder sehen will. Der
    Suchbegriff ist nur der Gegenstand, z. B. "Audi A1", kurz und ohne persönliche Daten."""
    return open_images_data(suchbegriff)


@mcp.tool()
def youtube_open(suchbegriff: str, neuestes: bool = False) -> dict[str, Any]:
    """Öffnet YouTube mit einer Suche, oder mit neuestes=True das neueste Video des Kanals mit
    diesem Namen. Nur öffnen und suchen: kein Anmelden, kein Klicken. Die Antwort sagt, was
    geöffnet wurde; bei 'unsicher' ist nur die Suche offen."""
    return youtube_open_data(suchbegriff, neuestes)


@mcp.tool()
def open_preview(auftrag_id: str) -> dict[str, Any]:
    """Öffnet die fertige Seite eines Bau-Auftrags (Nummer aus claude_status) im Browser, damit
    Master sie vor dem Hochladen ansehen kann. Nur lokale Auftragsordner, nur index.html."""
    return open_preview_data(auftrag_id)


def _open_app_link(url: str) -> bool:
    """`whatsapp:` und `sms:` gehen an die App. Falsch, wenn es sie hier nicht gibt."""
    if _opener is not None:
        return _opener(url)
    if sys.platform == "darwin":
        done = subprocess.run(["open", url], check=False, capture_output=True)  # noqa: S603, S607
        return done.returncode == 0
    if sys.platform == "win32":
        import winreg

        try:
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_CLASSES_ROOT, urllib.parse.urlsplit(url)[0]))
        except OSError:
            return False
        return _open_via_shell(url, keep=False)
    return False


def _international(number: str) -> str | None:
    """'0171 234-5678' -> '491712345678' (ohne Plus). None: keine Telefonnummer."""
    digits = re.sub(r"[\s()/.-]", "", number.replace("(0)", ""))
    if not re.fullmatch(r"\+?\d{6,15}", digits):
        return None
    if digits.startswith(("+", "00")):
        # "+49 0171 ...": die Null der Vorwahl entfällt hinter der Landesvorwahl
        return re.sub(r"^490", "49", re.sub(r"^(\+|00)", "", digits))
    return re.sub(r"^0", "49", digits)


def prepare_message_data(app: str, text: str, an: str = "", nummer: str = "") -> dict[str, Any]:
    kind = re.sub(r"[^a-z]", "", app.casefold())
    text = text.strip()
    if kind not in ("whatsapp", "sms"):
        return _fail("Vorbereiten kann ich nur WhatsApp und SMS.")
    if not text or len(text) > MAX_MESSAGE_LENGTH:
        return _fail("Der Text fehlt oder ist zu lang.")
    phone = _international(nummer) if nummer.strip() else ""
    if phone is None:
        return _fail("Das ist keine Telefonnummer.")
    if kind == "sms":
        if sys.platform != "darwin":
            return _fail("SMS gehen nur über die Nachrichten-App am Mac.", "not_available")
        number = f"+{phone}" if phone else ""
        done = _open_app_link(f"sms:{number}&body={urllib.parse.quote(text, safe='')}")
    else:
        fields = {"phone": phone, "text": text} if phone else {"text": text}
        query = urllib.parse.urlencode(fields, quote_via=urllib.parse.quote)
        done = _open_app_link(f"whatsapp://send?{query}") or open_in_browser(
            f"https://web.whatsapp.com/send?{query}", keep=False
        )
    if not done:
        return _fail("Das Fenster ließ sich nicht öffnen.", "failed")
    name = "WhatsApp" if kind == "whatsapp" else "SMS"
    who = "" if phone else f"Wähl {an.strip()[:60] or 'den Kontakt'} aus und "
    return {
        "ok": True,
        "erledigt": f"{name} ist mit deinem Text offen. "
        + (f"{who}drück selbst auf Senden." if who else "Drück selbst auf Senden."),
    }


@mcp.tool()
def prepare_message(app: str, text: str, an: str = "", nummer: str = "") -> dict[str, Any]:
    """Bereitet eine WhatsApp (app="whatsapp") oder SMS (app="sms") vor: öffnet das Fenster mit dem
    fertigen Text. Gesendet wird NICHT, das macht Master selbst. text in Ich-Form ausschreiben
    ("dass ich später komme" -> "Ich komme später"), an = Name des Empfängers, nummer nur, wenn
    Master eine genannt hat."""
    return prepare_message_data(app, text, an, nummer)


def set_preview_base(folder: str | None) -> None:
    global _preview_base
    _preview_base = Path(folder).expanduser().resolve() if folder else None


def main() -> None:
    parser = argparse.ArgumentParser(prog="mcp_servers.seiten")
    parser.add_argument("--vorschau-ordner", default=None, help="Ordner der Bau-Aufträge (forge)")
    parser.add_argument("--seite", action="append", default=[], help="eigene Seite: NAME=ADRESSE")
    args = parser.parse_args()
    configure(args.seite)
    set_preview_base(args.vorschau_ordner)
    mcp.run(transport="stdio")
