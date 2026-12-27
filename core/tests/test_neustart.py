"""Neustarts und Einspielen: Core-Ende mit echtem Prozess, alte Datenbanken beim ersten Start."""

import signal
import socket
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from pathlib import Path
from typing import Any

import httpx2
import pytest

from jarvis_core.audit.log import AuditLog
from mcp_servers.notes.store import NoteStore


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_until_up(base: str, process: subprocess.Popen[bytes]) -> None:
    deadline = time.monotonic() + 30
    while time.monotonic() < deadline and process.poll() is None:
        try:
            httpx2.get(f"{base}/health", trust_env=False, timeout=1)
            return
        except httpx2.HTTPError:
            time.sleep(0.1)
    pytest.fail("Core ist nicht gestartet.")


@pytest.mark.skipif(sys.platform == "win32", reason="Signale an Kindprozesse nur unter POSIX")
@pytest.mark.parametrize("wish", [signal.SIGINT, signal.SIGTERM])
def test_core_ends_although_a_client_listens(tmp_path: Path, wish: signal.Signals) -> None:
    """Sonst bliebe der alte Core nach Strg+C am Leben, und HUD und Sprachclient hingen an ihm."""
    port = _free_port()
    config = tmp_path / "jarvis.toml"
    config.write_text(
        f'port = {port}\ndata_dir = "data"\nmodel = "x"\n'
        'ollama_base_url = "http://127.0.0.1:9/v1"\n',
        encoding="utf-8",
    )
    base = f"http://127.0.0.1:{port}"
    process = subprocess.Popen(
        [sys.executable, "-c", "from jarvis_core.cli.main import app; app()", "serve"],
        cwd=tmp_path,
        env={"JARVIS_CONFIG": str(config), "HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        _wait_until_up(base, process)
        with httpx2.stream("GET", f"{base}/v1/events", trust_env=False, timeout=20) as events:
            lines = events.iter_lines()  # festhalten: sonst schließt der Strom sofort
            assert next(lines) == "event: ready"
            process.send_signal(wish)
            try:
                process.wait(timeout=20)  # die Verbindung bleibt dabei offen
            except subprocess.TimeoutExpired:
                pytest.fail("Der Core lief nach dem Signal weiter.")
    finally:
        process.kill()
        process.wait()


OLD_NOTES = (
    "CREATE TABLE notes (id INTEGER PRIMARY KEY AUTOINCREMENT, text TEXT NOT NULL, due TEXT, "
    "created TEXT NOT NULL, done_at TEXT)"
)
OLD_AUDIT = (
    "CREATE TABLE audit (id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, "
    "channel TEXT NOT NULL, model TEXT NOT NULL, tokens INTEGER, status TEXT NOT NULL, "
    "prev_hash TEXT NOT NULL, hash TEXT NOT NULL)"
)


@pytest.mark.parametrize(("schema", "store"), [(OLD_NOTES, NoteStore), (OLD_AUDIT, AuditLog)])
def test_two_processes_may_open_an_old_database_at_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, schema: str, store: type
) -> None:
    """Nach dem Einspielen öffnen mehrere Prozesse dieselbe alte Datei. Hier ergänzt der zweite
    die Spalten genau dann, wenn der erste schon nachgesehen hat, was fehlt."""
    path = tmp_path / "alt.sqlite3"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(schema)
    raced: list[bool] = []
    connect = sqlite3.connect

    class Racing(sqlite3.Connection):
        def execute(self, sql: str, *args: Any) -> Any:
            cursor = super().execute(sql, *args)
            if not sql.startswith("PRAGMA table_info") or raced:
                return cursor
            raced.append(True)
            rows = cursor.fetchall()
            store(path)  # der andere Prozess
            return iter(rows)

    def racing_connect(*args: Any, **kwargs: Any) -> sqlite3.Connection:
        return connect(*args, factory=Racing, **kwargs)

    monkeypatch.setattr(sqlite3, "connect", racing_connect)
    store(path)
    assert raced
