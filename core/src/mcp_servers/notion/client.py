"""Notion-API-Client: Lesen, und als einzige Schreibaktion NEUE Seiten anlegen (ADR-017).

Es gibt hier keinen Endpunkt zum Ändern, Archivieren, Löschen oder Kommentieren. Die beiden
Allowlists unten sind die einzige Stelle, die Requests zulässt; alles andere wird vor dem Netz
verworfen. Rohantworten verlassen dieses Paket nicht (siehe normalize.py).
"""

import http.client
import json
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from mcp_servers.notion.jsonutil import as_dict, as_list
from mcp_servers.redirect import UNCLEAR, UNCLEAR_STATUS, NoRedirect

NOTION_API_URL = "https://api.notion.com/v1"
# Die konfigurierten IDs sind Data-Source-IDs (Schema-Audit im alten Projekt jarvis-os).
NOTION_VERSION = "2026-03-11"
TIMEOUT_SECONDS = 15.0
MAX_QUERY_PAGES = 3  # je 100 Einträge

_UUID = r"[0-9a-fA-F]{8}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{4}-?[0-9a-fA-F]{12}"
# Erlaubte Lesezugriffe: Datenbank abfragen (POST ist hier eine LESE-Abfrage), ihr Schema,
# Seite und deren Blöcke, und die Suche nach Datenbanken (Einrichtungshelfer, nur lesend).
ALLOWED_REQUESTS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("POST", re.compile(rf"^/data_sources/{_UUID}/query$")),
    ("GET", re.compile(rf"^/data_sources/{_UUID}$")),
    ("GET", re.compile(rf"^/pages/{_UUID}$")),
    ("GET", re.compile(rf"^/blocks/{_UUID}/children$")),
    ("POST", re.compile(r"^/search$")),
)
# Die einzige erlaubte Schreibaktion: eine neue Seite anlegen. Aufgerufen wird sie nur vom
# Werkzeug notion_add_entry, und das verlangt die Bestätigung des Nutzers (Policy).
WRITE_REQUESTS: tuple[tuple[str, re.Pattern[str]], ...] = (("POST", re.compile(r"^/pages$")),)

ERROR_TEXTS: dict[str, str] = {
    "not_configured": "Kein Notion-Token gesetzt. Bitte 'jarvis secrets set notion' ausführen.",
    "keyring_unavailable": (
        "Der OS-Schlüsselbund ist nicht verfügbar; der Notion-Token ist nicht lesbar."
    ),
    "unauthorized": (
        "Notion hat den Token abgelehnt (ungültig oder widerrufen). "
        "Bitte 'jarvis secrets set notion' erneut ausführen."
    ),
    "not_found": (
        "Die Datenbank bzw. Seite wurde nicht gefunden oder ist nicht mit der Integration "
        "geteilt (in Notion: Seite > Verbindungen > Integration hinzufügen)."
    ),
    "invalid_request": (
        "Notion hat die Anfrage abgelehnt (z. B. ist die ID eine Datenbank statt einer Seite)."
    ),
    "rate_limited": "Notion begrenzt gerade die Anfragen. Bitte später erneut versuchen.",
    "write_unclear": f"Notion hat nicht geantwortet. {UNCLEAR}",
    "unavailable": "Notion ist gerade nicht erreichbar.",
    "invalid_response": "Notion lieferte eine unerwartete Antwort.",
    "forbidden_request": "Dieser Notion-Zugriff ist nicht erlaubt.",
    "write_denied": (
        "Notion hat das Anlegen abgelehnt. Die Integration braucht die Berechtigung 'Inhalte "
        "einfügen' und Zugriff auf die Datenbank (Seite > Verbindungen)."
    ),
    "no_title_property": "Die Datenbank hat keine Titel-Spalte; dort kann nichts angelegt werden.",
}


class NotionError(Exception):
    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason

    @property
    def text(self) -> str:
        return ERROR_TEXTS.get(self.reason, ERROR_TEXTS["unavailable"])


@dataclass(frozen=True)
class Response:
    status: int
    body: str


# (method, url, headers, body) -> Response. In Tests ersetzt.
Transport = Callable[[str, str, dict[str, str], bytes | None], Response]


_OPENER = urllib.request.build_opener(NoRedirect)


def urllib_transport(
    method: str, url: str, headers: dict[str, str], body: bytes | None
) -> Response:
    request = urllib.request.Request(url, data=body, headers=headers, method=method)  # noqa: S310
    try:
        with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310
            return Response(resp.status, resp.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as err:
        return Response(err.code, err.read().decode("utf-8", "replace"))


def is_notion_id(value: str) -> bool:
    """32 Hex-Zeichen, mit oder ohne Bindestriche (Form der Notion-IDs)."""
    return re.fullmatch(_UUID, value) is not None


def normalize_token(raw: str) -> str:
    """Entfernt Whitespace, ein mitkopiertes 'Bearer ' und umschließende Anführungszeichen."""
    value = raw.strip()
    value = re.sub(r"^Bearer\s+", "", value, flags=re.IGNORECASE)
    return value.strip("\"'").strip()


def log_error(step: str, status: int | None, code: str) -> None:
    """Diagnose: nur Schritt, HTTP-Status und Notion-Fehlercode; nie Token oder Antworttexte."""
    print(f"[notion:{step}] status={status if status is not None else 'n/a'} code={code}",
          file=sys.stderr)  # fmt: skip


def _error_code(body: str) -> str:
    try:
        code = as_dict(json.loads(body)).get("code")
    except ValueError:
        return "n/a"
    return code if isinstance(code, str) else "n/a"


class NotionClient:
    def __init__(self, token: str, transport: Transport = urllib_transport) -> None:
        self._token = normalize_token(token)
        if not self._token:
            raise NotionError("not_configured")
        self._transport = transport
        # True, wenn die letzte Abfrage (Datenbank oder Blöcke) nicht alles geliefert hat.
        self.incomplete = False

    def _request(
        self, step: str, method: str, path: str, body: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        if not any(
            m == method and rx.match(path) for m, rx in (*ALLOWED_REQUESTS, *WRITE_REQUESTS)
        ):
            log_error(step, None, "forbidden_request")
            raise NotionError("forbidden_request")
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Notion-Version": NOTION_VERSION,
            "Content-Type": "application/json",
        }
        payload = json.dumps(body).encode() if body is not None else None
        try:
            response = self._transport(method, f"{NOTION_API_URL}{path}", headers, payload)
        except (OSError, http.client.HTTPException) as exc:
            log_error(step, None, f"network_error:{type(exc).__name__}")
            sent = path == "/pages" and not isinstance(exc, urllib.error.URLError)
            raise NotionError("write_unclear" if sent else "unavailable") from None
        if response.status == 401:
            log_error(step, 401, _error_code(response.body))
            raise NotionError("unauthorized")
        if response.status == 400:
            log_error(step, 400, _error_code(response.body))
            raise NotionError("invalid_request")
        if response.status in (403, 404):
            log_error(step, response.status, _error_code(response.body))
            raise NotionError(
                "write_denied" if method == "POST" and path == "/pages" else "not_found"
            )
        if response.status == 429:
            log_error(step, 429, _error_code(response.body))
            raise NotionError("rate_limited")
        if not 200 <= response.status < 300:
            log_error(step, response.status, _error_code(response.body))
            unclear = path == "/pages" and response.status in UNCLEAR_STATUS
            raise NotionError("write_unclear" if unclear else "unavailable")
        try:
            data: Any = json.loads(response.body)
        except ValueError:
            log_error(step, response.status, "invalid_response:not_json")
            created = path == "/pages"  # angenommen, nur die Antwort ist unlesbar
            raise NotionError("write_unclear" if created else "invalid_response") from None
        result = as_dict(data)
        if not result:
            log_error(step, response.status, "invalid_response:not_object")
            raise NotionError("invalid_response")
        return result

    def query_database(self, source_id: str, step: str) -> list[dict[str, Any]]:
        """Alle Einträge einer Datenbank (bis zu MAX_QUERY_PAGES Seiten). Nur Lesen."""
        results: list[dict[str, Any]] = []
        cursor: str | None = None
        self.incomplete = False
        for page_number in range(1, MAX_QUERY_PAGES + 1):
            body: dict[str, Any] = {"page_size": 100}
            if cursor:
                body["start_cursor"] = cursor
            data = self._request(step, "POST", f"/data_sources/{source_id}/query", body)
            if not isinstance(data.get("results"), list):
                log_error(step, 200, "invalid_response:no_results")
                raise NotionError("invalid_response")
            results += [d for d in map(as_dict, as_list(data["results"])) if d]
            next_cursor = data.get("next_cursor")
            if not data.get("has_more") or not isinstance(next_cursor, str):
                break
            cursor = next_cursor
            self.incomplete = page_number == MAX_QUERY_PAGES
        return results

    def search_data_sources(self) -> list[dict[str, Any]]:
        """Alle Datenbanken, die die Integration sehen darf (bis zu 300). Nur Lesen."""
        results: list[dict[str, Any]] = []
        cursor: str | None = None
        for _ in range(MAX_QUERY_PAGES):
            body: dict[str, Any] = {
                "filter": {"property": "object", "value": "data_source"},
                "page_size": 100,
            }
            if cursor:
                body["start_cursor"] = cursor
            data = self._request("DISCOVER", "POST", "/search", body)
            if not isinstance(data.get("results"), list):
                log_error("DISCOVER", 200, "invalid_response:no_results")
                raise NotionError("invalid_response")
            results += [d for d in map(as_dict, as_list(data["results"])) if d]
            next_cursor = data.get("next_cursor")
            if not data.get("has_more") or not isinstance(next_cursor, str):
                break
            cursor = next_cursor
        return results

    def title_property(self, source_id: str, step: str) -> str:
        """Name der Titel-Spalte einer Datenbank (liest nur das Schema)."""
        data = self._request(step, "GET", f"/data_sources/{source_id}")
        for name, prop in as_dict(data.get("properties")).items():
            if as_dict(prop).get("type") == "title":
                return name
        log_error(step, 200, "invalid_response:no_title_property")
        raise NotionError("no_title_property")

    def add_entry(
        self, source_id: str, title_property: str, title: str, paragraphs: list[str], step: str
    ) -> dict[str, Any]:
        """Legt in der Datenbank EINE neue Seite mit Titel und optionalem Text an."""
        body: dict[str, Any] = {
            "parent": {"type": "data_source_id", "data_source_id": source_id},
            "properties": {
                title_property: {"title": [{"type": "text", "text": {"content": title}}]}
            },
            "children": [
                {
                    "object": "block",
                    "type": "paragraph",
                    "paragraph": {"rich_text": [{"type": "text", "text": {"content": text}}]},
                }
                for text in paragraphs
            ],
        }
        return self._request(step, "POST", "/pages", body)

    def get_page(self, page_id: str) -> dict[str, Any]:
        return self._request("PAGE", "GET", f"/pages/{page_id}")

    def get_blocks(self, page_id: str) -> list[dict[str, Any]]:
        """Die ersten Blöcke der Seite; `incomplete` sagt, ob es weitere gibt."""
        data = self._request("BLOCKS", "GET", f"/blocks/{page_id}/children")
        if not isinstance(data.get("results"), list):
            raise NotionError("invalid_response")
        self.incomplete = bool(data.get("has_more"))
        return [d for d in map(as_dict, as_list(data["results"])) if d]
