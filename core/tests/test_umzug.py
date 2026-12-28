"""Datenumzug Mac -> PC (ADR-046 S5, ADR-056): nur Testdaten in Temp-Ordnern."""

import hashlib
import json
import sqlite3
import zipfile
from contextlib import closing
from datetime import UTC, date, datetime
from pathlib import Path
from typing import IO, Any

import pytest
from typer.testing import CliRunner

from jarvis_core.selfcare import backup, umzug
from mcp_servers.memory.store import MemoryStore
from mcp_servers.notes.store import NoteStore
from mcp_servers.projekte.store import IDEA, ProjectStore

NOW = datetime(2026, 12, 28, 12, 0, 0)
T1 = datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
T2 = datetime(2026, 12, 2, 8, 0, tzinfo=UTC)


def make_roots(base: Path) -> dict[str, Path]:
    roots = {name: base / name for name in ("home", "data", "config")}
    for folder in roots.values():
        folder.mkdir(parents=True)
    return roots


def tree(base: Path) -> dict[str, str]:
    return {
        p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
        if p.is_file()
        else "Ordner"
        for p in sorted(base.rglob("*"))
    }


def notes(roots: dict[str, Path]) -> NoteStore:
    return NoteStore(roots["home"] / "notizen.sqlite3")


def memories(roots: dict[str, Path]) -> MemoryStore:
    return MemoryStore(roots["home"] / "gedaechtnis.sqlite3")


def texts(roots: dict[str, Path]) -> list[str]:
    return sorted(n.text for n in notes(roots).entries(include_done=True))


def package(roots: dict[str, Path], where: Path) -> Path:
    return backup.create_backup(where, roots, NOW).path


@pytest.fixture
def mac(tmp_path: Path) -> dict[str, Path]:
    return make_roots(tmp_path / "mac")


@pytest.fixture
def pc(tmp_path: Path) -> dict[str, Path]:
    return make_roots(tmp_path / "pc")


def run(archive: Path, pc: dict[str, Path], execute: bool = True) -> umzug.Report:
    return umzug.migrate(archive, pc, execute=execute, now=NOW)


def test_dry_run_is_the_default_and_changes_nothing(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path
) -> None:
    notes(mac).add("Milch kaufen", None, now=T1)
    memories(mac).add("Ich trinke Tee", "vorliebe", now=T1)
    (mac["home"] / "journal").mkdir()
    (mac["home"] / "journal" / "2026-12-05.md").write_text("Tag", encoding="utf-8")
    notes(pc).add("Nur am PC", None, now=T2)
    archive = package(mac, tmp_path / "zips")
    before = tree(tmp_path / "pc"), tree(tmp_path / "mac"), archive.read_bytes()

    report = umzug.migrate(archive, pc, now=NOW)

    assert not report.executed
    assert report.new["notizen.notes"] == 1 and report.new["gedaechtnis.memories"] == 1
    assert report.copied == ["home/journal/2026-12-05.md"]
    assert (tree(tmp_path / "pc"), tree(tmp_path / "mac"), archive.read_bytes()) == before


def test_merges_without_loss_and_a_second_run_adds_nothing(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path
) -> None:
    notes(mac).add("Milch kaufen", None, now=T1)
    notes(mac).add("Doppelt", None, now=T1)
    notes(mac).add("Doppelt", None, now=T1)
    notes(pc).add("Nur am PC", None, now=T2)
    memories(mac).add("Ich trinke Tee", "vorliebe", now=T1)
    memories(pc).add("ich TRINKE tee", "vorliebe", now=T2)
    ProjectStore(mac["home"] / "projekte.sqlite3").add(IDEA, "Video", None, None, None, None, T1)
    archive = package(mac, tmp_path / "zips")
    mac_before = tree(tmp_path / "mac")

    report = run(archive, pc)

    assert report.executed and report.verified and not report.conflicts
    assert texts(pc) == ["Doppelt", "Doppelt", "Milch kaufen", "Nur am PC"]
    assert [m.text for m in memories(pc).entries()] == ["ich TRINKE tee"]
    assert [i.title for i in ProjectStore(pc["home"] / "projekte.sqlite3").entries(IDEA)] == [
        "Video"
    ]
    assert tree(tmp_path / "mac") == mac_before

    again = run(archive, pc)
    assert again.verified and not any(again.new.values())
    assert texts(pc) == ["Doppelt", "Doppelt", "Milch kaufen", "Nur am PC"]


def test_conflicts_are_reported_and_nothing_is_overwritten(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path
) -> None:
    for roots in (mac, pc):
        notes(roots).add("Rechnung", date(2026, 12, 30), now=T1)
        (roots["home"] / "journal").mkdir()
    notes(mac).complete(1, now=T2)
    memories(mac).add("Anna mag Kaffee", "person", now=T1)
    memories(pc).add("Anna mag Kaffee", "fakt", now=T1)
    (mac["home"] / "journal" / "d.md").write_text("vom Mac", encoding="utf-8")
    (pc["home"] / "journal" / "d.md").write_text("vom PC", encoding="utf-8")
    archive = package(mac, tmp_path / "zips")

    report = run(archive, pc)

    assert report.verified
    assert len(report.conflicts) == 3
    assert [n.done for n in notes(pc).entries(include_done=True)] == [False]
    assert memories(pc).entries()[0].kind == "fakt"
    assert (pc["home"] / "journal" / "d.md").read_text(encoding="utf-8") == "vom PC"
    kept = list((pc["data"] / "umzug").rglob("d.md"))
    assert [p.read_text(encoding="utf-8") for p in kept] == ["vom Mac"]
    # Konflikte nennen Nummern und Felder, nie den Inhalt.
    assert not any("Anna" in line or "Rechnung" in line for line in report.conflicts)


def test_audit_and_config_are_never_mixed(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path
) -> None:
    for roots, value in ((mac, "mac"), (pc, "pc")):
        with closing(sqlite3.connect(roots["data"] / "audit.sqlite3")) as conn, conn:
            conn.execute("CREATE TABLE t (x TEXT)")
            conn.execute("INSERT INTO t VALUES (?)", (value,))
        (roots["config"] / "jarvis.toml").write_text(f'anrede = "{value}"\n', encoding="utf-8")
        (roots["data"] / "routinen.json").write_text(f'{{"{value}": 1}}', encoding="utf-8")
    notes(mac).add("x", None, now=T1)
    untouched = [pc["data"] / "audit.sqlite3", pc["config"] / "jarvis.toml"]
    before = [p.read_bytes() for p in (*untouched, pc["data"] / "routinen.json")]

    report = run(package(mac, tmp_path / "zips"), pc)

    assert [p.read_bytes() for p in (*untouched, pc["data"] / "routinen.json")] == before
    assert len(list((pc["data"] / "umzug").glob("mac-audit-*.sqlite3"))) == 1
    assert any("jarvis.toml" in line for line in report.skipped)


def test_a_damaged_package_writes_nothing(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path
) -> None:
    notes(mac).add("x", None, now=T1)
    archive = package(mac, tmp_path / "zips")
    broken = tmp_path / "kaputt.zip"
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(broken, "w") as target:
        for info in source.infolist():
            data = source.read(info.filename)
            if info.filename.endswith(".sqlite3"):
                data = data[:-1] + bytes([data[-1] ^ 1])
            target.writestr(info.filename, data)
    before = tree(tmp_path / "pc")

    with pytest.raises(umzug.MigrationError):
        run(broken, pc)
    assert tree(tmp_path / "pc") == before


def test_old_databases_are_merged(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path
) -> None:
    """Notizen aus einer alten Fassung (ohne die später ergänzten Spalten) auf beiden Seiten."""
    for roots, text in ((mac, "alt vom Mac"), (pc, "alt vom PC")):
        with closing(sqlite3.connect(roots["home"] / "notizen.sqlite3")) as conn, conn:
            conn.execute(
                "CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL,"
                " due TEXT, created TEXT NOT NULL, done_at TEXT)"
            )
            conn.execute("INSERT INTO notes (text, created) VALUES (?, ?)", (text, T1.isoformat()))

    report = run(package(mac, tmp_path / "zips"), pc)

    assert report.verified
    assert texts(pc) == ["alt vom Mac", "alt vom PC"]


def test_habits_keep_their_days_and_timers_stay_behind(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path
) -> None:
    lesen = notes(mac).add_habit("Lesen", now=T1)
    assert lesen is not None
    notes(mac).check_habit(lesen.id, date(2026, 12, 1))
    sport = notes(pc).add_habit("Sport", now=T2)
    assert sport is not None
    notes(mac).add("Ei", None, now=T1, remind_at=T1, kind="timer")

    run(package(mac, tmp_path / "zips"), pc)
    run(package(mac, tmp_path / "zips"), pc)

    days = {h.name: h.days for h in notes(pc).habits()}
    assert days == {"Sport": frozenset(), "Lesen": frozenset({date(2026, 12, 1)})}
    assert notes(pc).timers() == []


def test_the_pc_is_backed_up_first_and_the_way_back_works(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path
) -> None:
    notes(mac).add("vom Mac", None, now=T1)
    notes(pc).add("vom PC", None, now=T2)

    report = run(package(mac, tmp_path / "zips"), pc)

    assert report.way_back is not None and report.way_back.is_file()
    backup.restore_backup(report.way_back, pc, overwrite=True)
    assert texts(pc) == ["vom PC"]
    protocol = json.loads(next((pc["data"] / "umzug").glob("protokoll-*.json")).read_text("utf-8"))
    assert protocol["zeilen"] == [["notizen.sqlite3", "notes", 2]]
    assert "vom Mac" not in json.dumps(protocol)


def test_inventory_names_every_element_and_its_destination(mac: dict[str, Path]) -> None:
    notes(mac).add("geheimer Text", None, now=T1)
    (mac["home"] / "faehigkeiten").mkdir()
    (mac["home"] / "etwas-neues").write_text("?", encoding="utf-8")

    lines = umzug.inventory(mac)

    joined = "\n".join(lines)
    assert "notizen.sqlite3" in joined and "notes: 1" in joined
    assert "faehigkeiten" in joined and "etwas-neues" in joined
    assert "geheimer Text" not in joined


def test_the_command_only_tries_without_the_switch(
    mac: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from jarvis_core.cli.main import app

    home = tmp_path / "benutzer"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    config = tmp_path / "jarvis.toml"
    config.write_text(f'data_dir = "{(tmp_path / "daten").as_posix()}"\n', encoding="utf-8")
    monkeypatch.setenv("JARVIS_CONFIG", str(config))
    notes(mac).add("Testnotiz", None, now=T1)
    archive = package(mac, tmp_path / "zips")

    result = CliRunner().invoke(app, ["umzug", "einspielen", str(archive)])

    assert result.exit_code == 0, result.output
    assert "Probelauf" in result.output
    assert not (home / ".jarvis").exists()

    result = CliRunner().invoke(app, ["umzug", "einspielen", str(archive), "--ausfuehren"])
    assert result.exit_code == 0, result.output
    assert [n.text for n in NoteStore(home / ".jarvis" / "notizen.sqlite3").entries()] == [
        "Testnotiz"
    ]


def test_an_empty_database_on_the_pc_is_filled_once(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path
) -> None:
    schema = "CREATE TABLE klausuren (id INTEGER PRIMARY KEY AUTOINCREMENT, fach TEXT NOT NULL)"
    for roots in (mac, pc):
        with closing(sqlite3.connect(roots["home"] / "akademie.sqlite3")) as conn, conn:
            conn.execute(schema)
    with closing(sqlite3.connect(mac["home"] / "akademie.sqlite3")) as conn, conn:
        conn.execute("INSERT INTO klausuren (fach) VALUES ('weg'), ('Mathe')")
        conn.execute("DELETE FROM klausuren WHERE fach = 'weg'")  # Zähler weiter als die Zeilen
    archive = package(mac, tmp_path / "zips")

    assert run(archive, pc).verified
    again = run(archive, pc)

    assert not again.conflicts and not again.copied
    with closing(sqlite3.connect(pc["home"] / "akademie.sqlite3")) as conn:
        assert conn.execute("SELECT id, fach FROM klausuren").fetchall() == [(2, "Mathe")]


def test_the_way_back_never_touches_config_or_audit(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path
) -> None:
    notes(mac).add("vom Mac", None, now=T1)
    notes(pc).add("vom PC", None, now=T2)
    (pc["config"] / "jarvis.toml").write_text('anrede = "x"\n', encoding="utf-8")
    with closing(sqlite3.connect(pc["data"] / "audit.sqlite3")) as conn, conn:
        conn.execute("CREATE TABLE t (x TEXT)")

    report = run(package(mac, tmp_path / "zips"), pc)

    assert report.way_back is not None
    with zipfile.ZipFile(report.way_back) as saved:
        assert sorted(saved.namelist()) == ["home/notizen.sqlite3", "manifest.json"]


def test_a_server_with_its_own_file_stops_the_move(
    mac: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Sonst landeten die Daten in ~/.jarvis, während der PC eine andere Datei liest."""
    from jarvis_core.cli.main import app

    home = tmp_path / "benutzer"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    config = tmp_path / "jarvis.toml"
    config.write_text(
        '[mcp_servers.notes]\ncommand = "python"\n'
        'args = ["-m", "mcp_servers.notes", "--datei=anderswo.sqlite3"]\n'
        "[mcp_servers.notes.tools]\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("JARVIS_CONFIG", str(config))
    notes(mac).add("x", None, now=T1)
    archive = package(mac, tmp_path / "zips")

    result = CliRunner().invoke(app, ["umzug", "einspielen", str(archive), "--ausfuehren"])

    assert result.exit_code == 1
    assert "--datei" in result.output
    assert not (home / ".jarvis").exists()


def test_a_broken_copy_leaves_no_half_file_and_names_the_way_back(
    mac: dict[str, Path], pc: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (mac["home"] / "journal").mkdir()
    (mac["home"] / "journal" / "a.md").write_text("erster Tag", encoding="utf-8")
    (mac["home"] / "journal" / "b.md").write_text("zweiter Tag " * 100, encoding="utf-8")
    notes(pc).add("vom PC", None, now=T2)
    archive = package(mac, tmp_path / "zips")
    real_open = Path.open

    class Full:
        def __init__(self, handle: IO[bytes]) -> None:
            self.handle = handle

        def __enter__(self) -> "Full":
            return self

        def __exit__(self, *_: object) -> None:
            self.handle.close()

        def write(self, data: bytes) -> int:
            self.handle.write(data[:5])
            raise OSError(28, "Platte voll")

    def full_disk(self: Path, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        handle = real_open(self, mode, *args, **kwargs)
        return Full(handle) if mode == "xb" and self.name == "b.md" else handle

    monkeypatch.setattr(Path, "open", full_disk)
    with pytest.raises(umzug.MigrationError) as caught:
        run(archive, pc)
    monkeypatch.setattr(Path, "open", real_open)

    assert not (pc["home"] / "journal" / "b.md").exists(), "halbe Datei bliebe für immer"
    saved = next((pc["data"] / "umzug" / "vorher").glob("*.zip"))
    assert str(saved) in str(caught.value)
    listed = next((pc["data"] / "umzug").glob("protokoll-*.json")).read_text(encoding="utf-8")
    assert json.loads(listed)["dateien"] == ["home/journal/a.md"]
    assert run(archive, pc).verified
    assert (pc["home"] / "journal" / "b.md").read_text(encoding="utf-8").startswith("zweiter")
