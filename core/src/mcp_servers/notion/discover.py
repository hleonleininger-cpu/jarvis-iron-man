"""Einrichtungshelfer: listet die Datenbanken, die die Integration sehen darf (NUR LESEN).

Nutzt ausschließlich den lesenden Such-Endpunkt aus der Allowlist des Clients; keine IDs im Code,
alles kommt live von Notion. Daraus entstehen Variablennamen (NOTION_DB_<NAME>) und ein
einfügbarer jarvis.toml-Block.
"""

import re
from dataclasses import dataclass
from typing import Any

from mcp_servers.notion.client import NotionClient
from mcp_servers.notion.jsonutil import as_dict, as_list

ENV_PREFIX = "NOTION_DB_"
_UMLAUTS = str.maketrans(
    {"ä": "AE", "ö": "OE", "ü": "UE", "Ä": "AE", "Ö": "OE", "Ü": "UE", "ß": "SS"}
)
NO_DATABASES_HINT = (
    "Es wurde keine Datenbank gefunden. Teile deine Datenbanken in Notion mit der Integration "
    "(Datenbank oder übergeordnete Seite öffnen > ... > Verbindungen > Integration hinzufügen) "
    "und führe den Befehl erneut aus."
)


@dataclass(frozen=True)
class DiscoveredDatabase:
    title: str
    source_id: str
    env_name: str


def env_name_for(title: str) -> str:
    """'Mission Control' -> NOTION_DB_MISSION_CONTROL (Umlaute: ä -> AE, ß -> SS)."""
    core = re.sub(r"[^A-Z0-9]+", "_", title.translate(_UMLAUTS).upper()).strip("_")
    return f"{ENV_PREFIX}{core or 'DATENBANK'}"


def _title_of(item: dict[str, Any]) -> str:
    text = "".join(str(as_dict(p).get("plain_text", "")) for p in as_list(item.get("title")))
    if not text.strip() and isinstance(item.get("name"), str):
        text = str(item["name"])
    return text.strip() or "Unbenannt"


def discover_databases(client: NotionClient) -> list[DiscoveredDatabase]:
    """Gefundene Datenbanken mit eindeutigen Variablennamen (Duplikate: _2, _3 ...)."""
    found: list[DiscoveredDatabase] = []
    used: set[str] = set()
    for item in client.search_data_sources():
        source_id = item.get("id")
        if not isinstance(source_id, str) or not source_id:
            continue
        title = _title_of(item)
        base = env_name_for(title)
        name, counter = base, 2
        while name in used:
            name, counter = f"{base}_{counter}", counter + 1
        used.add(name)
        found.append(DiscoveredDatabase(title, source_id, name))
    return sorted(found, key=lambda d: d.title.lower())


def toml_block(databases: list[DiscoveredDatabase]) -> str:
    """Fertiger, einfügbarer [mcp_servers.notion]-Block für core/jarvis.toml."""
    lines = [
        "[mcp_servers.notion]",
        'command = "python"',
        'args = ["-m", "mcp_servers.notion"]',
        "",
        "[mcp_servers.notion.env]",
        *(f'{d.env_name} = "{d.source_id}"' for d in databases),
        "",
        "[mcp_servers.notion.tools]",
        'notion_search = "READ"',
        'notion_query = "READ"',
        'notion_get = "READ"',
    ]
    return "\n".join(lines)


def format_report(databases: list[DiscoveredDatabase]) -> str:
    """Lesbare Liste plus Block; bei leerer Liste nur der Hinweis."""
    if not databases:
        return NO_DATABASES_HINT
    width = max(len(d.title) for d in databases)
    lines = [f"Gefundene Notion-Datenbanken: {len(databases)}", ""]
    for d in databases:
        lines.append(f"  {d.title.ljust(width)}  data_source_id: {d.source_id}")
        lines.append(f"  {' ' * width}  Variable:       {d.env_name}")
    lines += [
        "",
        "Kopiere diesen Block in core/jarvis.toml (Variablennamen darfst du anpassen, z. B. "
        f"{ENV_PREFIX}MISSION_CONTROL, {ENV_PREFIX}ACADEMY, {ENV_PREFIX}FORGE, "
        f"{ENV_PREFIX}OLYMPUS, {ENV_PREFIX}VAULT):",
        "",
        toml_block(databases),
    ]
    return "\n".join(lines)
