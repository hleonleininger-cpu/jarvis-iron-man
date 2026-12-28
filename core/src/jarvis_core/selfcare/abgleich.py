"""Abgleich zwischen Mac und PC nach dem Reisemodus (ADR-046 S6, ADR-058).

Die Speicher haben keine Änderungszeit und löschen hart. Statt ihr Schema zu ändern, merkt sich der
Mac nach jedem geprüften Abgleich je Eintrag die Nummern beider Rechner und Prüfsummen (nie
Inhalte). Nummern werden nie neu vergeben (AUTOINCREMENT). Daran ist erkennbar, was seither auf
welcher Seite neu, geändert oder gelöscht ist.

Es wird nur angefügt und geändert, nie gelöscht. Konflikte (auf beiden Seiten geändert, auf einer
gelöscht) bleiben auf beiden Seiten, wie sie sind, und werden bei jedem Lauf wieder genannt.
"""

import hashlib
import json
import os
import sqlite3
from collections.abc import Mapping
from contextlib import closing
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol, cast

from jarvis_core.selfcare import umzug, zusammen
from jarvis_core.selfcare.zusammen import ITEMS, MEMORIES, NOTES, Row, Table
from mcp_servers.memory.store import KINDS
from mcp_servers.projekte.store import IDEA, IDEA_STATUS, LEAD, LEAD_STATUS

# Aufgaben, Erinnerungen, Gedächtnis (ADR-046) und Projekte.
SYNCED = (NOTES, MEMORIES, ITEMS)
STATE_FILE = "abgleich-stand.json"
MAX_TEXT = 100_000
MAX_CHANGES = 5_000
MAX_MEMORY_TEXT = 1_000  # wie `remember` (memory-Server)
MAX_CENTS = 100_000_000  # wie der projekte-Server
_LOCAL_ONLY = ("embedding", "embed_model")  # rechnet jeder Rechner selbst
Entry = dict[str, Any]  # mac, pc: Nummern; anker_mac, anker_pc, stand: Prüfsummen
State = dict[str, list[Entry]]


class SyncError(Exception):
    """Abgleich nicht möglich (deutsche Meldung)."""


def _sent(table: Table) -> list[str]:
    return [c for c in table.columns if c not in _LOCAL_ONLY]


def _hash(values: tuple[Any, ...]) -> str:
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def _stand(table: Table, row: Row) -> str:
    return _hash(zusammen.content(table, row))


def _anchor(table: Table, row: Row) -> str:
    return _hash(zusammen.anchor(table, row))


def export(home: Path) -> dict[str, list[Row]]:
    """Alles, was abgeglichen wird, nur lesend."""
    return {
        table.key: [
            {"id": row["id"], **{c: row.get(c) for c in _sent(table)}}
            for row in zusammen.read_rows(home / table.db, table.name)
            if not table.skip(row)
        ]
        for table in SYNCED
    }


# ------------------------------------------------------------------------------- Vergleichen
@dataclass
class Plan:
    pc: dict[str, list[Any]] = field(default_factory=lambda: {"neu": [], "aendern": []})
    mac: dict[str, list[Any]] = field(default_factory=lambda: {"neu": [], "aendern": []})
    base: State = field(default_factory=lambda: {})  # geprüft gleich, dazu die offenen alten
    open_points: list[str] = field(default_factory=lambda: [])

    def count(self, changes: Mapping[str, list[Any]]) -> int:
        return len(changes["neu"]) + len(changes["aendern"])


def _entry(table: Table, mac: Row, pc: Row) -> Entry:
    return {
        "mac": mac["id"],
        "pc": pc["id"],
        "anker_mac": _anchor(table, mac),
        "anker_pc": _anchor(table, pc),
        "stand": _stand(table, mac),
    }


def _change(table: Table, source: Row, target: Row) -> dict[str, Any]:
    columns = [*table.compare, *(["updated"] if table is ITEMS else [])]
    return {
        "table": table.key,
        "id": target["id"],
        "erwartet": _stand(table, target),
        "werte": {c: source.get(c) for c in columns},
    }


def _take(rows: dict[int, Row], table: Table, number: int, anchor: str) -> Row | None:
    row = rows.get(number)
    if row is None or _anchor(table, row) != anchor:
        return None  # weg, oder unter der Nummer steht etwas anderes (Datei neu angelegt)
    return rows.pop(number)


def _relink(rows: dict[int, Row], table: Table, anchor: str) -> Row | None:
    """Denselben Eintrag unter neuer Nummer finden (vergessen und neu gesagt)."""
    number = next((n for n, row in rows.items() if _anchor(table, row) == anchor), None)
    return rows.pop(number) if number is not None else None


def _plan_table(
    table: Table, known: list[Entry], mac: list[Row], pc: list[Row], plan: Plan
) -> None:
    here = {row["id"]: row for row in mac}
    there = {row["id"]: row for row in pc}
    base = plan.base.setdefault(table.key, [])
    found: list[tuple[Entry, Row | None, Row | None]] = []
    for e in known:  # erst alle unter ihrer Nummer nehmen, dann erst verschobene suchen
        mine = _take(here, table, e["mac"], e["anker_mac"])
        found.append((e, mine, _take(there, table, e["pc"], e["anker_pc"])))
    for entry, mine, theirs in found:
        mine = mine or _relink(here, table, entry["anker_mac"])
        theirs = theirs or _relink(there, table, entry["anker_pc"])
        if mine is None and theirs is None:
            continue  # auf beiden gelöscht: erledigt
        if mine is None or theirs is None:
            row, gone, kept = (mine, "PC", "Mac") if theirs is None else (theirs, "Mac", "PC")
            assert row is not None
            after = "noch vorhanden" if _stand(table, row) == entry["stand"] else "geändert"
            plan.open_points.append(
                f"{table.key}: Nr. {row['id']} am {gone} gelöscht, am {kept} {after}"
            )
            base.append(entry)
            continue
        a, b = _stand(table, mine), _stand(table, theirs)
        if a == b:
            base.append(_entry(table, mine, theirs))
            continue
        if a == entry["stand"]:
            plan.mac["aendern"].append(_change(table, theirs, mine))
        elif b == entry["stand"]:
            plan.pc["aendern"].append(_change(table, mine, theirs))
        else:
            plan.open_points.append(_both_changed(table, mine, theirs))
        base.append(entry)
    # Ohne gemerkten Stand (erster Abgleich, neue Einträge): erkennen, was schon beide haben.
    pairs = zusammen.pair(table, list(here.values()), list(there.values()))
    base.extend(_entry(table, mine, theirs) for mine, theirs in pairs.same)
    plan.open_points.extend(_both_changed(table, m, t) for m, t in pairs.differ)
    for rows, target in ((pairs.new, plan.pc), (pairs.only_target, plan.mac)):
        target["neu"].extend(
            {"table": table.key, "werte": {c: row.get(c) for c in _sent(table)}} for row in rows
        )


def _both_changed(table: Table, mac: Row, pc: Row) -> str:
    fields = ", ".join(zusammen.differing(table, mac, pc))
    return (
        f"{table.key}: Nr. {mac['id']} (Mac) und Nr. {pc['id']} (PC) auf beiden Seiten "
        f"verschieden in {fields}"
    )


def make_plan(known: State, mac: dict[str, list[Row]], pc: dict[str, list[Row]]) -> Plan:
    plan = Plan()
    for table in SYNCED:
        _plan_table(table, known.get(table.key, []), mac[table.key], pc.get(table.key, []), plan)
    return plan


# ------------------------------------------------------------------------------- Schreiben
def _check(table: Table, values: dict[str, Any], new: bool) -> None:
    """Nur, was die Ablagen lesen können: ein kaputter Wert legte dort die Anzeige lahm."""
    allowed = set(_sent(table)) if new else {*table.compare, "updated"} & set(table.columns)
    required = {
        "notizen.notes": ("text", "created"),
        "gedaechtnis.memories": ("text", "kind", "created"),
        "projekte.items": ("kind", "title", "status", "created", "updated"),
    }[table.key]
    ok = set(values) <= allowed and (not new or all(values.get(c) for c in required))
    for column, value in values.items():
        if value is None:
            ok = ok and column not in required
        elif column in ("priority", "amount_cents"):
            low, high = (1, 3) if column == "priority" else (0, MAX_CENTS)
            ok = ok and type(value) is int and low <= value <= high
        elif not isinstance(value, str) or len(value) > MAX_TEXT or not _storable(value):
            ok = False
        elif column in ("created", "updated", "done_at", "remind_at", "reminded_at"):
            ok = ok and _parses(datetime.fromisoformat, value)
        elif column == "due":
            ok = ok and _parses(date.fromisoformat, value)
        elif column == "repeat":
            ok = ok and value in ("daily", "weekly")
    if table is NOTES:
        ok = ok and values.get("kind") is None  # keine Timer
    if table is MEMORIES and "kind" in values:
        ok = ok and values["kind"] in KINDS
    if table is MEMORIES and isinstance(text := values.get("text"), str):
        # Gemerkte Regeln stehen in der Systemanweisung: nur die Form, die `remember` erzeugt.
        ok = ok and len(text) <= MAX_MEMORY_TEXT and text == " ".join(text.split())
    if table is ITEMS:
        ok = ok and values.get("kind", IDEA) in (IDEA, LEAD)
        ok = ok and values.get("status", IDEA_STATUS[0]) in (*IDEA_STATUS, *LEAD_STATUS)
    if not ok:
        raise SyncError(f"Unzulässige Werte für {table.key}; nichts geschrieben.")


def _storable(value: str) -> bool:
    """Ein einzelnes Surrogat ist gültiges JSON, aber nicht speicherbar."""
    try:
        value.encode()
    except UnicodeEncodeError:
        return False
    return True


def _parses(parse: Any, value: str) -> bool:
    try:
        parse(value)
    except ValueError:
        return False
    return True


def _checked(changes: Mapping[str, Any]) -> dict[str, list[tuple[Table, dict[str, Any]]]]:
    tables = {table.key: table for table in SYNCED}
    result: dict[str, list[tuple[Table, dict[str, Any]]]] = {"neu": [], "aendern": []}
    for kind, found in result.items():
        items = changes.get(kind, [])
        if not isinstance(items, list) or len(cast("list[Any]", items)) > MAX_CHANGES:
            raise SyncError("Unzulässige Anfrage.")
        for item in cast("list[Any]", items):
            try:
                table, values = tables[item["table"]], dict(item["werte"])
                if kind == "aendern" and not (
                    type(item["id"]) is int and isinstance(item["erwartet"], str)
                ):
                    raise SyncError("Unzulässige Anfrage.")
            except (KeyError, TypeError, ValueError):
                raise SyncError("Unzulässige Anfrage.") from None
            _check(table, values, new=kind == "neu")
            found.append((table, item))
    return result


def apply(home: Path, changes: Mapping[str, Any]) -> None:
    """Fügt an und ändert, je Datenbank in einer Transaktion. Erst wird alles geprüft. Geändert
    wird nur, was noch so ist wie beim Vergleich; sonst bleibt es für den nächsten Lauf."""
    wanted = _checked(changes)
    home.mkdir(parents=True, exist_ok=True)
    for db in dict.fromkeys(table.db for table, _ in (*wanted["neu"], *wanted["aendern"])):
        path = home / db
        zusammen.STORES[db](path)  # legt an oder ergänzt Spalten, wie beim Start des Servers
        with closing(sqlite3.connect(path, timeout=10.0)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            for table, item in wanted["aendern"]:
                if table.db == db:
                    _update(conn, table, item)
            for table, item in wanted["neu"]:
                if table.db == db:
                    zusammen.insert(conn, table, item["werte"])


def _update(conn: sqlite3.Connection, table: Table, item: dict[str, Any]) -> None:
    current = next((r for r in zusammen.rows_of(conn, table) if r["id"] == item["id"]), None)
    values = item["werte"]
    if current is None or _stand(table, current) != item["erwartet"] or not values:
        return
    sets = ", ".join(f"{column} = ?" for column in values)  # Spalten sind oben geprüft
    conn.execute(f"UPDATE {table.name} SET {sets} WHERE id = ?", (*values.values(), item["id"]))


# ------------------------------------------------------------------------------- Ablauf
class Peer(Protocol):
    def fetch(self) -> dict[str, list[Row]]: ...
    def send(self, changes: dict[str, Any]) -> None: ...


class HttpPc:
    """Der PC über `/v1/abgleich`; `client` trägt Adresse und Geräte-Token."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def _answer(self, method: str, **kwargs: Any) -> Any:
        try:
            response = self._client.request(method, "/v1/abgleich", **kwargs)
        except Exception as exc:
            raise SyncError(f"Der PC ist nicht erreichbar ({type(exc).__name__}).") from None
        if response.status_code != 200:
            raise SyncError(f"Der PC lehnt den Abgleich ab (HTTP {response.status_code}).")
        return response.json()

    def fetch(self) -> dict[str, list[Row]]:
        return self._answer("GET")

    def send(self, changes: dict[str, Any]) -> None:
        self._answer("POST", json=changes)


@dataclass(frozen=True)
class Outcome:
    executed: bool
    to_pc: int
    to_mac: int
    open_points: list[str]
    verified: bool = False  # gegengeprüft: auf beiden Seiten gleich, nichts offen
    way_back: Path | None = None  # Sicherung des Mac vor dem Schreiben


def load_state(data_dir: Path) -> State:
    path = data_dir / STATE_FILE
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return {str(k): [dict(e) for e in v] for k, v in raw.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        # Nie stillschweigend ohne Stand weitermachen: Gelöschtes käme sonst wieder.
        raise SyncError(f"{STATE_FILE} ist unlesbar (--neu-beginnen beginnt von vorn).") from None


def _save_state(data_dir: Path, state: State) -> None:
    data_dir.mkdir(parents=True, exist_ok=True)
    temp = data_dir / (STATE_FILE + ".neu")
    temp.write_text(json.dumps(state), encoding="utf-8")
    os.replace(temp, data_dir / STATE_FILE)


def run(
    home: Path,
    data_dir: Path,
    pc: Peer,
    *,
    execute: bool,
    now: datetime,
    restart: bool = False,
) -> Outcome:
    """Ein Lauf vom Mac aus. Ohne `execute` wird nur verglichen."""
    known = {} if restart else load_state(data_dir)
    plan = make_plan(known, export(home), pc.fetch())
    to_pc, to_mac = plan.count(plan.pc), plan.count(plan.mac)
    if not execute:
        return Outcome(False, to_pc, to_mac, plan.open_points)
    way_back = None
    if to_mac:
        try:
            way_back = umzug.secure_home(home, data_dir, now)
        except umzug.MigrationError as exc:
            raise SyncError(str(exc)) from None
    if to_pc:
        pc.send(plan.pc)
    if to_mac:
        apply(home, plan.mac)
    # Gegenprobe mit frisch gelesenen Ständen: erst was hier gleich ist, gilt als abgeglichen.
    after = make_plan(plan.base, export(home), pc.fetch())
    _save_state(data_dir, after.base)
    pending = after.count(after.pc) + after.count(after.mac)
    points = list(after.open_points)
    if pending:
        points.append("Es hat sich währenddessen etwas geändert: bitte noch einmal abgleichen.")
    return Outcome(True, to_pc, to_mac, points, not points, way_back)
