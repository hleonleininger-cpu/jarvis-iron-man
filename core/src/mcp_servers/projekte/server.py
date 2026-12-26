"""MCP-Server `projekte`: Ideen und Aufträge für Nebeneinkünfte (ADR-016) und Arbeitsaufgaben
(ADR-042), lokal.

Hält fest, was der Nutzer vorhat (Produkt-, App- und Auftragsideen) und welche Aufträge laufen
(Kunde, Frist, Stand, Betrag), und legt Entwürfe als Textdateien ab. Es wird nichts veröffentlicht,
gesendet oder bezahlt: JARVIS bereitet vor, der Nutzer macht den Rest.

Läuft als eigener Prozess (stdio) und importiert nichts aus jarvis_core. Kein Netz. Inhalte
bleiben in der Datei; ins Audit-Log kommt wie immer nur der Werkzeugname.
"""

import argparse
import re
import unicodedata
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from mcp.server.mcpserver import MCPServer

from mcp_servers.projekte.store import (
    IDEA,
    IDEA_STATUS,
    LEAD,
    LEAD_STATUS,
    NORMAL_PRIORITY,
    TASK,
    TASK_STATUS,
    Item,
    ProjectStore,
    waiting_for,
)

TZ = ZoneInfo("Europe/Berlin")
DEFAULT_FILE = Path.home() / ".jarvis" / "projekte.sqlite3"
DEFAULT_DRAFTS = Path.home() / ".jarvis" / "entwuerfe"
CATEGORIES = ("produkt", "app", "auftrag")
MAX_TITLE_LENGTH = 200
MAX_DETAIL_LENGTH = 2000
MAX_DRAFT_LENGTH = 50_000
MAX_LISTED = 50
MAX_AMOUNT_EUR = Decimal("1000000")
FIRST_YEAR, LAST_YEAR = 1970, 2200

mcp = MCPServer("projekte", log_level="WARNING")
_store: ProjectStore | None = None
_drafts_dir: Path = DEFAULT_DRAFTS


def store() -> ProjectStore:
    """Wird in Tests ersetzt; im Betrieb von main() gesetzt."""
    global _store
    if _store is None:
        _store = ProjectStore(DEFAULT_FILE)
    return _store


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _text(value: str | None, what: str, limit: int, required: bool = False) -> str | None:
    cleaned = (value or "").strip()
    if not cleaned:
        if required:
            raise ValueError(f"{what} fehlt.")
        return None
    if len(cleaned) > limit:
        raise ValueError(f"{what} darf höchstens {limit} Zeichen lang sein.")
    return cleaned


def _due(frist: str | None) -> date | None:
    if frist is None or not frist.strip():
        return None
    try:
        due = date.fromisoformat(frist.strip()[:10])
    except ValueError:
        raise ValueError(f"Ungültiges Datum '{frist}'. Erwartet JJJJ-MM-TT.") from None
    if not FIRST_YEAR <= due.year <= LAST_YEAR:
        raise ValueError(f"Das Datum {due:%Y-%m-%d} ist nicht plausibel.")
    return due


def _decimal_text(text: str) -> str:
    """Deutsche Schreibweise lesen: '1.234,56' und '1,5' ebenso wie '1234.56'. Ein Punkt mit genau
    drei Ziffern dahinter ('1.500') gilt als Tausendertrenner, nicht als Komma."""
    text = text.strip().replace(" ", "")
    if "," in text:
        return text.replace(".", "").replace(",", ".")
    if re.fullmatch(r"[1-9]\d{0,2}(\.\d{3})+", text):
        return text.replace(".", "")
    return text


def to_cents(betrag_eur: str | float | None) -> int | None:
    """Betrag in Euro (z. B. 250 oder '249,90') -> Cent. Negativ, unlesbar oder riesig: Fehler."""
    if betrag_eur is None or str(betrag_eur).strip() == "":
        return None
    try:
        amount = Decimal(_decimal_text(str(betrag_eur)))
    except InvalidOperation:
        raise ValueError(f"Ungültiger Betrag '{betrag_eur}'. Erwartet eine Zahl in Euro.") from None
    if not amount.is_finite() or amount < 0 or amount > MAX_AMOUNT_EUR:
        raise ValueError("Der Betrag muss zwischen 0 und 1.000.000 Euro liegen.")
    return int((amount * 100).to_integral_value(rounding=ROUND_HALF_UP))


def _euro(cents: int) -> str:
    return f"{cents / 100:.2f}".replace(".", ",") + " €"


def _item_dict(item: Item, today: date) -> dict[str, Any]:
    entry: dict[str, Any] = {"id": item.id, "titel": item.title, "status": item.status}
    if item.category:
        entry["kategorie"] = item.category
    if item.detail:
        entry["notiz"] = item.detail
    if item.due:
        entry["frist"] = item.due.isoformat()
        if item.status in ("offen", "angebot") and item.due < today:
            entry["ueberfaellig"] = True
    if item.amount_cents is not None:
        entry["betrag"] = _euro(item.amount_cents)
    return entry


def add_idea_data(
    titel: str, kategorie: str | None = None, notiz: str | None = None
) -> dict[str, Any]:
    try:
        title = _text(titel, "Der Titel", MAX_TITLE_LENGTH, required=True)
        detail = _text(notiz, "Die Notiz", MAX_DETAIL_LENGTH)
        category = (kategorie or "").strip().lower() or None
        if category is not None and category not in CATEGORIES:
            raise ValueError(
                f"Unbekannte Kategorie '{kategorie}'. Erlaubt: {', '.join(CATEGORIES)}."
            )
    except ValueError as exc:
        return _fail(str(exc))
    assert title is not None
    item = store().add(IDEA, title, detail, category, None, None)
    return {"ok": True, "gespeichert": f"Idee: {item.title}", "id": item.id}


def add_lead_data(
    kunde: str,
    beschreibung: str | None = None,
    frist: str | None = None,
    betrag_eur: str | float | None = None,
) -> dict[str, Any]:
    try:
        title = _text(kunde, "Der Kunde", MAX_TITLE_LENGTH, required=True)
        detail = _text(beschreibung, "Die Beschreibung", MAX_DETAIL_LENGTH)
        due, cents = _due(frist), to_cents(betrag_eur)
    except ValueError as exc:
        return _fail(str(exc))
    assert title is not None
    item = store().add(LEAD, title, detail, None, due, cents)
    return {"ok": True, "gespeichert": f"Auftrag: {item.title}", "id": item.id}


def list_ideas_data(status: str | None = None, now: datetime | None = None) -> dict[str, Any]:
    return _list(IDEA, status, IDEA_STATUS, now)


def list_leads_data(status: str | None = None, now: datetime | None = None) -> dict[str, Any]:
    result = _list(LEAD, status, LEAD_STATUS, now)
    if result["ok"]:
        leads = store().entries(LEAD)
        paid = sum(i.amount_cents or 0 for i in leads if i.status == "bezahlt")
        to_collect = sum(i.amount_cents or 0 for i in leads if i.status == "gewonnen")
        result["summe_bezahlt"] = _euro(paid)
        result["summe_gewonnen_unbezahlt"] = _euro(to_collect)
    return result


def _list(
    kind: str, status: str | None, allowed: tuple[str, ...], now: datetime | None
) -> dict[str, Any]:
    wanted = (status or "").strip().lower()
    if wanted and wanted not in allowed:
        return _fail(f"Unbekannter Status '{status}'. Erlaubt: {', '.join(allowed)}.")
    today = (now or datetime.now(TZ)).astimezone(TZ).date()
    items = [i for i in store().entries(kind) if not wanted or i.status == wanted]
    result: dict[str, Any] = {
        "ok": True,
        "anzahl": len(items),
        "eintraege": [_item_dict(i, today) for i in items[:MAX_LISTED]],
    }
    if len(items) > MAX_LISTED:
        result["hinweis"] = f"Nur die ersten {MAX_LISTED} von {len(items)} Einträgen gezeigt."
    return result


def set_status_data(id: int, status: str, now: datetime | None = None) -> dict[str, Any]:
    item = store().get(id)
    if item is None:
        return _fail(f"Es gibt keinen Eintrag mit der Nummer {id}.", "not_found")
    allowed = {IDEA: IDEA_STATUS, LEAD: LEAD_STATUS, TASK: TASK_STATUS}[item.kind]
    wanted = status.strip().lower()
    if wanted not in allowed:
        return _fail(f"Unbekannter Status '{status}'. Erlaubt: {', '.join(allowed)}.")
    if item.kind == TASK:
        updated = store().set_task_status(id, wanted, now or datetime.now(TZ))
        if updated is None:
            return _fail(f"Aufgabe {id} wird gerade bearbeitet ({item.worker}).", "busy")
    else:
        updated = store().set_status(id, wanted)
    assert updated is not None
    return {"ok": True, "id": id, "titel": updated.title, "status": updated.status}


# ---------------------------------------------------------------------- Aufgaben (ADR-042)
PRIORITIES = {"niedrig": 1, "normal": NORMAL_PRIORITY, "hoch": 3}
BOARD = {
    "geplant": "PLANNED",
    "nicht_begonnen": "NOT STARTED",
    "teilweise": "PARTIAL",
    "blockiert": "BLOCKED",
    "fertig": "COMPLETE",
}
REPORT_STATUS = ("teilweise", "blockiert", "fertig")
MAX_WORKER_LENGTH = 40
DEFAULT_MINUTES, MAX_MINUTES = 60, 24 * 60
MAX_LOG_SHOWN = 20
_REFUSED = {
    "nothing_to_do": "Es gibt gerade keine freie Aufgabe.",
    "not_found": "Diese Aufgabe gibt es nicht.",
    "not_claimable": "Die Aufgabe ist geplant, blockiert oder fertig.",
    "waiting": "Die Aufgabe wartet noch auf eine andere.",
    "busy": "Ein anderer Worker bearbeitet die Aufgabe.",
}


def _minutes(minuten: int) -> timedelta:
    if not 1 <= minuten <= MAX_MINUTES:
        raise ValueError(f"minuten muss zwischen 1 und {MAX_MINUTES} liegen.")
    return timedelta(minutes=minuten)


def _worker(name: str) -> str:
    worker = _text(name, "Der Worker", MAX_WORKER_LENGTH, required=True)
    assert worker is not None
    return worker.lower()


def _task_dict(task: Item, tasks: list[Item], now: datetime) -> dict[str, Any]:
    waiting = waiting_for(task, tasks)
    status = "blockiert" if waiting and task.status != "fertig" else task.status
    entry: dict[str, Any] = {
        "id": task.id,
        "titel": task.title,
        "status": task.status,
        "stand": BOARD[status],
        "prioritaet": next(k for k, v in PRIORITIES.items() if v == task.priority),
    }
    if task.detail:
        entry["notiz"] = task.detail
    if waiting:
        entry["wartet_auf"] = waiting
    if task.held(now):
        assert task.claim_until is not None
        entry["worker"] = task.worker
        entry["belegt_bis"] = task.claim_until.astimezone(TZ).isoformat(timespec="minutes")
    return entry


def _task_detail(task_id: int, now: datetime) -> dict[str, Any]:
    """Eine Aufgabe mit letztem Checkpoint und den jüngsten Protokolleinträgen."""
    tasks = store().tasks()
    task = next(t for t in tasks if t.id == task_id)
    entry = _task_dict(task, tasks, now)
    log = store().log(task_id)
    checkpoint = next((e.text for e in reversed(log) if e.art == "checkpoint"), None)
    if checkpoint:
        entry["checkpoint"] = checkpoint
    entry["protokoll"] = [
        {
            "zeit": e.time.astimezone(TZ).isoformat(timespec="minutes"),
            "worker": e.worker,
            "art": e.art,
            "text": e.text,
            **({} if e.passed is None else {"bestanden": e.passed}),
        }
        for e in log[-MAX_LOG_SHOWN:]
    ]
    return entry


def add_task_data(
    titel: str,
    notiz: str | None = None,
    prioritaet: str | None = None,
    haengt_ab: list[int] | None = None,
    geplant: bool = False,
) -> dict[str, Any]:
    try:
        title = _text(titel, "Der Titel", MAX_TITLE_LENGTH, required=True)
        detail = _text(notiz, "Die Notiz", MAX_DETAIL_LENGTH)
        wanted = (prioritaet or "").strip().lower() or "normal"
        if wanted not in PRIORITIES:
            raise ValueError(f"Unbekannte Priorität. Erlaubt: {', '.join(PRIORITIES)}.")
    except ValueError as exc:
        return _fail(str(exc))
    assert title is not None
    depends = tuple(sorted(set(haengt_ab or ())))
    status = "geplant" if geplant else "nicht_begonnen"
    task = store().add_task(title, detail, PRIORITIES[wanted], depends, status)
    if task is None:
        return _fail("haengt_ab nennt eine Nummer, die keine Aufgabe ist.", "not_found")
    return {"ok": True, "gespeichert": f"Aufgabe: {task.title}", "id": task.id}


def list_tasks_data(
    status: str | None = None,
    worker: str | None = None,
    id: int | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(TZ)
    wanted = (status or "").strip().lower()
    if wanted and wanted not in TASK_STATUS:
        return _fail(f"Unbekannter Status '{status}'. Erlaubt: {', '.join(TASK_STATUS)}.")
    tasks = store().tasks()
    if id is not None:
        if all(t.id != id for t in tasks):
            return _fail(_REFUSED["not_found"], "not_found")
        return {"ok": True, "anzahl": 1, "eintraege": [_task_detail(id, now)]}
    who = (worker or "").strip().lower()
    found = [
        t
        for t in tasks
        if (t.status == wanted if wanted else t.status != "fertig")
        and (not who or (t.held(now) and t.worker == who))
    ]
    result: dict[str, Any] = {
        "ok": True,
        "anzahl": len(found),
        "eintraege": [_task_dict(t, tasks, now) for t in found[:MAX_LISTED]],
    }
    if len(found) > MAX_LISTED:
        result["hinweis"] = f"Nur die ersten {MAX_LISTED} von {len(found)} Einträgen gezeigt."
    return result


def claim_task_data(
    worker: str,
    id: int | None = None,
    minuten: int = DEFAULT_MINUTES,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(TZ)
    try:
        name, lease = _worker(worker), _minutes(minuten)
    except ValueError as exc:
        return _fail(str(exc))
    task, reason = store().claim(name, id, now, now + lease)
    if task is None:
        return _fail(_REFUSED[reason], reason)
    return {"ok": True, "aufgabe": _task_detail(task.id, now)}


def report_task_data(
    id: int,
    worker: str,
    checkpoint: str | None = None,
    fehler: str | None = None,
    test: str | None = None,
    bestanden: bool | None = None,
    status: str | None = None,
    abgeben: bool = False,
    minuten: int = DEFAULT_MINUTES,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(TZ)
    try:
        name, lease = _worker(worker), _minutes(minuten)
        texts = [
            (art, _text(value, what, MAX_DETAIL_LENGTH))
            for art, value, what in (
                ("checkpoint", checkpoint, "Der Checkpoint"),
                ("fehler", fehler, "Der Fehler"),
                ("test", test, "Das Testergebnis"),
            )
        ]
        wanted = (status or "").strip().lower() or None
        if wanted and wanted not in REPORT_STATUS:
            raise ValueError(f"Unbekannter Status. Erlaubt: {', '.join(REPORT_STATUS)}.")
        if any(art == "test" and text for art, text in texts) and bestanden is None:
            raise ValueError("Zu einem Testergebnis gehört bestanden (true oder false).")
    except ValueError as exc:
        return _fail(str(exc))
    entries = [(art, text, bestanden if art == "test" else None) for art, text in texts if text]
    release = abgeben or wanted in ("blockiert", "fertig")
    task = store().report(id, name, entries, wanted, release, now, now + lease)
    if task is None:
        return _fail(f"{name} hält Aufgabe {id} nicht. Erst claim_task.", "not_claimed")
    return {"ok": True, "aufgabe": _task_detail(task.id, now)}


# Unter Windows sind diese Namen (auch mit Endung) Geräte, keine Dateien.
_RESERVED = {
    "con",
    "prn",
    "aux",
    "nul",
    *(f"com{n}" for n in range(10)),
    *(f"lpt{n}" for n in range(10)),
}


def _slug(title: str) -> str:
    ascii_title = (
        unicodedata.normalize("NFKD", title.replace("ß", "ss")).encode("ascii", "ignore").decode()
    )
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_title.lower()).strip("-")[:60] or "entwurf"
    return f"entwurf-{slug}" if slug in _RESERVED else slug


def save_draft_data(titel: str, text: str) -> dict[str, Any]:
    """Legt einen Entwurf als Markdown-Datei im Entwurfsordner ab. Überschreibt nie etwas."""
    try:
        title = _text(titel, "Der Titel", MAX_TITLE_LENGTH, required=True)
        body = _text(text, "Der Text", MAX_DRAFT_LENGTH, required=True)
    except ValueError as exc:
        return _fail(str(exc))
    assert title is not None and body is not None
    _drafts_dir.mkdir(parents=True, exist_ok=True)
    base = _slug(title)
    for number in range(1, 1000):
        name = f"{base}.md" if number == 1 else f"{base}-{number}.md"
        path = _drafts_dir / name
        try:
            with path.open("x", encoding="utf-8") as fh:  # "x": nie eine vorhandene Datei
                fh.write(f"# {title}\n\n{body}\n")
        except FileExistsError:
            continue
        return {"ok": True, "gespeichert": f"Entwurf: {title}", "datei": str(path)}
    return _fail("Es gibt schon zu viele Entwürfe mit diesem Titel.", "too_many")


MESSAGE_CHANNELS = ("whatsapp", "mail", "sms", "chat", "sonstiges")
MAX_RECIPIENT_LENGTH = 100


def save_message_draft_data(an: str, text: str, kanal: str | None = None) -> dict[str, Any]:
    """Legt eine diktierte Nachricht als Entwurf ab (M6.10). Es wird nie etwas gesendet; Master
    kopiert den Text selbst in den Kanal."""
    try:
        recipient = _text(an, "Der Empfänger", MAX_RECIPIENT_LENGTH, required=True)
        body = _text(text, "Der Text", MAX_DRAFT_LENGTH, required=True)
    except ValueError as exc:
        return _fail(str(exc))
    assert recipient is not None and body is not None
    channel = (kanal or "").strip().lower() or "sonstiges"
    if channel not in MESSAGE_CHANNELS:
        return _fail(f"Unbekannter Kanal '{channel}'. Erlaubt: {', '.join(MESSAGE_CHANNELS)}.")
    header = f"Kanal: {channel}. Entwurf, nicht gesendet.\n\n"
    result = save_draft_data(f"Nachricht an {recipient}", header + body)
    if result["ok"]:
        result["hinweis"] = "Gesendet wurde nichts. Der Entwurf liegt nur lokal."
    return result


@mcp.tool()
def add_idea(titel: str, kategorie: str | None = None, notiz: str | None = None) -> dict[str, Any]:
    """Merkt eine Idee für Nebeneinkünfte. kategorie: produkt, app oder auftrag."""
    return add_idea_data(titel, kategorie, notiz)


@mcp.tool()
def list_ideas(status: str | None = None) -> dict[str, Any]:
    """Liest die Ideen. status optional: neu, in_arbeit, veroeffentlicht, verworfen."""
    return list_ideas_data(status)


@mcp.tool()
def add_lead(
    kunde: str,
    beschreibung: str | None = None,
    frist: str | None = None,
    betrag_eur: str | float | None = None,
) -> dict[str, Any]:
    """Merkt einen Auftrag. frist 'JJJJ-MM-TT', betrag_eur in Euro. Für eine Meldung zur Frist
    zusätzlich add_note mit erinnern_um nutzen."""
    return add_lead_data(kunde, beschreibung, frist, betrag_eur)


@mcp.tool()
def list_leads(status: str | None = None) -> dict[str, Any]:
    """Liest die Aufträge samt Summen. status optional: offen, angebot, gewonnen, bezahlt,
    abgelehnt."""
    return list_leads_data(status)


@mcp.tool()
def set_project_status(id: int, status: str) -> dict[str, Any]:
    """Setzt den Stand einer Idee, eines Auftrags oder einer Aufgabe (Werte wie bei
    list_ideas, list_leads, list_tasks); id aus der jeweiligen Liste."""
    return set_status_data(id, status)


@mcp.tool()
def add_task(
    titel: str,
    notiz: str | None = None,
    prioritaet: str | None = None,
    haengt_ab: list[int] | None = None,
    geplant: bool = False,
) -> dict[str, Any]:
    """Legt eine Arbeitsaufgabe für Agenten an (keine To-do des Nutzers, dafür add_note).
    prioritaet: niedrig, normal, hoch. haengt_ab: Nummern, die vorher fertig sein müssen.
    geplant: noch nicht zur Bearbeitung freigegeben."""
    return add_task_data(titel, notiz, prioritaet, haengt_ab, geplant)


@mcp.tool()
def list_tasks(
    status: str | None = None, worker: str | None = None, id: int | None = None
) -> dict[str, Any]:
    """Liest die Arbeitsaufgaben (ohne fertige). status: geplant, nicht_begonnen, teilweise,
    blockiert, fertig. Mit id eine Aufgabe samt Checkpoint, Fehlern und Testergebnissen."""
    return list_tasks_data(status, worker, id)


@mcp.tool()
def claim_task(worker: str, id: int | None = None, minuten: int = 60) -> dict[str, Any]:
    """Übernimmt eine Arbeitsaufgabe für minuten, damit niemand sonst daran arbeitet. Ohne id:
    zuerst die eigene offene (weitermachen beim Checkpoint), sonst die wichtigste freie."""
    return claim_task_data(worker, id, minuten)


@mcp.tool()
def report_task(
    id: int,
    worker: str,
    checkpoint: str | None = None,
    fehler: str | None = None,
    test: str | None = None,
    bestanden: bool | None = None,
    status: str | None = None,
    abgeben: bool = False,
    minuten: int = 60,
) -> dict[str, Any]:
    """Meldet zur übernommenen Aufgabe Zwischenstand, Fehler oder Testergebnis (mit bestanden)
    und verlängert die Übernahme. status: teilweise, blockiert, fertig. abgeben: für andere
    freigeben."""
    return report_task_data(
        id, worker, checkpoint, fehler, test, bestanden, status, abgeben, minuten
    )


@mcp.tool()
def save_draft(titel: str, text: str) -> dict[str, Any]:
    """Legt einen Entwurf (Gliederung, Text, Angebot) als Datei ab. Überschreibt nie etwas."""
    return save_draft_data(titel, text)


@mcp.tool()
def save_message_draft(an: str, text: str, kanal: str | None = None) -> dict[str, Any]:
    """Legt eine diktierte Nachricht (Text bereits in Form gebracht) als lokalen Entwurf ab.
    kanal: whatsapp, mail, sms, chat oder sonstiges. Sendet nie etwas."""
    return save_message_draft_data(an, text, kanal)


def main() -> None:
    global _store, _drafts_dir
    parser = argparse.ArgumentParser(prog="mcp_servers.projekte")
    parser.add_argument("--datei", type=Path, default=DEFAULT_FILE, help="SQLite-Datei")
    parser.add_argument("--entwuerfe", type=Path, default=DEFAULT_DRAFTS, help="Entwurfsordner")
    args = parser.parse_args()
    _store = ProjectStore(args.datei.expanduser())
    _drafts_dir = args.entwuerfe.expanduser()
    mcp.run(transport="stdio")
