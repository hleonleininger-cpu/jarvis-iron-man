"""RSS- und Atom-Feeds lesen und nach Themen filtern (M5.7), nur mit der Standardbibliothek.

Feeds kommen von außen: DTDs und Entitäten werden abgewiesen (Schutz gegen XML-Bomben), Texte
werden gekürzt und von HTML befreit.
"""

import re
from dataclasses import dataclass
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from xml.etree import ElementTree

from mcp_servers.web.text import html_text

MAX_TITLE = 200
MAX_SUMMARY = 300
MAX_ITEMS_PER_FEED = 50


class FeedError(Exception):
    """Feed ist kein lesbares RSS/Atom (deutsche Meldung)."""


@dataclass(frozen=True)
class Item:
    quelle: str  # Name des Feeds aus jarvis.toml
    titel: str
    adresse: str
    zeit: datetime | None
    text: str


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(node: ElementTree.Element, name: str) -> ElementTree.Element | None:
    for child in node:
        if _local(child.tag) == name:
            return child
    return None


def _text(node: ElementTree.Element, name: str) -> str:
    child = _child(node, name)
    return "".join(child.itertext()).strip() if child is not None else ""


def _date(raw: str) -> datetime | None:
    raw = raw.strip()
    if not raw:
        return None
    try:
        value = parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        try:
            value = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return None
    if not 1990 <= value.year <= 2100:  # Platzhalter wie 0001-01-01 oder 9999-12-31
        return None
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _plain(raw: str, limit: int) -> str:
    if "<" in raw:
        raw = html_text(raw.encode("utf-8"), "utf-8")[1]
    return " ".join(raw.split())[:limit]


def parse_feed(body: bytes, source: str) -> list[Item]:
    if b"\x00" in body[:200]:  # UTF-16 und -32: darin fände die Prüfung nichts
        raise FeedError("Der Feed hat einen ungewohnten Zeichensatz.")
    if b"<!DOCTYPE" in body[:4096].upper() or b"<!ENTITY" in body.upper():
        raise FeedError("Der Feed enthält unerlaubte Bausteine (DTD).")
    try:
        root = ElementTree.fromstring(body)
    except (ElementTree.ParseError, LookupError, ValueError):
        raise FeedError("Das ist kein lesbarer RSS- oder Atom-Feed.") from None
    items: list[Item] = []
    for node in root.iter():
        kind = _local(node.tag)
        if kind not in ("item", "entry"):
            continue
        title = _plain(_text(node, "title"), MAX_TITLE)
        if kind == "item":
            link = _text(node, "link")
            when = _date(_text(node, "pubDate") or _text(node, "date"))
            summary = _text(node, "description")
        else:
            links = [c for c in node if _local(c.tag) == "link"]
            articles = [c for c in links if c.get("rel", "alternate") == "alternate"]
            link_node = next(iter(articles or links), None)
            link = (link_node.get("href") or "") if link_node is not None else ""
            when = _date(_text(node, "updated") or _text(node, "published"))
            summary = _text(node, "summary") or _text(node, "content")
        if title:
            items.append(Item(source, title, link.strip(), when, _plain(summary, MAX_SUMMARY)))
        if len(items) >= MAX_ITEMS_PER_FEED:
            break
    return items


def matcher(words: list[str]) -> re.Pattern[str]:
    """Ganze Wörter, Groß/klein egal ("KI" trifft nicht "Kiel")."""
    alternatives = "|".join(re.escape(w.strip()) for w in words if w.strip())
    return re.compile(rf"(?<!\w)(?:{alternatives})(?!\w)", re.IGNORECASE)


def newest(items: list[Item], words: list[str] | None, limit: int) -> list[Item]:
    """Die neuesten passenden Meldungen, gleiche Schlagzeilen nur einmal."""
    pattern = matcher(words) if words else None
    seen: set[str] = set()
    chosen: list[Item] = []
    oldest = datetime.min.replace(tzinfo=UTC)
    for item in sorted(items, key=lambda i: i.zeit or oldest, reverse=True):
        key = item.titel.casefold()
        if key in seen:
            continue
        if pattern and not pattern.search(f"{item.titel} {item.text}"):
            continue
        seen.add(key)
        chosen.append(item)
        if len(chosen) >= limit:
            break
    return chosen
