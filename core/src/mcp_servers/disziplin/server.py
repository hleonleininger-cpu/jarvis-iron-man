"""MCP-Server `disziplin`: liest den Stand von Masters Disziplin-App und trägt Weniges ein (M6.12).

Ruft die Edge Function `jarvis-heute` der App auf (GET, Header x-jarvis-secret). Adresse und
Geheimnis stehen im OS-Schlüsselbund (Dienst "jarvis", Eintrag "disziplin", JSON {"url", "secret"}).
Schreiben geht nur über die Edge Function `jarvis-schreiben` (Adresse = die der Lese-Funktion mit
`jarvis-schreiben` statt `jarvis-heute`) und nur für zwei Aktionen: Hausaufgabe anlegen, Wasser
eintragen. Beides holt der Core vorher per Rückfrage ein (Vorschau-Werkzeuge).
Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core. Das ist der einzige
Weg dieses Servers ins Internet; er schreibt nichts.
"""

import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any, cast

import keyring
from keyring.errors import KeyringError
from mcp.server.mcpserver import MCPServer

KEYRING_SERVICE = "jarvis"
KEYRING_ENTRY = "disziplin"
TIMEOUT_SECONDS = 10
MAX_BYTES = 200_000

mcp = MCPServer("disziplin", log_level="WARNING")

Fetch = Callable[[str, str], bytes]
Send = Callable[[str, str, dict[str, Any]], bytes]
MAX_ML = 2000
MAX_MINUTES = 600


def _fail(message: str, reason: str) -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def load_access() -> tuple[str, str] | None:
    try:
        raw = keyring.get_password(KEYRING_SERVICE, KEYRING_ENTRY)
        data: Any = json.loads(raw) if raw else None
        return (str(data["url"]), str(data["secret"])) if data else None
    except (KeyringError, ValueError, KeyError, TypeError):
        return None


def http_fetch(url: str, secret: str) -> bytes:
    request = urllib.request.Request(url, headers={"x-jarvis-secret": secret})  # noqa: S310
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
        return response.read(MAX_BYTES)


def http_post(url: str, secret: str, body: dict[str, Any]) -> bytes:
    request = urllib.request.Request(  # noqa: S310
        url,
        data=json.dumps(body).encode(),
        headers={"x-jarvis-secret": secret, "content-type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
        return response.read(MAX_BYTES)


def _write_url(read_url: str) -> str:
    return read_url.replace("jarvis-heute", "jarvis-schreiben")


def _write(body: dict[str, Any], send: Send) -> dict[str, Any]:
    access = load_access()
    if access is None:
        return _fail(
            "Die Disziplin-App ist nicht eingerichtet (jarvis secrets set disziplin).",
            "not_configured",
        )
    url, secret = access
    if not url.startswith("https://") or "jarvis-heute" not in url:
        return _fail("Die gespeicherte Adresse ist ungültig.", "invalid_input")
    try:
        data: Any = json.loads(send(_write_url(url), secret, body))
    except urllib.error.HTTPError as exc:
        reason = "forbidden" if exc.code in (401, 403) else "http_error"
        return _fail(f"Die Disziplin-App antwortet mit Status {exc.code}.", reason)
    except (OSError, ValueError):
        return _fail("Die Disziplin-App ist nicht erreichbar.", "unreachable")
    if not isinstance(data, dict) or cast("dict[str, Any]", data).get("ok") is not True:
        return _fail("Die Disziplin-App hat die Änderung nicht angenommen.", "rejected")
    return {"ok": True, "quelle": "Disziplin-App (live)", **data}


def _homework_body(fach: str, titel: str, faellig: str, minuten: int) -> dict[str, Any] | str:
    if not fach.strip():
        return "Das Fach fehlt."
    if faellig and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", faellig):
        return "Fällig bitte als JJJJ-MM-TT."
    if not 5 <= minuten <= MAX_MINUTES:
        return f"Der Aufwand muss zwischen 5 und {MAX_MINUTES} Minuten liegen."
    return {
        "aktion": "hausaufgabe",
        "fach": fach.strip(),
        "titel": titel.strip(),
        "faellig": faellig,
        "minuten": minuten,
    }


def preview_homework_data(fach: str, titel: str, faellig: str, minuten: int) -> dict[str, Any]:
    body = _homework_body(fach, titel, faellig, minuten)
    if isinstance(body, str):
        return _fail(body, "invalid_input")
    due = f", fällig {faellig}" if faellig else ""
    text = (
        f"Hausaufgabe in der Disziplin-App anlegen: {body['fach']}, "
        f"{titel.strip() or 'Hausaufgabe'}{due}, {minuten} Minuten"
    )
    return {"ok": True, "vorschau": text, "frage": "Anlegen?"}


def homework_data(
    fach: str, titel: str, faellig: str, minuten: int, send: Send = http_post
) -> dict[str, Any]:
    body = _homework_body(fach, titel, faellig, minuten)
    return _fail(body, "invalid_input") if isinstance(body, str) else _write(body, send)


def preview_water_data(ml: int) -> dict[str, Any]:
    if not 1 <= ml <= MAX_ML:
        return _fail(f"Die Menge muss zwischen 1 und {MAX_ML} ml liegen.", "invalid_input")
    return {"ok": True, "vorschau": f"{ml} ml Wasser für heute eintragen", "frage": "Eintragen?"}


def water_data(ml: int, send: Send = http_post) -> dict[str, Any]:
    if not 1 <= ml <= MAX_ML:
        return _fail(f"Die Menge muss zwischen 1 und {MAX_ML} ml liegen.", "invalid_input")
    return _write({"aktion": "wasser", "ml": ml}, send)


def _homework_id(hw_id: str) -> str | None:
    hw_id = hw_id.strip()
    return hw_id if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", hw_id) else None


def preview_homework_state_data(hw_id: str, aktion: str) -> dict[str, Any]:
    if _homework_id(hw_id) is None:
        return _fail("Die Nummer der Hausaufgabe fehlt (siehe disziplin_heute).", "invalid_input")
    what = "als erledigt markieren" if aktion == "erledigt" else "löschen"
    return {
        "ok": True,
        "vorschau": f"Hausaufgabe {hw_id.strip()} in der Disziplin-App {what}",
        "frage": "Ausführen?",
    }


def homework_state_data(hw_id: str, aktion: str, send: Send = http_post) -> dict[str, Any]:
    clean = _homework_id(hw_id)
    if clean is None or aktion not in ("erledigt", "loeschen"):
        return _fail("Die Nummer der Hausaufgabe fehlt (siehe disziplin_heute).", "invalid_input")
    return _write({"aktion": f"hausaufgabe_{aktion}", "id": clean}, send)


def today_data(fetch: Fetch = http_fetch) -> dict[str, Any]:
    access = load_access()
    if access is None:
        return _fail(
            "Die Disziplin-App ist nicht eingerichtet (jarvis secrets set disziplin).",
            "not_configured",
        )
    url, secret = access
    if not url.startswith("https://"):
        return _fail("Die Adresse muss mit https:// beginnen.", "invalid_input")
    try:
        data: Any = json.loads(fetch(url, secret))
    except urllib.error.HTTPError as exc:
        reason = "forbidden" if exc.code in (401, 403) else "http_error"
        return _fail(f"Die Disziplin-App antwortet mit Status {exc.code}.", reason)
    except (OSError, ValueError):
        return _fail("Die Disziplin-App ist nicht erreichbar.", "unreachable")
    if not isinstance(data, dict):
        return _fail("Unerwartete Antwort der Disziplin-App.", "bad_response")
    result = cast("dict[str, Any]", data)
    entries: object = result.get("hausaufgaben")
    if isinstance(entries, list):
        # Gelöschte bleiben als {"v": null} in der Datenbank; das Modell hielt sie für offen.
        result["hausaufgaben"] = [
            e
            for e in cast("list[object]", entries)
            if not (isinstance(e, dict) and "v" in e and cast("dict[str, Any]", e)["v"] is None)
        ]
    return {"ok": True, "quelle": "Disziplin-App (live)", **result}


@mcp.tool()
def disziplin_heute() -> dict[str, Any]:
    """Liest aus Masters Disziplin-App: Tageslog von heute (erledigte Blöcke, Wasser, Lernzeit),
    Serie/Punkte und offene Hausaufgaben. Nur lesend."""
    return today_data()


@mcp.tool()
def preview_disziplin_hausaufgabe(
    fach: str, titel: str = "", faellig: str = "", minuten: int = 60
) -> dict[str, Any]:
    """Interne Vorschau für disziplin_hausaufgabe (schreibt nichts)."""
    return preview_homework_data(fach, titel, faellig, minuten)


@mcp.tool()
def disziplin_hausaufgabe(
    fach: str, titel: str = "", faellig: str = "", minuten: int = 60
) -> dict[str, Any]:
    """Legt in Masters Disziplin-App eine Hausaufgabe an. fällig als JJJJ-MM-TT (optional),
    minuten = geschätzter Aufwand. Direkt aufrufen: die Rückfrage holt das System selbst ein."""
    return homework_data(fach, titel, faellig, minuten)


@mcp.tool()
def preview_disziplin_wasser(ml: int) -> dict[str, Any]:
    """Interne Vorschau für disziplin_wasser (schreibt nichts)."""
    return preview_water_data(ml)


@mcp.tool()
def disziplin_wasser(ml: int) -> dict[str, Any]:
    """Trägt in Masters Disziplin-App Wasser für heute ein (1 bis 2000 ml). Direkt aufrufen: die
    Rückfrage holt das System selbst ein."""
    return water_data(ml)


@mcp.tool()
def preview_disziplin_hausaufgabe_erledigt(id: str) -> dict[str, Any]:
    """Interne Vorschau für disziplin_hausaufgabe_erledigt (schreibt nichts)."""
    return preview_homework_state_data(id, "erledigt")


@mcp.tool()
def disziplin_hausaufgabe_erledigt(id: str) -> dict[str, Any]:
    """Markiert in Masters Disziplin-App eine Hausaufgabe als erledigt. id steht in
    disziplin_heute unter hausaufgaben. Direkt aufrufen: die Rückfrage holt das System ein."""
    return homework_state_data(id, "erledigt")


@mcp.tool()
def preview_disziplin_hausaufgabe_loeschen(id: str) -> dict[str, Any]:
    """Interne Vorschau für disziplin_hausaufgabe_loeschen (schreibt nichts)."""
    return preview_homework_state_data(id, "loeschen")


@mcp.tool()
def disziplin_hausaufgabe_loeschen(id: str) -> dict[str, Any]:
    """Löscht in Masters Disziplin-App eine Hausaufgabe. id steht in disziplin_heute unter
    hausaufgaben. Direkt aufrufen: die Rückfrage holt das System selbst ein."""
    return homework_state_data(id, "loeschen")


def main() -> None:
    mcp.run(transport="stdio")
