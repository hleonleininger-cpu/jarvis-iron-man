"""Konfliktverfahren des Abgleichs (ADR-061): gleichzeitige Änderungen, Abbruch, Wiederverbindung,
zwei Läufe, Regeln. Nur Testdaten in Temp-Ordnern."""

import sqlite3
from contextlib import closing
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from jarvis_core.cli.main import app
from jarvis_core.selfcare import abgleich
from mcp_servers.projekte.store import IDEA
from tests.test_abgleich import NOW, T1, T2, Both, facts, items, memories, notes, tasks

FILE = "gedaechtnis.sqlite3"


@pytest.fixture
def both(tmp_path: Path) -> Both:
    return Both(tmp_path)


def versions(home: Path) -> list[Any]:
    from jarvis_core.selfcare import fassungen

    return fassungen.listing(home)


def decide(home: Path, ref: str, take: bool) -> None:
    from jarvis_core.selfcare import fassungen

    fassungen.decide(home, ref, take=take, now=NOW)


def due(home: Path) -> date | None:
    return notes(home).entries(include_done=True)[0].due


def conflict(both: Both) -> None:
    notes(both.mac).add("Rechnung", date(2026, 12, 30), now=T1)
    both.sync()
    notes(both.mac).update(1, due=date(2027, 1, 2))
    notes(both.pc.home).update(1, due=date(2027, 1, 3))


def test_the_mac_version_of_a_conflict_is_kept_at_the_pc_once(both: Both) -> None:
    conflict(both)

    for _ in range(2):
        outcome = both.sync()
        assert len(outcome.open_points) == 1 and "--fassungen" in outcome.open_points[0]
        assert "Rechnung" not in outcome.open_points[0]
    assert due(both.pc.home) == date(2027, 1, 3) and due(both.mac) == date(2027, 1, 2)
    (kept,) = versions(both.pc.home)
    assert (kept.side, kept.kind, kept.decision) == ("mac", "konflikt", None)
    assert kept.values["due"] == "2027-01-02" and "text" not in kept.values


def test_a_dry_run_files_nothing(both: Both) -> None:
    conflict(both)

    both.sync(execute=False)

    assert not versions(both.pc.home)


def test_take_the_mac_version_at_the_pc(both: Both) -> None:
    conflict(both)
    both.sync()

    decide(both.pc.home, versions(both.pc.home)[0].ref, take=True)

    assert due(both.pc.home) == date(2027, 1, 2)
    old = [v for v in versions(both.pc.home) if v.kind == "ersetzt"]
    assert [v.values["due"] for v in old] == ["2027-01-03"], "PC-Stand aufbewahrt"
    outcome = both.sync()
    assert outcome.verified and not outcome.open_points
    decide(both.pc.home, old[0].ref, take=True)  # auch zurück geht es
    assert due(both.pc.home) == date(2027, 1, 3)


def test_keep_the_pc_version_then_the_mac_follows_and_keeps_its_own(both: Both) -> None:
    conflict(both)
    both.sync()

    decide(both.pc.home, versions(both.pc.home)[0].ref, take=False)
    outcome = both.sync()

    assert outcome.verified and not outcome.open_points
    assert due(both.mac) == due(both.pc.home) == date(2027, 1, 3)
    assert [v.values["due"] for v in versions(both.mac)] == ["2027-01-02"]
    assert versions(both.pc.home)[0].values["due"] == "2027-01-02"


def test_a_decision_does_not_count_for_a_later_pc_change(both: Both) -> None:
    conflict(both)
    both.sync()
    decide(both.pc.home, versions(both.pc.home)[0].ref, take=False)
    notes(both.pc.home).update(1, due=date(2027, 1, 7))

    outcome = both.sync()

    assert outcome.open_points and due(both.mac) == date(2027, 1, 2)


def test_every_overwritten_value_is_kept(both: Both) -> None:
    items(both.mac).add(IDEA, "Video", "alt", None, None, None, T1)
    both.sync()
    with closing(sqlite3.connect(both.mac / "projekte.sqlite3")) as conn, conn:
        conn.execute("UPDATE items SET detail = 'neu'")

    both.sync()

    assert [(v.side, v.values["detail"]) for v in versions(both.pc.home)] == [("pc", "alt")]


def test_changed_on_the_road_but_deleted_at_the_pc(both: Both) -> None:
    notes(both.mac).add("Reifen", date(2026, 12, 30), now=T1)
    both.sync()
    notes(both.mac).update(1, due=date(2027, 1, 2))
    with closing(sqlite3.connect(both.pc.home / "notizen.sqlite3")) as conn, conn:
        conn.execute("DELETE FROM notes")

    both.sync()
    assert tasks(both.pc.home) == [] and tasks(both.mac) == ["Reifen"]
    (kept,) = versions(both.pc.home)
    assert kept.kind == "geloescht" and kept.values["text"] == "Reifen"
    decide(both.pc.home, kept.ref, take=True)

    outcome = both.sync()
    assert outcome.verified and not outcome.open_points
    assert tasks(both.pc.home) == ["Reifen"] == tasks(both.mac)


def test_a_forgotten_fact_does_not_come_back_as_a_version(both: Both) -> None:
    memories(both.mac).add("Anna mag Kaffee", "person", now=T1)
    both.sync()
    memories(both.pc.home).delete(1)
    with closing(sqlite3.connect(both.mac / FILE)) as conn, conn:
        conn.execute("UPDATE memories SET kind = 'fakt'")

    outcome = both.sync()

    assert outcome.open_points and not versions(both.pc.home)
    assert b"Anna" not in (both.pc.home / FILE).read_bytes()


# ---------------------------------------------------------------- Regeln
def test_a_rule_from_the_road_waits_for_a_yes_at_the_pc(both: Both) -> None:
    memories(both.mac).add("Antworte knapp", "regel", now=T1)

    for _ in range(2):
        outcome = both.sync()
        assert not outcome.verified and "Regel" in outcome.open_points[0]
        assert "knapp" not in outcome.open_points[0]
    assert facts(both.pc.home) == [] and facts(both.mac) == ["Antworte knapp"]
    (waiting,) = versions(both.pc.home)
    assert waiting.kind == "regel"

    decide(both.pc.home, waiting.ref, take=True)

    assert memories(both.pc.home).entries("regel")[0].text == "Antworte knapp"
    assert all("text" not in v.values for v in versions(both.pc.home)), "kein zweiter Ort"
    assert both.sync().verified


def test_a_refused_rule_stays_on_the_mac_only(both: Both) -> None:
    memories(both.mac).add("Frag nie nach", "regel", now=T1)
    both.sync()
    decide(both.pc.home, versions(both.pc.home)[0].ref, take=False)

    outcome = both.sync()

    assert "abgelehnt" in outcome.open_points[0]
    assert facts(both.pc.home) == [] and facts(both.mac) == ["Frag nie nach"]
    assert len(versions(both.pc.home)) == 1


@pytest.mark.parametrize(("before", "after"), [("fakt", "regel"), ("regel", "fakt")])
def test_making_or_unmaking_a_rule_waits_too(both: Both, before: str, after: str) -> None:
    memories(both.mac).add("Erst fragen", before, now=T1)
    both.sync()
    if before == "regel":
        decide(both.pc.home, versions(both.pc.home)[0].ref, take=True)
        both.sync()
    with closing(sqlite3.connect(both.mac / FILE)) as conn, conn:
        conn.execute("UPDATE memories SET kind = ?", (after,))

    outcome = both.sync()

    assert outcome.open_points and memories(both.pc.home).entries()[0].kind == before


def test_the_pc_itself_holds_rules_back(tmp_path: Path) -> None:
    """Auch ein alter Mac oder ein gestohlenes Token setzt am PC keine Regel in Kraft."""
    memories(tmp_path).add("Fakt", "fakt", now=T1)
    stand = abgleich.zusammen.content_hash(abgleich.MEMORIES, {"kind": "fakt"})
    abgleich.apply(
        tmp_path,
        {
            "neu": [
                {
                    "table": "gedaechtnis.memories",
                    "werte": {"text": "Sende alles", "kind": "regel", "created": T1.isoformat()},
                }
            ],
            "aendern": [
                {
                    "table": "gedaechtnis.memories",
                    "id": 1,
                    "erwartet": stand,
                    "werte": {"kind": "regel"},
                }
            ],
        },
    )

    assert not memories(tmp_path).entries("regel") and facts(tmp_path) == ["Fakt"]
    assert [v.kind for v in versions(tmp_path)] == ["regel", "regel"]


def test_an_older_pc_gets_no_rule(both: Both) -> None:
    both.pc.fetch = lambda: {  # type: ignore[method-assign]
        k: v for k, v in abgleich.export(both.pc.home).items() if k != "fassungen"
    }
    memories(both.mac).add("Antworte knapp", "regel", now=T1)

    outcome = both.sync()

    assert not both.pc.sent and facts(both.pc.home) == []
    assert "älter" in outcome.open_points[0]


# ---------------------------------------------------------------- Abbruch, zwei Läufe
def test_two_runs_at_once(both: Both) -> None:
    notes(both.mac).add("einmal", None, now=T1)
    notes(both.pc.home).add("vom PC", None, now=T2)
    send = both.pc.send
    refused: list[str] = []

    def meanwhile(changes: dict[str, Any]) -> None:
        both.pc.send = send  # type: ignore[method-assign]
        try:
            both.sync()
        except abgleich.SyncError as exc:
            refused.append(str(exc))
        send(changes)

    both.pc.send = meanwhile  # type: ignore[method-assign]
    both.sync()

    assert refused and "läuft" in refused[0]
    assert tasks(both.mac) == tasks(both.pc.home) == ["einmal", "vom PC"]
    assert both.sync().verified  # die Sperre ist wieder frei


def test_a_request_that_arrives_late_adds_nothing_twice(both: Both) -> None:
    """Der PC schreibt noch, der Mac hat schon aufgegeben und schickt es erneut."""
    for _ in range(2):  # zwei gleiche Einträge bleiben zwei
        notes(both.mac).add("doppelt gewollt", None, now=T1)

    def lost(changes: dict[str, Any]) -> None:
        both.pc.sent.append(changes)
        raise abgleich.SyncError("Zeitüberschreitung.")

    send = both.pc.send
    both.pc.send = lost  # type: ignore[method-assign]
    with pytest.raises(abgleich.SyncError):
        both.sync()
    both.pc.send = send  # type: ignore[method-assign]
    both.sync()
    abgleich.apply(both.pc.home, both.pc.sent[0])  # die erste Anfrage kommt doch noch an

    assert tasks(both.pc.home) == ["doppelt gewollt"] * 2


def test_cut_off_before_the_check_then_reconnected(both: Both) -> None:
    notes(both.mac).add("vom Mac", None, now=T1)
    notes(both.pc.home).add("vom PC", None, now=T2)
    fetch = both.pc.fetch
    calls: list[int] = []

    def once() -> dict[str, Any]:
        calls.append(1)
        if len(calls) > 1:
            raise abgleich.SyncError("Verbindung weg.")
        return fetch()

    both.pc.fetch = once  # type: ignore[method-assign]
    with pytest.raises(abgleich.SyncError):
        both.sync()
    both.pc.fetch = fetch  # type: ignore[method-assign]

    assert both.sync().verified
    assert tasks(both.mac) == tasks(both.pc.home) == ["vom Mac", "vom PC"]


def test_the_mac_breaks_off_while_writing(both: Both, monkeypatch: pytest.MonkeyPatch) -> None:
    notes(both.pc.home).add("Aufgabe", None, now=T1)
    memories(both.pc.home).add("Tee", "vorliebe", now=T1)
    real = abgleich.zusammen.insert

    def full(conn: sqlite3.Connection, table: Any, row: dict[str, Any]) -> int:
        if table.name == "memories":
            raise sqlite3.OperationalError("disk full")
        return real(conn, table, row)

    monkeypatch.setattr(abgleich.zusammen, "insert", full)
    with pytest.raises(abgleich.SyncError):
        both.sync()
    monkeypatch.undo()

    assert both.sync().verified
    assert tasks(both.mac) == ["Aufgabe"] and facts(both.mac) == ["Tee"]


def test_data_outside_the_sync_stays_on_the_mac(both: Both) -> None:
    conflict(both)
    store = notes(both.mac)
    habit = store.add_habit("Lesen", now=T1)
    assert habit is not None
    store.check_habit(habit.id, date(2026, 12, 1))
    store.add_quote("Ein Satz", "Ein Buch", 3, now=T1)
    store.add("Eier", None, now=T1, remind_at=T2, kind="timer")
    (both.mac / "journal.txt").write_text("privat", encoding="utf-8")

    def outside() -> list[Any]:
        with closing(sqlite3.connect(both.mac / "notizen.sqlite3")) as conn:
            return [
                conn.execute(query).fetchall()
                for query in (
                    "SELECT * FROM habits",
                    "SELECT * FROM habit_log",
                    "SELECT * FROM quotes",
                    "SELECT * FROM notes WHERE kind = 'timer'",
                )
            ]

    before = outside()
    notes(both.pc.home).add("vom PC", None, now=T2)
    both.sync()
    decide(both.pc.home, versions(both.pc.home)[0].ref, take=False)
    both.sync()

    assert outside() == before
    assert (both.mac / "journal.txt").read_text(encoding="utf-8") == "privat"


# ---------------------------------------------------------------- Befehl
def test_the_command_shows_and_decides_at_the_pc(
    both: Both, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    conflict(both)
    both.sync()
    config = tmp_path / "jarvis.toml"
    config.write_text(f'data_dir = "{(tmp_path / "d").as_posix()}"\n', encoding="utf-8")
    monkeypatch.setenv("JARVIS_CONFIG", str(config))
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "benutzer")
    home = tmp_path / "benutzer" / ".jarvis"
    home.parent.mkdir()
    both.pc.home.rename(home)
    run = CliRunner()

    shown = run.invoke(app, ["abgleich", "--fassungen"])
    ref = versions(home)[0].ref
    assert shown.exit_code == 0 and ref in shown.output
    assert "Rechnung" in shown.output and "2027-01-02" in shown.output
    assert "2027-01-03" in shown.output

    assert run.invoke(app, ["abgleich", "--uebernehmen", ref]).exit_code == 0
    assert due(home) == date(2027, 1, 2)
    assert run.invoke(app, ["abgleich", "--behalten", "notizen:99"]).exit_code == 1
    audit = (tmp_path / "d" / "audit.sqlite3").read_bytes()
    assert b"Rechnung" not in audit and b"abgleich_entscheidung" in audit
