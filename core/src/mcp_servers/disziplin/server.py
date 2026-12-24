"""MCP-Server `disziplin`: liest den Stand von Masters Disziplin-App und trägt Weniges ein (M6.12).

Ruft die Edge Function `jarvis-heute` der App auf (GET, Header x-jarvis-secret). Adresse und
Geheimnis stehen im OS-Schlüsselbund (Dienst "jarvis", Eintrag "disziplin", JSON {"url", "secret"}).
Geschrieben wird über die Edge Functions `jarvis-schreiben` (Hausaufgabe, Wasser) und
`jarvis-api` (Schritte, Schlaf, Abhaken, Essen, Gewohnheit; Adresse = die der Lese-Funktion mit
dem anderen Namen statt `jarvis-heute`). Jeden Schreibzugriff holt der Core vorher per Rückfrage
ein (Vorschau-Werkzeuge). Tagebuch und Stimmung haben mit Absicht kein Werkzeug.
Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core.
"""

import http.client
import json
import re
import urllib.error
import urllib.request
from collections.abc import Callable
from datetime import date
from typing import Any, cast

import keyring
from keyring.errors import KeyringError
from mcp.server.mcpserver import MCPServer

from mcp_servers.redirect import UNCLEAR, UNCLEAR_STATUS, NoRedirect

KEYRING_SERVICE = "jarvis"
KEYRING_ENTRY = "disziplin"
TIMEOUT_SECONDS = 10
MAX_BYTES = 200_000

mcp = MCPServer("disziplin", log_level="WARNING")

_OPENER = urllib.request.build_opener(NoRedirect)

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
    with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
        return response.read(MAX_BYTES)


def http_post(url: str, secret: str, body: dict[str, Any]) -> bytes:
    request = urllib.request.Request(  # noqa: S310
        url,
        data=json.dumps(body).encode(),
        headers={"x-jarvis-secret": secret, "content-type": "application/json"},
        method="POST",
    )
    with _OPENER.open(request, timeout=TIMEOUT_SECONDS) as response:  # noqa: S310
        return response.read(MAX_BYTES)


def _write_url(read_url: str) -> str:
    return read_url.replace("jarvis-heute", "jarvis-schreiben")


def _no_answer(exc: Exception, dry_run: bool = False) -> dict[str, Any]:
    refused = isinstance(exc, urllib.error.URLError) and not isinstance(exc, urllib.error.HTTPError)
    if dry_run or refused:  # nichts geschrieben
        return _fail("Die Disziplin-App ist nicht erreichbar.", "unreachable")
    return _fail(f"Die Disziplin-App hat nicht geantwortet. {UNCLEAR}", "unklar")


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
        if exc.code in UNCLEAR_STATUS:
            return _no_answer(exc)
        reason = "forbidden" if exc.code in (401, 403) else "http_error"
        return _fail(f"Die Disziplin-App antwortet mit Status {exc.code}.", reason)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        return _no_answer(exc)
    if not isinstance(data, dict) or cast("dict[str, Any]", data).get("ok") is not True:
        return _fail("Die Disziplin-App hat die Änderung nicht angenommen.", "rejected")
    return {"ok": True, "quelle": "Disziplin-App (live)", **data}


def _homework_body(fach: str, titel: str, faellig: str, minuten: int) -> dict[str, Any] | str:
    if not fach.strip():
        return "Das Fach fehlt."
    if not titel.strip():
        return "Der Titel fehlt (was ist zu tun?)."
    try:
        if faellig and f"{date.fromisoformat(faellig)}" != faellig:
            raise ValueError
    except ValueError:
        return "Fällig bitte als JJJJ-MM-TT, und den Tag muss es geben."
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
        f"{titel.strip()}{due}, {minuten} Minuten"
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


def _entry_body(aktion: str, wert: int, text: str, mahlzeit: str) -> dict[str, Any] | str:
    """Anfrage an `jarvis-api` oder die Meldung, was fehlt. Grenzen wie in der App."""
    text = text.strip()
    if aktion == "schritte":
        if not 0 <= wert <= 100_000:
            return "Schritte bitte von 0 bis 100000."
        return {"aktion": "schritte", "schritte": wert}
    if aktion == "schlaf":
        if not 180 <= wert <= 720:
            return "Schlafdauer bitte in Minuten, von 180 bis 720."
        return {"aktion": "schlaf_dauer", "minuten": wert}
    if aktion == "abhaken":
        return {"aktion": "abhaken", "was": text} if text else "Was soll abgehakt werden?"
    if aktion == "essen":
        if mahlzeit not in ("frueh", "mittag", "abend", "snack"):
            return "Mahlzeit: frueh, mittag, abend oder snack."
        if not text:
            return "Was gab es zu essen?"
        return {"aktion": "essen", "mahlzeit": mahlzeit, "text": text}
    if aktion == "gewohnheit":
        if not text or not 1 <= wert <= MAX_MINUTES:
            return f"Name der Gewohnheit und Minuten (1 bis {MAX_MINUTES})."
        return {"aktion": "gewohnheit", "name": text, "minuten": wert}
    return "Möglich: schritte, schlaf, abhaken, essen, gewohnheit."


def _app_reason(exc: urllib.error.HTTPError) -> str:
    """Der feste Hinweis der App ("Mehrere Punkte passen"), sonst leer."""
    try:
        answer: Any = json.loads(exc.read(MAX_BYTES))
        return str(answer["fehler"]["hinweis"])[:200]
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return ""


def _api_write(body: dict[str, Any], send: Send) -> dict[str, Any]:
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
        data: Any = json.loads(
            send(url.replace("jarvis-heute", "jarvis-api"), secret, {"v": 1, **body})
        )
    except urllib.error.HTTPError as exc:
        hint = _app_reason(exc)
        if exc.code in UNCLEAR_STATUS and not hint:
            return _no_answer(exc, dry_run=body.get("trocken") is True)
        reason = "forbidden" if exc.code in (401, 403) else "rejected" if hint else "http_error"
        return _fail(hint or f"Die Disziplin-App antwortet mit Status {exc.code}.", reason)
    except (OSError, ValueError, http.client.HTTPException) as exc:
        return _no_answer(exc, dry_run=body.get("trocken") is True)
    answer = cast("dict[str, Any]", data) if isinstance(data, dict) else {}
    values: object = answer.get("daten")
    if answer.get("ok") is not True or not isinstance(values, dict):
        return _fail("Die Disziplin-App hat die Änderung nicht angenommen.", "rejected")
    return {"ok": True, "quelle": "Disziplin-App (live)", **cast("dict[str, Any]", values)}


def preview_entry_data(
    aktion: str, wert: int = 0, text: str = "", mahlzeit: str = "", send: Send = http_post
) -> dict[str, Any]:
    """Trockenlauf der App: sagt, was sich ändern würde, und schreibt nichts."""
    body = _entry_body(aktion, wert, text, mahlzeit)
    if isinstance(body, str):
        return _fail(body, "invalid_input")
    result = _api_write({**body, "trocken": True}, send)
    if result["ok"] is not True:
        return result
    return {
        "ok": True,
        "vorschau": f"Disziplin-App: {result.get('wirkung')}",
        "frage": "Eintragen?",
    }


def entry_data(
    aktion: str, wert: int = 0, text: str = "", mahlzeit: str = "", send: Send = http_post
) -> dict[str, Any]:
    body = _entry_body(aktion, wert, text, mahlzeit)
    return _fail(body, "invalid_input") if isinstance(body, str) else _api_write(body, send)


def _homework_id(hw_id: str) -> str | None:
    hw_id = hw_id.strip()
    return hw_id if re.fullmatch(r"[A-Za-z0-9_-]{1,64}", hw_id) else None


def _find_homework(value: str, fetch: Fetch) -> tuple[str, str] | dict[str, Any]:
    """(id, Name) zu einer id oder einem Titel; sonst eine Fehlermeldung. Ist die Liste nicht
    lesbar, zählt nur eine id."""
    wanted = value.strip()
    listed: object = today_data(fetch).get("hausaufgaben")
    if not wanted or not isinstance(listed, list):
        clean = _homework_id(wanted)
        if clean is None:
            return _fail("Welche Hausaufgabe? (id oder Titel)", "invalid_input")
        return clean, clean
    entries: list[tuple[str, str, str]] = []  # id, Titel, Fach
    for item in cast("list[object]", listed):
        if isinstance(item, dict):
            entry = cast("dict[str, Any]", item)
            inner: object = entry.get("v")
            fields = cast("dict[str, Any]", inner) if isinstance(inner, dict) else entry
            found = _homework_id(str(entry.get("id") or fields.get("id") or ""))
            if found is not None:
                title, subject = (str(fields.get(k) or "") for k in ("title", "subject"))
                entries.append((found, title, subject))
    text = wanted.casefold()
    hits = [e for e in entries if e[0] == wanted]
    hits = hits or [
        e
        for e in entries
        if text in (e[1].casefold(), f"{e[2]} {e[1]}".casefold(), f"{e[2]}: {e[1]}".casefold())
    ]
    if not hits and len(text) >= 3:
        hits = [e for e in entries if text in e[1].casefold()]
    if len(hits) == 1:
        return hits[0][0], ": ".join(x for x in (hits[0][2], hits[0][1]) if x) or hits[0][0]
    names = "; ".join(f"{e[2]}: {e[1]} (id {e[0]})" for e in (hits or entries)[:10])
    what = "Mehrere passen, welche" if hits else "Keine passende Hausaufgabe. Vorhanden"
    return _fail(f"{what}: {names or 'keine'}", "invalid_input")


def preview_homework_state_data(
    hw_id: str, aktion: str, fetch: Fetch = http_fetch
) -> dict[str, Any]:
    found = _find_homework(hw_id, fetch)
    if isinstance(found, dict):
        return found
    what = "als erledigt markieren" if aktion == "erledigt" else "löschen"
    return {
        "ok": True,
        "vorschau": f"Hausaufgabe {found[1]} in der Disziplin-App {what}",
        "frage": "Ausführen?",
    }


def homework_state_data(
    hw_id: str, aktion: str, send: Send = http_post, fetch: Fetch = http_fetch
) -> dict[str, Any]:
    if aktion not in ("erledigt", "loeschen"):
        return _fail("Unbekannte Aktion.", "invalid_input")
    found = _find_homework(hw_id, fetch)
    if isinstance(found, dict):
        return found
    return _write({"aktion": f"hausaufgabe_{aktion}", "id": found[0]}, send)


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


API_VIEWS = ("woche", "ziele", "klausuren", "training", "schlaf", "karten", "tagesbericht")


def view_data(bereich: str, fetch: Fetch = http_fetch) -> dict[str, Any]:
    """Ein Lesebereich der Edge Function `jarvis-api` (Vertrag v1, gleiches Geheimnis)."""
    bereich = bereich.strip().lower()
    if bereich not in API_VIEWS:
        return _fail(f"Unbekannter Bereich. Möglich: {', '.join(API_VIEWS)}.", "invalid_input")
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
        data: Any = json.loads(
            fetch(f"{url.replace('jarvis-heute', 'jarvis-api')}?aktion={bereich}", secret)
        )
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return _fail("Dafür gibt es noch keine Daten.", "not_available")
        reason = "forbidden" if exc.code in (401, 403) else "http_error"
        return _fail(f"Die Disziplin-App antwortet mit Status {exc.code}.", reason)
    except (OSError, ValueError):
        return _fail("Die Disziplin-App ist nicht erreichbar.", "unreachable")
    answer = cast("dict[str, Any]", data) if isinstance(data, dict) else {}
    values: object = answer.get("daten")
    if answer.get("ok") is not True or not isinstance(values, dict):
        return _fail("Unerwartete Antwort der Disziplin-App.", "bad_response")
    return {"ok": True, "quelle": "Disziplin-App (live)", "bereich": bereich, "daten": values}


@mcp.tool()
def disziplin_lesen(bereich: str) -> dict[str, Any]:
    """Liest aus Masters Disziplin-App einen Bereich: woche, ziele, klausuren, training, schlaf,
    karten oder tagesbericht. Für den heutigen Tag disziplin_heute. Nur lesend."""
    return view_data(bereich)


@mcp.tool()
def disziplin_heute() -> dict[str, Any]:
    """Liest aus Masters Disziplin-App: Tageslog von heute (erledigte Blöcke, Wasser, Lernzeit),
    Serie/Punkte und offene Hausaufgaben. Nur lesend."""
    return today_data()


@mcp.tool()
def preview_disziplin_hausaufgabe(
    fach: str, titel: str, faellig: str = "", minuten: int = 60
) -> dict[str, Any]:
    """Interne Vorschau für disziplin_hausaufgabe (schreibt nichts)."""
    return preview_homework_data(fach, titel, faellig, minuten)


@mcp.tool()
def disziplin_hausaufgabe(
    fach: str, titel: str, faellig: str = "", minuten: int = 60
) -> dict[str, Any]:
    """Legt in Masters Disziplin-App eine Hausaufgabe an. titel = was zu tun ist, wörtlich wie
    Master es nennt. fällig als JJJJ-MM-TT (optional),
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
    """Markiert in Masters Disziplin-App eine Hausaufgabe als erledigt. id = id oder Titel
    der Hausaufgabe (nicht erst nachfragen). Direkt aufrufen: die Rückfrage holt das System ein."""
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


@mcp.tool()
def preview_disziplin_eintragen(
    aktion: str, wert: int = 0, text: str = "", mahlzeit: str = ""
) -> dict[str, Any]:
    """Interne Vorschau für disziplin_eintragen (schreibt nichts)."""
    return preview_entry_data(aktion, wert, text, mahlzeit)


@mcp.tool()
def disziplin_eintragen(
    aktion: str, wert: int = 0, text: str = "", mahlzeit: str = ""
) -> dict[str, Any]:
    """Trägt in Masters Disziplin-App für heute ein. aktion: "schritte" (wert = Anzahl),
    "schlaf" (wert = Minuten Schlaf letzte Nacht), "abhaken" (text = Supplement oder Listenpunkt,
    "supplements" für alle), "essen" (mahlzeit = frueh, mittag, abend oder snack; text = was),
    "gewohnheit" (text = Name, wert = Minuten). Wasser und Hausaufgaben haben eigene Werkzeuge.
    Direkt aufrufen: die Rückfrage holt das System selbst ein."""
    return entry_data(aktion, wert, text, mahlzeit)


def main() -> None:
    mcp.run(transport="stdio")
