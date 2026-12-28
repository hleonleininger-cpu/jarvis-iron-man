"""Datenumzug Mac -> PC (ADR-046 S5, ADR-056).

Quelle ist eine normale Sicherung des Mac (`jarvis backup jetzt`): Sie wird nur gelesen, ihre
Prüfsummen werden geprüft, der Mac bleibt, wie er ist. Am PC wird nur angefügt, nie überschrieben
oder gelöscht; vor dem Schreiben entsteht eine Sicherung des PC. Ohne `execute` passiert nichts.
Meldungen nennen Dateien, Nummern, Felder und Zahlen, nie Inhalte.
"""

import contextlib
import hashlib
import json
import sqlite3
import tempfile
from contextlib import closing
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from jarvis_core.selfcare import backup, zusammen

FOLDER = "umzug"  # unter data_dir: Mac-Audit, abweichende Mac-Dateien, Protokolle
# Was von einem Rechner absichtlich nicht mitkommt, mit Grund.
NOT_TAKEN = {
    "config/jarvis.toml": "der PC hat seine eigene; Unterschiede von Hand übernehmen",
    "data/routinen.json": "Laufzustand des Mac",
    "data/heartbeat.json": "Laufzustand des Mac",
    "data/nachtschicht.json": "Laufzustand des Mac",
}
AUDIT = "data/audit.sqlite3"
# Außerhalb der Sicherung (~/.jarvis): Ziel oder Grund.
OUTSIDE = {
    "faehigkeiten": "nicht übernommen: selbst gebauter Code, am PC nach Durchsicht neu anlegen",
    "claude-auftraege": "nicht übernommen: Arbeitsordner mit Pfaden des Mac",
    "forge.json": "nicht übernommen: Teststand des Mac",
    "nutzung.json": "nicht übernommen: Nutzungszähler des Mac",
    "screenshots": "nicht übernommen: flüchtige Bildschirmfotos",
    "logs": "nicht übernommen: Protokolle des Mac",
    "bin": "Funktion des Clients: Hilfsprogramme des Mac",
    "not-aus": "nicht übernommen: Marke dieses Rechners",
}


class MigrationError(Exception):
    """Umzug nicht möglich (deutsche Meldung). Geschrieben wurde dann nichts, außer die Meldung
    sagt etwas anderes."""


@dataclass
class Report:
    executed: bool
    new: dict[str, int] = field(default_factory=lambda: {})  # Tabelle -> angefügte Zeilen
    present: dict[str, int] = field(default_factory=lambda: {})  # schon da
    copied: list[str] = field(default_factory=lambda: [])
    conflicts: list[str] = field(default_factory=lambda: [])
    skipped: list[str] = field(default_factory=lambda: [])
    way_back: Path | None = None
    verified: bool = False


@dataclass
class _Writes:
    rows: list[list[object]] = field(default_factory=lambda: [])  # [Datei, Tabelle, neue Nummer]
    files: list[str] = field(default_factory=lambda: [])


def _digest(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def _sound(path: Path) -> None:
    try:
        with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
            verdict = conn.execute("PRAGMA integrity_check").fetchone()
    except sqlite3.Error:
        verdict = None
    if not verdict or verdict[0] != "ok":
        raise MigrationError(f"Datenbank beschädigt: {path.name}.")


def _empty(path: Path) -> bool:
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        names = [
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
            )
        ]
        return not any(conn.execute(f'SELECT 1 FROM "{n}" LIMIT 1').fetchone() for n in names)


def _contents(path: Path) -> dict[str, list[str]]:
    """Alle Zeilen je Tabelle, ohne Zähler und Reihenfolge."""
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True)) as conn:
        names = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        ).fetchall()
        return {
            name: sorted(repr(row) for row in conn.execute(f'SELECT * FROM "{name}"'))
            for (name,) in names
        }


def _place(source: Path, target: Path) -> None:
    """Kopiert nur, wenn es das Ziel nicht gibt ("x"): nie über Vorhandenes."""
    target.parent.mkdir(parents=True, exist_ok=True)
    with source.open("rb") as src:
        dst = target.open("xb")  # scheitert, wenn es die Datei gibt: dann bleibt sie unberührt
        try:
            with dst:
                while chunk := src.read(backup.CHUNK):
                    dst.write(chunk)
        except BaseException:
            # Nur die eben selbst angelegte Datei: halb gälte sie beim nächsten Lauf als "am PC
            # anders" und würde nie mehr vollständig.
            target.unlink(missing_ok=True)
            raise


def _merge_database(
    source: Path, target: Path, name: str, report: Report, writes: _Writes, execute: bool
) -> None:
    tables = [t for t in zusammen.TABLES if t.db == name]
    zusammen.STORES[name](source)  # ergänzt Spalten alter Fassungen in der entpackten Kopie
    if execute:
        zusammen.STORES[name](target)  # legt an oder ergänzt, wie beim Start des Servers
    with closing(sqlite3.connect(target if execute else ":memory:", timeout=10.0)) as conn, conn:
        if execute:
            conn.execute("BEGIN IMMEDIATE")  # niemand schreibt zwischen Lesen und Anfügen
        habit_ids: dict[int, int] = {}
        for table in tables:
            there = (
                zusammen.rows_of(conn, table)
                if execute
                else [r for r in zusammen.read_rows(target, table.name) if not table.skip(r)]
            )
            here = zusammen.read_rows(source, table.name)
            pairs = zusammen.pair(table, [r for r in here if not table.skip(r)], there)
            report.new[table.key] = len(pairs.new)
            report.present[table.key] = len(pairs.same)
            left_out = len([r for r in here if table.skip(r)])
            if left_out:
                report.skipped.append(f"{table.key}: {left_out} Timer (gehören dem Gerät)")
            for mine, theirs in pairs.differ:
                report.conflicts.append(
                    f"{table.key}: Nr. {mine['id']} (Mac) und Nr. {theirs['id']} (PC) "
                    f"unterscheiden sich in {', '.join(zusammen.differing(table, mine, theirs))}"
                )
            added: dict[int, int] = {}
            for row in pairs.new:
                added[row["id"]] = zusammen.insert(conn, table, row) if execute else -row["id"]
                if execute:
                    writes.rows.append([name, table.name, added[row["id"]]])
            if table is zusammen.HABITS:
                habit_ids = added | {
                    mine["id"]: theirs["id"] for mine, theirs in (*pairs.same, *pairs.differ)
                }
        if habit_ids:
            _merge_habit_days(source, target, conn, habit_ids, report, writes, execute)


def _merge_habit_days(
    source: Path,
    target: Path,
    conn: sqlite3.Connection,
    ids: dict[int, int],
    report: Report,
    writes: _Writes,
    execute: bool,
) -> None:
    """Abgehakte Tage sind eine Menge: fehlende kommen dazu."""
    known = {
        (row["habit_id"], row["day"]) for row in zusammen.read_rows(target, zusammen.HABIT_LOG)
    }
    wanted = [
        (ids[row["habit_id"]], row["day"])
        for row in zusammen.read_rows(source, zusammen.HABIT_LOG)
        if row["habit_id"] in ids
    ]
    missing = [entry for entry in wanted if entry not in known]
    report.new["notizen.habit_log"] = len(missing)
    if execute:
        conn.executemany("INSERT OR IGNORE INTO habit_log (habit_id, day) VALUES (?, ?)", missing)
        writes.rows.extend(["notizen.sqlite3", "habit_log", habit] for habit, _ in missing)


def _transfer(
    unpacked: dict[str, Path],
    names: list[str],
    roots: dict[str, Path],
    report: Report,
    writes: _Writes,
    execute: bool,
    stamp: str,
) -> None:
    archive = roots["data"] / FOLDER
    for name in sorted(names):
        root, _, relative = name.partition("/")
        source, target = unpacked[root] / relative, roots[root] / relative
        if name in NOT_TAKEN:
            report.skipped.append(f"{name}: {NOT_TAKEN[name]}")
        elif name == AUDIT:
            # Das Protokoll ist eine Prüfsummenkette: nie mischen, nur daneben aufheben.
            kept = archive / f"mac-audit-{_digest(source)[:12]}.sqlite3"
            report.skipped.append(f"{name}: nicht gemischt, als Archiv unter {FOLDER}/{kept.name}")
            if execute and not kept.exists():
                _place(source, kept)
                writes.files.append(f"data/{FOLDER}/{kept.name}")
        elif root == "home" and relative in zusammen.STORES:
            _merge_database(source, target, relative, report, writes, execute)
        elif not target.exists():
            report.copied.append(name)
            if execute:
                _place(source, target)
                writes.files.append(name)
        elif _digest(source) == _digest(target) or (
            name.endswith(".sqlite3") and _contents(source) == _contents(target)
        ):
            report.present[name] = 1
        elif name.endswith(".sqlite3") and _empty(target):
            _fill(source, target, execute)
            report.copied.append(name)
        else:
            report.conflicts.append(f"{name}: am PC anders; unverändert gelassen")
            if execute:
                kept = archive / "konflikte" / stamp / name
                _place(source, kept)


def _fill(source: Path, target: Path, execute: bool) -> None:
    """Eine leere Datenbank am PC bekommt die Zeilen der Quelle (nur gemeinsame Spalten)."""
    if not execute:
        return
    with closing(sqlite3.connect(target, timeout=10.0)) as conn, conn:
        conn.execute("ATTACH DATABASE ? AS quelle", (str(source),))
        query = "SELECT name, sql FROM quelle.sqlite_master WHERE type = 'table'"
        for table, sql in conn.execute(query + " AND name NOT LIKE 'sqlite_%'").fetchall():
            have = {row[1] for row in conn.execute(f'PRAGMA main.table_info("{table}")')}
            if not have:
                conn.execute(sql)
                have = {row[1] for row in conn.execute(f'PRAGMA main.table_info("{table}")')}
            columns = ", ".join(
                f'"{row[1]}"'
                for row in conn.execute(f'PRAGMA quelle.table_info("{table}")')
                if row[1] in have
            )
            conn.execute(
                f'INSERT INTO main."{table}" ({columns}) SELECT {columns} FROM quelle."{table}"'
            )


def own_files(servers: dict[str, list[str]]) -> list[str]:
    """Server mit eigenen Ablagen (`--datei` usw.): Umzug und Abgleich kennen nur ~/.jarvis.
    `servers`: Name -> Argumente aus der Konfiguration."""
    return [
        name
        for name in ("notes", "memory", "projekte")
        if any(
            arg.split("=", 1)[0] in ("--datei", "--journal", "--entwuerfe")
            for arg in servers.get(name, [])
        )
    ]


def migrate(
    archive: Path, roots: dict[str, Path], *, execute: bool = False, now: datetime
) -> Report:
    """Spielt eine Mac-Sicherung in den PC ein. `roots` wie bei der Sicherung (`default_roots`)."""
    report = Report(executed=execute)
    stamp = f"{now:%Y%m%d-%H%M%S}"
    with tempfile.TemporaryDirectory(prefix="jarvis-umzug-") as work:
        unpacked = {root: Path(work) / root for root in roots}
        try:
            names = backup.restore_backup(archive, unpacked)  # prüft jede Prüfsumme
        except backup.BackupError as exc:
            raise MigrationError(str(exc)) from None
        for name in names:
            if name.endswith(".sqlite3"):
                root, _, relative = name.partition("/")
                _sound(unpacked[root] / relative)
        writes = _Writes()
        try:
            if execute:
                report.way_back = secure_home(roots["home"], roots["data"], now)
            _transfer(unpacked, names, roots, report, writes, execute, stamp)
            if execute:
                _protocol(roots, writes, stamp)
                _verify(unpacked, names, roots, report, stamp)
        except (OSError, sqlite3.Error) as exc:
            done = ""
            if execute:
                done = "Ein Teil kann schon angefügt sein; ein neuer Lauf fügt nichts doppelt an."
                if report.way_back is not None:
                    done += f" Stand des PC vorher: {report.way_back}"
                with contextlib.suppress(OSError):  # z. B. Platte voll: der Grund bleibt oben
                    _protocol(roots, _Writes(files=writes.files), stamp)  # ohne Zeilen
            raise MigrationError(
                f"Umzug abgebrochen ({type(exc).__name__}). {done}".strip()
            ) from None
    return report


def secure_home(home: Path, data_dir: Path, now: datetime) -> Path | None:
    """Der Rückweg für Umzug und Abgleich: eine geprüfte Sicherung dessen, was beide ändern können
    (~/.jarvis). Konfiguration und Audit ändern sie nicht; die bleiben auch beim Zurückspielen
    unberührt. None, wenn es noch nichts zu sichern gibt."""
    if not any((home / item).exists() for item in backup.ITEMS["home"]):
        return None
    try:
        result = backup.create_backup(data_dir / FOLDER / "vorher", {"home": home}, now)
        check = backup.verify_backup(result.path)
    except backup.BackupError as exc:
        raise MigrationError(f"Keine Sicherung möglich, nichts geschrieben: {exc}") from None
    if not check.ok:
        raise MigrationError("Die Sicherung ist fehlerhaft, nichts geschrieben.")
    return result.path


def _protocol(roots: dict[str, Path], writes: _Writes, stamp: str) -> None:
    """Was angefügt wurde (Dateien, Tabellen, Nummern, keine Inhalte)."""
    path = roots["data"] / FOLDER / f"protokoll-{stamp}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    number = 1
    while path.exists():
        number += 1
        path = path.with_name(f"protokoll-{stamp}-{number}.json")
    path.write_text(
        json.dumps({"zeilen": writes.rows, "dateien": writes.files}, indent=1), encoding="utf-8"
    )


def _verify(
    unpacked: dict[str, Path],
    names: list[str],
    roots: dict[str, Path],
    report: Report,
    stamp: str,
) -> None:
    """Gegenprobe: ein zweiter Durchgang ohne Schreiben darf nichts mehr zu tun finden."""
    again = Report(executed=False)
    _transfer(unpacked, names, roots, again, _Writes(), False, stamp)
    for name in names:
        root, _, relative = name.partition("/")
        if root == "home" and relative.endswith(".sqlite3"):
            _sound(roots[root] / relative)
    report.verified = not any(again.new.values()) and not again.copied
    if not report.verified:
        raise MigrationError(
            f"Die Gegenprobe ist nicht bestanden. Stand davor: {report.way_back or 'leer'}."
        )


def inventory(roots: dict[str, Path]) -> list[str]:
    """Jedes Element dieses Rechners mit Ziel oder Grund, Zahlen statt Inhalte."""
    lines: list[str] = []
    listed: set[Path] = set()
    for root, items in backup.ITEMS.items():
        for item in items:
            path = roots[root] / item
            listed.add(path)
            if not path.exists():
                continue
            name = f"{root}/{item}"
            if path.is_dir():
                size = f"{sum(p.is_file() for p in path.rglob('*'))} Dateien"
            elif root == "home" and item in zusammen.STORES:
                counts = [
                    f"{t.name}: {len(zusammen.read_rows(path, t.name))}"
                    for t in zusammen.TABLES
                    if t.db == item
                ]
                size = ", ".join(counts)
            else:
                size = f"{path.stat().st_size} Bytes"
            goal = NOT_TAKEN.get(name)
            goal = f"nicht übernommen: {goal}" if goal else "auf den PC"
            if name == AUDIT:
                goal = "auf den PC als Archiv, nie gemischt"
            lines.append(f"{name} ({size}): {goal}")
    for root in ("home", "data"):
        base = roots[root]
        for path in sorted(base.iterdir()) if base.is_dir() else []:
            if path in listed or path.name.endswith(("-wal", "-shm", "-journal")):
                continue
            reason = OUTSIDE.get(path.name)
            if path.name == "voice":
                reason = "Funktion des Clients: Sprecherprofil und Stimmen bleiben am Mac"
            elif path.name in ("backups", FOLDER):
                reason = "nicht übernommen: Sicherungen"
            lines.append(f"{root}/{path.name}: {reason or 'unbekannt, nicht übernommen'}")
    return lines
