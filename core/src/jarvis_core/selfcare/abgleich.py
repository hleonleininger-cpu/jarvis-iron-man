"""Abgleich zwischen Mac und PC nach dem Reisemodus (ADR-046 S6, ADR-058).

Die Speicher haben keine Änderungszeit und löschen hart. Statt ihr Schema zu ändern, merkt sich der
Mac nach jedem geprüften Abgleich je Eintrag die Nummern beider Rechner und Prüfsummen (nie
Inhalte). Nummern werden nie neu vergeben (AUTOINCREMENT). Daran ist erkennbar, was seither auf
welcher Seite neu, geändert oder gelöscht ist.

Es wird nur angefügt und geändert, nie gelöscht. Maßgeblich ist der PC (ADR-061): Bei einem
Konflikt bleiben beide Seiten, wie sie sind, die Mac-Fassung wird am PC aufbewahrt und dort
entschieden (`fassungen`). Regeln des Gedächtnisses setzt der Abgleich am PC nie selbst in Kraft.
Jeder überschriebene Stand bleibt als Fassung erhalten.
"""

import json
import os
import sqlite3
from collections import Counter
from collections.abc import Generator, Mapping
from contextlib import closing, contextmanager
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any, Protocol, cast

from jarvis_core.selfcare import fassungen, umzug, zusammen
from jarvis_core.selfcare.zusammen import ITEMS, MEMORIES, NOTES, Row, Table
from mcp_servers.memory.store import KINDS
from mcp_servers.projekte.store import IDEA, IDEA_STATUS, LEAD, LEAD_STATUS

# Aufgaben, Erinnerungen, Gedächtnis (ADR-046) und Projekte.
SYNCED = (NOTES, MEMORIES, ITEMS)
STATE_FILE = "abgleich-stand.json"
LOCK_FILE = "abgleich.sperre"
RULE = "regel"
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


_stand = zusammen.content_hash
_anchor = zusammen.anchor_hash


def export(home: Path) -> dict[str, list[Row]]:
    """Alles, was abgeglichen wird, nur lesend. `fassungen` nennt nur Prüfsummen und
    Entscheidungen, keine Inhalte."""
    result = {
        table.key: [
            {"id": row["id"], **{c: row.get(c) for c in _sent(table)}}
            for row in zusammen.read_rows(home / table.db, table.name)
            if not table.skip(row)
        ]
        for table in SYNCED
    }
    result["fassungen"] = [
        {
            "table": v.table.key,
            "anker": v.anchor,
            "pruefsumme": v.checksum,
            "entscheidung": v.decision,
            "stand": v.state,
        }
        for v in fassungen.listing(home)
        if v.side == "mac" and v.kind != "ersetzt"
    ]
    return result


# ------------------------------------------------------------------------------- Vergleichen
def _changes() -> dict[str, list[Any]]:
    return {"neu": [], "aendern": []}


@dataclass
class Plan:
    pc: dict[str, list[Any]] = field(default_factory=lambda: {**_changes(), "fassungen": []})
    mac: dict[str, list[Any]] = field(default_factory=_changes)
    base: State = field(default_factory=lambda: {})  # geprüft gleich, dazu die offenen alten
    open_points: list[str] = field(default_factory=lambda: [])
    # Was der PC schon aufbewahrt: (Tabelle, Anker, Prüfsumme) -> (Entscheidung, Stand). None,
    # wenn der PC-Core älter ist und nichts aufbewahren kann.
    kept: dict[tuple[str, str, str], tuple[str | None, str | None]] | None = None

    def count(self, changes: Mapping[str, list[Any]]) -> int:
        return len(changes["neu"]) + len(changes["aendern"])


def _keep(plan: Plan, table: Table, mine: Row, theirs: Row | None, anchor: str, head: str) -> None:
    """Der Abgleich entscheidet nicht selbst: Die Mac-Fassung geht zum PC, außer sie ist dort
    schon. Hat der PC "behalten" entschieden, übernimmt der Mac den PC-Stand."""
    if plan.kept is None:
        plan.open_points.append(f"{head}; der PC-Core ist älter, die Mac-Fassung bleibt nur am Mac")
        return
    found = plan.kept.get((table.key, anchor, _stand(table, mine)))
    if found is not None and found[0] == "behalten":
        if theirs is not None and found[1] == _stand(table, theirs):
            plan.mac["aendern"].append(_change(table, theirs, mine))
            return
        if theirs is None and found[1] is None:
            plan.open_points.append(f"{head}; am PC abgelehnt, bleibt nur am Mac")
            return
    if found is None or found[0] is not None:
        columns = table.compare if theirs is not None else _sent(table)
        extra = ["updated"] if table is ITEMS and theirs is not None else []
        plan.pc["fassungen"].append(
            {
                "table": table.key,
                "id": None if theirs is None else theirs["id"],
                "werte": {c: mine.get(c) for c in (*columns, *extra)},
            }
        )
    plan.open_points.append(f"{head}; entscheiden am PC: jarvis abgleich --fassungen")


def _is_rule(table: Table, *rows: Row) -> bool:
    return table is MEMORIES and any(row.get("kind") == RULE for row in rows)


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


def _conflict(plan: Plan, table: Table, mine: Row, theirs: Row) -> None:
    head = _both_changed(table, mine, theirs)
    _keep(plan, table, mine, theirs, _anchor(table, theirs), head)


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
            changed = _stand(table, row) != entry["stand"]
            after = "geändert" if changed else "noch vorhanden"
            head = f"{table.key}: Nr. {row['id']} am {gone} gelöscht, am {kept} {after}"
            if changed and kept == "Mac" and table is not MEMORIES:
                # Unterwegs geändert: am PC aufheben. Vergessenes Gedächtnis kommt nie zurück.
                _keep(plan, table, row, None, _anchor(table, row), head)
            else:
                plan.open_points.append(head)
            base.append(entry)
            continue
        a, b = _stand(table, mine), _stand(table, theirs)
        if a == b:
            base.append(_entry(table, mine, theirs))
            continue
        if a == entry["stand"]:
            plan.mac["aendern"].append(_change(table, theirs, mine))
        elif b != entry["stand"]:
            _conflict(plan, table, mine, theirs)
        elif _is_rule(table, mine, theirs):
            head = f"{table.key}: Nr. {mine['id']} (Mac) ist oder war eine Regel"
            _keep(plan, table, mine, theirs, _anchor(table, theirs), head)
        else:
            plan.pc["aendern"].append(_change(table, mine, theirs))
        base.append(entry)
    # Ohne gemerkten Stand (erster Abgleich, neue Einträge): erkennen, was schon beide haben.
    pairs = zusammen.pair(table, list(here.values()), list(there.values()))
    base.extend(_entry(table, mine, theirs) for mine, theirs in pairs.same)
    for mine, theirs in pairs.differ:
        _conflict(plan, table, mine, theirs)
    for rows, target, others in ((pairs.new, plan.pc, pc), (pairs.only_target, plan.mac, mac)):
        have = Counter(_same_key(table, row) for row in others)
        for row in rows:
            if target is plan.pc and _is_rule(table, row):
                head = f"{table.key}: Nr. {row['id']} (Mac) ist eine neue Regel"
                _keep(plan, table, row, None, _anchor(table, row), head)
                continue
            target["neu"].append(
                {
                    "table": table.key,
                    "werte": {c: row.get(c) for c in _sent(table)},
                    "vorher": have[_same_key(table, row)],
                }
            )


def _same_key(table: Table, row: Row) -> tuple[Any, ...]:
    return (zusammen.identity(table, row), zusammen.content(table, row))


def _both_changed(table: Table, mac: Row, pc: Row) -> str:
    fields = ", ".join(zusammen.differing(table, mac, pc))
    return (
        f"{table.key}: Nr. {mac['id']} (Mac) und Nr. {pc['id']} (PC) auf beiden Seiten "
        f"verschieden in {fields}"
    )


def make_plan(known: State, mac: dict[str, list[Row]], pc: dict[str, list[Row]]) -> Plan:
    plan = Plan()
    if "fassungen" in pc:
        plan.kept = {}
        for v in sorted(pc["fassungen"], key=lambda v: v["entscheidung"] is None):
            key = (v["table"], v["anker"], v["pruefsumme"])  # offene zuletzt: sie zählen
            plan.kept[key] = (v["entscheidung"], v["stand"])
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


Items = list[tuple[Table, dict[str, Any]]]


def _checked(changes: Mapping[str, Any]) -> dict[str, Items]:
    tables = {table.key: table for table in SYNCED}
    result: dict[str, Items] = {"neu": [], "aendern": [], "fassungen": []}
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
                if kind == "fassungen" and not (item["id"] is None or type(item["id"]) is int):
                    raise SyncError("Unzulässige Anfrage.")
                if kind == "neu" and type(item.get("vorher", 0)) is not int:
                    raise SyncError("Unzulässige Anfrage.")
            except (KeyError, TypeError, ValueError):
                raise SyncError("Unzulässige Anfrage.") from None
            _check(table, values, new=kind == "neu" or (kind == "fassungen" and item["id"] is None))
            found.append((table, item))
    return result


def apply(home: Path, changes: Mapping[str, Any], *, from_device: bool = True) -> None:
    """Fügt an und ändert, je Datenbank in einer Transaktion. Erst wird alles geprüft. Geändert
    wird nur, was noch so ist wie beim Vergleich; sonst bleibt es für den nächsten Lauf. Kommt die
    Änderung von einem Gerät (am PC), wird aus ihr nie eine Regel: die wartet als Fassung."""
    wanted = _checked(changes)
    home.mkdir(parents=True, exist_ok=True)
    now = datetime.now()
    everything = (item for items in wanted.values() for item in items)
    for db in dict.fromkeys(table.db for table, _ in everything):
        path = home / db
        zusammen.STORES[db](path)  # legt an oder ergänzt Spalten, wie beim Start des Servers
        with closing(sqlite3.connect(path, timeout=10.0)) as conn, conn:
            conn.execute("BEGIN IMMEDIATE")
            for table, item in wanted["aendern"]:
                if table.db == db:
                    _update(conn, table, item, from_device, now)
            sent: Counter[tuple[Any, ...]] = Counter()
            for table, item in wanted["neu"]:
                if table.db == db:
                    if from_device and _is_rule(table, item["werte"]):
                        _file(conn, table, {"id": None, "werte": item["werte"]}, now)
                    else:
                        _insert(conn, table, item, sent)
            for table, item in wanted["fassungen"]:
                if table.db == db:
                    _file(conn, table, item, now)


def _insert(
    conn: sqlite3.Connection,
    table: Table,
    item: dict[str, Any],
    sent: Counter[tuple[Any, ...]],
) -> None:
    """`vorher`: so viele gleiche Einträge sah der Absender hier. Sind es schon mehr, kam dieselbe
    Anfrage bereits an (verspätet oder doppelt)."""
    values = item["werte"]
    if "vorher" in item:
        key = _same_key(table, values)
        sent[key] += 1
        same = sum(_same_key(table, row) == key for row in zusammen.rows_of(conn, table))
        if same >= item["vorher"] + sent[key]:
            return
    zusammen.insert(conn, table, values)


def _file(conn: sqlite3.Connection, table: Table, item: dict[str, Any], now: datetime) -> None:
    """Die Fassung des Mac aufheben. Anker und Art bestimmt dieser Rechner selbst."""
    values, number = item["werte"], item["id"]
    row = None
    if number is not None:
        row = next((r for r in zusammen.rows_of(conn, table) if r["id"] == number), None)
        if row is None:
            return
    if _is_rule(table, values, row or {}):
        kind = RULE
    else:
        kind = "konflikt" if row is not None else "geloescht"
    fassungen.add(
        conn,
        table,
        side="mac",
        kind=kind,
        number=number,
        anchor=_anchor(table, row if row is not None else values),
        values=values,
        now=now,
    )


def _update(
    conn: sqlite3.Connection,
    table: Table,
    item: dict[str, Any],
    from_device: bool,
    now: datetime,
) -> None:
    current = next((r for r in zusammen.rows_of(conn, table) if r["id"] == item["id"]), None)
    values = item["werte"]
    if current is None or _stand(table, current) != item["erwartet"]:
        return
    changed = "kind" in values and values["kind"] != current.get("kind")
    if from_device and changed and _is_rule(table, values, current):
        _file(conn, table, item, now)
        return
    side = "pc" if from_device else "mac"  # wessen Stand hier ersetzt wird
    fassungen.replace(conn, table, current, values, side=side, now=now)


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


@contextmanager
def _only_one(data_dir: Path) -> Generator[None]:
    """Nur ein schreibender Lauf zugleich. Die Sperre hält SQLite; sie endet auch bei einem
    Absturz mit dem Prozess."""
    data_dir.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(data_dir / LOCK_FILE, timeout=0, isolation_level=None)) as conn:
        try:
            conn.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            raise SyncError("Ein anderer Abgleich läuft gerade; nichts geändert.") from None
        yield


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
    if not execute:
        return _run(home, data_dir, pc, execute=False, now=now, restart=restart)
    with _only_one(data_dir):
        try:
            return _run(home, data_dir, pc, execute=True, now=now, restart=restart)
        except sqlite3.Error as exc:
            raise SyncError(
                f"Abgebrochen ({type(exc).__name__}). Ein neuer Lauf fügt nichts doppelt an."
            ) from None


def _run(
    home: Path, data_dir: Path, pc: Peer, *, execute: bool, now: datetime, restart: bool
) -> Outcome:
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
    if to_pc or plan.pc["fassungen"]:
        pc.send(plan.pc)
    if to_mac:
        apply(home, plan.mac, from_device=False)
    # Gegenprobe mit frisch gelesenen Ständen: erst was hier gleich ist, gilt als abgeglichen.
    after = make_plan(plan.base, export(home), pc.fetch())
    _save_state(data_dir, after.base)
    pending = after.count(after.pc) + after.count(after.mac) + len(after.pc["fassungen"])
    points = list(after.open_points)
    if pending:
        points.append("Es hat sich währenddessen etwas geändert: bitte noch einmal abgleichen.")
    return Outcome(True, to_pc, to_mac, points, not points, way_back)
