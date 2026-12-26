"""Persistente Aufgaben im Projekte-Server (ADR-042). Nur lokale Dateien (tmp_path)."""

import sqlite3
import tomllib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from mcp_servers.projekte import server
from mcp_servers.projekte.store import ProjectStore

NOW = datetime(2026, 11, 14, 12, 0, tzinfo=server.TZ)


@pytest.fixture
def db(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    path = tmp_path / "projekte.sqlite3"
    monkeypatch.setattr(server, "_store", ProjectStore(path))
    return path


def restart(path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(server, "_store", ProjectStore(path))


def add(titel: str, **kwargs: Any) -> int:
    result = server.add_task_data(titel, **kwargs)
    assert result["ok"], result
    return result["id"]


def claim(worker: str, id: int | None = None, later: int = 0, **kwargs: Any) -> dict[str, Any]:
    return server.claim_task_data(worker, id, now=NOW + timedelta(minutes=later), **kwargs)


def report(id: int, worker: str, later: int = 0, **kwargs: Any) -> dict[str, Any]:
    return server.report_task_data(id, worker, now=NOW + timedelta(minutes=later), **kwargs)


def show(id: int, later: int = 0) -> dict[str, Any]:
    result = server.list_tasks_data(id=id, now=NOW + timedelta(minutes=later))
    return result["eintraege"][0]


def test_priority_decides_which_task_comes_next(db: Path) -> None:
    add("klein", prioritaet="niedrig")
    add("normal")
    high = add("dringend", prioritaet="hoch")
    listed = server.list_tasks_data(now=NOW)["eintraege"]
    assert [e["titel"] for e in listed] == ["dringend", "normal", "klein"]
    assert claim("forge")["aufgabe"]["id"] == high


def test_claim_is_exclusive_until_it_expires(db: Path) -> None:
    task = add("bauen")
    assert claim("forge", task, minuten=30)["aufgabe"]["worker"] == "forge"
    assert claim("cipher", task, later=29)["grund"] == "busy"
    assert claim("cipher", later=29)["grund"] == "nothing_to_do"
    assert claim("cipher", task, later=31)["aufgabe"]["worker"] == "cipher"
    assert report(task, "forge", later=32, checkpoint="zu spät")["grund"] == "not_claimed"


def test_report_extends_the_claim(db: Path) -> None:
    task = add("bauen")
    claim("forge", task, minuten=30)
    assert report(task, "forge", later=20, checkpoint="halb", minuten=30)["ok"]
    assert claim("cipher", task, later=45)["grund"] == "busy"


def test_parallel_workers_get_different_tasks(db: Path) -> None:
    ids = {add(f"a{n}") for n in range(4)}

    def take(number: int) -> int | None:
        result = claim(f"w{number}")
        return result["aufgabe"]["id"] if result["ok"] else None

    with ThreadPoolExecutor(max_workers=8) as pool:
        got = [i for i in pool.map(take, range(8)) if i is not None]
    assert sorted(got) == sorted(ids)


def test_dependencies_block_until_done(db: Path) -> None:
    first = add("erst")
    second = add("dann", prioritaet="hoch", haengt_ab=[first])
    assert show(second)["stand"] == "BLOCKED" and show(second)["wartet_auf"] == [first]
    assert claim("forge", second)["grund"] == "waiting"
    assert claim("forge")["aufgabe"]["id"] == first
    assert report(first, "forge", status="fertig")["ok"]
    assert show(second)["stand"] == "NOT STARTED"
    assert claim("forge")["aufgabe"]["id"] == second


def test_resume_after_restart(db: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    add("anderes", prioritaet="hoch", geplant=True)
    task = add("lang")
    add("später")
    claim("forge", task)
    report(task, "forge", checkpoint="Schritt 1 von 3")
    report(task, "forge", checkpoint="Schritt 2 von 3")
    restart(db, monkeypatch)
    resumed = claim("forge", later=5)["aufgabe"]
    assert (resumed["id"], resumed["checkpoint"], resumed["stand"]) == (
        task,
        "Schritt 2 von 3",
        "PARTIAL",
    )
    other = claim("cipher", task, later=600)["aufgabe"]
    assert other["checkpoint"] == "Schritt 2 von 3"


def test_errors_and_test_results_are_logged(db: Path) -> None:
    task = add("prüfen")
    claim("forge", task)
    report(task, "forge", fehler="Import fehlt")
    report(task, "forge", test="pytest: 1 failed", bestanden=False)
    report(task, "forge", test="pytest: 12 passed", bestanden=True, status="fertig")
    entry = show(task)
    assert entry["stand"] == "COMPLETE" and "worker" not in entry
    assert [(p["art"], p["text"], p.get("bestanden")) for p in entry["protokoll"]] == [
        ("fehler", "Import fehlt", None),
        ("test", "pytest: 1 failed", False),
        ("test", "pytest: 12 passed", True),
    ]
    assert claim("forge", task)["grund"] == "not_claimable"
    assert report(task, "forge", fehler="x")["grund"] == "not_claimed"


@pytest.mark.parametrize(
    ("status", "stand"), [("blockiert", "BLOCKED"), (None, "PARTIAL")], ids=["blocked", "handover"]
)
def test_giving_up_frees_the_task(db: Path, status: str | None, stand: str) -> None:
    task = add("bauen")
    claim("forge", task)
    result = report(task, "forge", checkpoint="bis hier", status=status, abgeben=True)
    assert result["ok"] and result["aufgabe"]["stand"] == stand
    assert "worker" not in result["aufgabe"]
    assert claim("cipher", task)["ok"] is (status is None)


def test_status_cannot_overrule_a_running_claim(db: Path) -> None:
    task = add("bauen", geplant=True)
    assert show(task)["stand"] == "PLANNED"
    assert claim("forge", task)["grund"] == "not_claimable"
    assert server.set_status_data(task, "nicht_begonnen", now=NOW)["ok"]
    claim("forge", task)
    assert server.set_status_data(task, "fertig", now=NOW)["grund"] == "busy"
    assert server.set_status_data(task, "fertig", now=NOW + timedelta(hours=2))["ok"]
    assert report(task, "forge", later=121, checkpoint="x")["grund"] == "not_claimed"


@pytest.mark.parametrize(
    "call",
    [
        lambda: server.add_task_data(""),
        lambda: server.add_task_data("a", prioritaet="sofort"),
        lambda: server.add_task_data("a", haengt_ab=[99]),
        lambda: server.claim_task_data(" "),
        lambda: server.claim_task_data("forge", minuten=0),
        lambda: server.claim_task_data("forge", id=99),
        lambda: server.report_task_data(99, "forge", checkpoint="x"),
        lambda: server.report_task_data(1, "forge", test="pytest"),
        lambda: server.report_task_data(1, "forge", status="geplant"),
        lambda: server.report_task_data(1, "forge", checkpoint="x" * 2001),
        lambda: server.list_tasks_data("offen"),
        lambda: server.list_tasks_data(id=99),
    ],
)
def test_invalid_calls_are_rejected(db: Path, call: Callable[[], dict[str, Any]]) -> None:
    add("eine")
    claim("forge", 1)
    result = call()
    assert result["ok"] is False and result["fehler"]
    assert server.store().count() == 1 and server.store().log(1) == []


def test_ideas_are_no_tasks(db: Path) -> None:
    idea = server.add_idea_data("Vorlage")["id"]
    assert claim("forge", idea)["grund"] == "not_found"
    assert claim("forge")["grund"] == "nothing_to_do"
    assert server.add_task_data("a", haengt_ab=[idea])["ok"] is False
    add("echte")
    assert server.list_ideas_data(now=NOW)["anzahl"] == 1
    assert server.list_tasks_data(now=NOW)["anzahl"] == 1


def test_old_database_file_keeps_working(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tmp_path / "alt.sqlite3"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(
            "CREATE TABLE items (id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT NOT NULL, "
            "title TEXT NOT NULL, detail TEXT, category TEXT, status TEXT NOT NULL, due TEXT, "
            "amount_cents INTEGER, created TEXT NOT NULL, updated TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT INTO items (kind, title, status, created, updated) VALUES "
            "('idee', 'Alt', 'neu', '2026-11-01T10:00:00+00:00', '2026-11-01T10:00:00+00:00')"
        )
    restart(path, monkeypatch)
    restart(path, monkeypatch)  # zweites Öffnen ergänzt nichts doppelt
    assert server.list_ideas_data(now=NOW)["eintraege"][0]["titel"] == "Alt"
    assert server.set_status_data(1, "in_arbeit")["ok"]
    assert claim("forge", add("neu"))["ok"]


def test_example_config_classifies_the_task_tools() -> None:
    example = Path(__file__).parents[1] / "jarvis.example.toml"
    tools = tomllib.loads(example.read_text(encoding="utf-8"))["mcp_servers"]["projekte"]["tools"]
    assert {name: tools.get(name) for name in ("add_task", "list_tasks", "claim_task")} == {
        "add_task": "WRITE_LOCAL",
        "list_tasks": "READ",
        "claim_task": "WRITE_LOCAL",
    }
    assert tools.get("report_task") == "WRITE_LOCAL"
