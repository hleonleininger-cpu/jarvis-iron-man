"""Betriebe ohne eigene Webseite finden (J-012): OpenStreetMap, danach eine Gegenprobe per Websuche.

Ins Netz gehen nur Ort, Branche und für die Gegenprobe Name und Ort des Betriebs. Ohne Konto und
Schlüssel. "Ohne Webseite" heißt immer nur: keine gefunden.
"""

import json
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any, cast

from mcp_servers.weather.server import GEOCODING_URL
from mcp_servers.websearch.server import web_search_data

OVERPASS_URL = "https://overpass-api.de/api/interpreter"
SOURCE = "© OpenStreetMap-Mitwirkende"
USER_AGENT = "lokaler-assistent"
PLACE_SECONDS, SEARCH_SECONDS = 10.0, 45.0
# Ist der Kartendienst voll, weist er sofort ab und nimmt die Anfrage oft kurz darauf an.
RETRY_PAUSES = (5.0, 10.0)
MAP_SECONDS = 65.0  # alle Versuche zusammen
CHECK_SECONDS = 40.0  # so lange darf die Gegenprobe aller Betriebe zusammen dauern
RADIUS_METERS = 6_000
MAX_BYTES = 2_000_000
MAX_FOUND = 200
MAX_WANTED = 5
MAX_TEXT = 120
BUSY = "Der Kartendienst OpenStreetMap ist gerade überlastet. Bitte in ein paar Minuten erneut."

# Branche, wie Master sie sagt -> (Name für die Antwort, Merkmal in OpenStreetMap)
_RESTAURANT = ("Restaurants", '"amenity"="restaurant"')
_CAFE = ("Cafés", '"amenity"="cafe"')
_IMBISS = ("Imbisse", '"amenity"="fast_food"')
_KNEIPE = ("Kneipen und Bars", '"amenity"~"^(bar|pub)$"')
_FRISEUR = ("Friseure", '"shop"="hairdresser"')
_BAECKER = ("Bäckereien", '"shop"="bakery"')
_BLUMEN = ("Blumenläden", '"shop"="florist"')
_METZGER = ("Metzgereien", '"shop"="butcher"')
_WERKSTATT = ("Autowerkstätten", '"shop"="car_repair"')
TRADES: dict[str, tuple[str, str]] = {
    **dict.fromkeys(("restaurant", "restaurants", "gaststätte", "gaststätten"), _RESTAURANT),
    **dict.fromkeys(("lokal", "lokale"), _RESTAURANT),
    **dict.fromkeys(("café", "cafés", "cafe", "cafes"), _CAFE),
    **dict.fromkeys(("imbiss", "imbisse", "dönerladen", "dönerläden"), _IMBISS),
    **dict.fromkeys(("kneipe", "kneipen", "bar", "bars"), _KNEIPE),
    **dict.fromkeys(("friseur", "friseure", "friseursalon", "friseursalons"), _FRISEUR),
    **dict.fromkeys(("bäcker", "bäckerei", "bäckereien"), _BAECKER),
    **dict.fromkeys(("blumenladen", "blumenläden"), _BLUMEN),
    **dict.fromkeys(("metzger", "metzgerei", "metzgereien"), _METZGER),
    **dict.fromkeys(("autowerkstatt", "autowerkstätten", "werkstatt", "werkstätten"), _WERKSTATT),
}
# Wörter, die in vielen Namen stehen und deshalb keine Seite einem Betrieb zuordnen.
_COMMON = frozenset(
    [
        "restaurant",
        "ristorante",
        "trattoria",
        "pizzeria",
        "gaststätte",
        "gasthaus",
        "gasthof",
        "imbiss",
        "grill",
        "haus",
        "cafe",
        "café",
        "bistro",
        "bar",
        "kneipe",
        "friseur",
        "salon",
        "hair",
        "bäckerei",
        "blumen",
        "metzgerei",
        "autowerkstatt",
        "döner",
        "kebab",
        "pizza",
        "pasta",
        "sushi",
        "asia",
        "china",
        "thai",
        "alte",
        "alter",
        "altes",
        "neue",
        "neuer",
        "zum",
        "zur",
        "und",
        "the",
        "der",
        "die",
        "das",
    ]
)


# Schreibweise von OpenStreetMap -> deutsch
_GERMAN = {
    "Tu": "Di", "We": "Mi", "Th": "Do", "Su": "So", "PH": "Feiertag", "off": "geschlossen",
    "italian": "italienisch", "turkish": "türkisch", "greek": "griechisch", "indian": "indisch",
    "chinese": "chinesisch", "german": "deutsch", "asian": "asiatisch", "regional": "regional",
    "vietnamese": "vietnamesisch", "japanese": "japanisch", "spanish": "spanisch",
    "arab": "arabisch", "croatian": "kroatisch", "coffee_shop": "Kaffee",
    "fish": "Fisch", "seafood": "Meeresfrüchte", "tamil": "tamilisch",
}  # fmt: skip


class SucheError(Exception):
    """Erwarteter Fehler mit nutzerlesbarer Meldung."""


def fetch(url: str, data: dict[str, str] | None, seconds: float) -> bytes:
    """GET oder (mit `data`) POST. Wird in Tests ersetzt (keine Netzzugriffe)."""
    body = urllib.parse.urlencode(data).encode() if data else None
    request = urllib.request.Request(url, data=body, headers={"User-Agent": USER_AGENT})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=seconds) as resp:  # noqa: S310
            return resp.read(MAX_BYTES)
    except urllib.error.HTTPError as exc:
        if exc.code in (429, 502, 503, 504):
            raise SucheError(BUSY) from exc
        raise SucheError(f"Die Suche nach Betrieben scheitert (HTTP {exc.code}).") from exc
    except TimeoutError as exc:
        raise SucheError(BUSY) from exc
    except (urllib.error.URLError, OSError) as exc:
        raise SucheError("Für die Suche nach Betrieben fehlt gerade die Verbindung.") from exc


def _json(body: bytes) -> dict[str, Any]:
    try:
        found: Any = json.loads(body)
    except ValueError:
        found = None
    if not isinstance(found, dict):
        raise SucheError("Die Antwort auf die Suche nach Betrieben war nicht lesbar.")
    return cast("dict[str, Any]", found)


def _place(name: str) -> tuple[str, float, float]:
    query = urllib.parse.urlencode({"name": name, "count": "1", "language": "de"})
    hits: Any = _json(fetch(f"{GEOCODING_URL}?{query}", None, PLACE_SECONDS)).get("results")
    try:
        return str(hits[0]["name"]), float(hits[0]["latitude"]), float(hits[0]["longitude"])
    except (TypeError, LookupError, ValueError):
        raise SucheError(f"Den Ort '{name[:60]}' finde ich nicht.") from None


def _line(value: object) -> str:
    """Eine kurze Zeile ohne Steuerzeichen: Die Einträge schreibt jeder, der mag."""
    kept = "".join(c if unicodedata.category(c)[0] != "C" else " " for c in str(value or ""))
    return " ".join(kept.replace("|", " ").split())[:MAX_TEXT]


def _german_word(match: re.Match[str]) -> str:
    return _GERMAN.get(match[0], match[0])


def _business(tags: dict[str, Any], place: str) -> dict[str, str]:
    street = f"{_line(tags.get('addr:street'))} {_line(tags.get('addr:housenumber'))}".strip()
    city = f"{_line(tags.get('addr:postcode'))} {_line(tags.get('addr:city')) or place}".strip()
    hours = re.sub(r"\b[A-Za-z]{2,3}\b", _german_word, _line(tags.get("opening_hours")))
    return {
        "name": _line(tags.get("name")),
        "adresse": f"{street}, {city}" if street else "",
        "telefon": _line(tags.get("phone") or tags.get("contact:phone")),
        "oeffnungszeiten": hours,
        "kueche": re.sub(r"\w+", _german_word, _line(tags.get("cuisine"))).replace(";", ", "),
    }


def _ask_map(query: str) -> dict[str, Any]:
    end = time.monotonic() + MAP_SECONDS
    seconds = SEARCH_SECONDS
    for pause in RETRY_PAUSES:
        try:
            return _json(fetch(OVERPASS_URL, {"data": query}, seconds))
        except SucheError as exc:
            seconds = min(SEARCH_SECONDS, end - time.monotonic() - pause)
            if str(exc) != BUSY or seconds <= 0:
                raise
        time.sleep(pause)
    return _json(fetch(OVERPASS_URL, {"data": query}, seconds))


def candidates(place: str, trade: str) -> tuple[str, list[dict[str, str]]]:
    """(Ort, Betriebe ohne eingetragene Webseite), die mit den meisten Angaben zuerst."""
    name, lat, lon = _place(place)
    empty = "".join(f'[!"{k}"]' for k in ("website", "contact:website", "url", "brand"))
    query = (
        f'[out:json][timeout:{SEARCH_SECONDS:.0f}];nwr[{TRADES[trade][1]}]["name"]{empty}'
        f"(around:{RADIUS_METERS},{lat},{lon});out tags {MAX_FOUND};"
    )
    answer = _ask_map(query)
    elements: Any = answer.get("elements")
    if not isinstance(elements, list) or "timed out" in str(answer.get("remark", "")):
        raise SucheError(BUSY)
    found: dict[str, dict[str, str]] = {}
    for element in cast("list[Any]", elements):
        tags: Any = cast("dict[str, Any]", element).get("tags") if isinstance(element, dict) else {}
        entry = _business(cast("dict[str, Any]", tags), name) if isinstance(tags, dict) else {}
        if entry.get("name"):
            found.setdefault(entry["name"].casefold(), entry)
    known = ("adresse", "telefon", "oeffnungszeiten")
    return name, sorted(found.values(), key=lambda e: (-sum(bool(e[k]) for k in known), e["name"]))


def _squeezed(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text.casefold().replace("ß", "ss"))
    return "".join(c for c in plain if c.isascii() and c.isalnum())


def own_site(name: str, place: str) -> tuple[str | None, bool]:
    """(gefundene eigene Seite, geprüft?). Eigen heißt: Der Name steht in der Domain."""
    words = [w for w in re.findall(r"\w+", name.casefold()) if w not in _COMMON]
    marks = {_squeezed(w) for w in words} | {_squeezed(name), _squeezed(" ".join(words))}
    # Umlaute stehen in Domains mal als "ue", mal als "u".
    marks |= {_squeezed(re.sub("[äöü]", lambda m: m[0] + "e", w)) for w in words}
    marks = {m for m in marks if len(m) >= 4 and m != _squeezed(place) and m not in _COMMON}
    if not marks:
        return None, False
    result = web_search_data(f"{name} {place}")
    if result.get("ok") is not True:
        return None, False
    for hit in cast("list[dict[str, str]]", result["treffer"]):
        host = (urllib.parse.urlsplit(hit["adresse"]).hostname or "").removeprefix("www.")
        if any(mark in _squeezed(host.rsplit(".", 1)[0]) for mark in marks):
            return host, True
    return None, True


def without_site(
    entries: list[dict[str, str]],
    place: str,
    wanted: int,
    clock: Callable[[], float] = time.monotonic,
) -> list[dict[str, Any]]:
    """Die ersten Betriebe, zu denen auch die Websuche keine eigene Seite findet."""
    result: list[dict[str, Any]] = []
    end = clock() + CHECK_SECONDS
    failed = 0
    for entry in entries[: wanted * 3]:
        if len(result) == wanted:
            break
        site, checked = (None, False)
        if failed < 2 and clock() < end:  # lehnt die Websuche ab, dann nicht weiter bohren
            site, checked = own_site(entry["name"], place)
            failed = 0 if checked else failed + 1
        if site is None:
            result.append({**entry, "geprueft": checked})
    return result
