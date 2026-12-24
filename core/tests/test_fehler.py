"""M13.6: Fehlerauswertung nur aus Zahlen und Fehlerarten, nie aus Inhalten."""

import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from jarvis_core.audit import AuditLog
from jarvis_core.selfcare import fehler

TRACE = """Traceback (most recent call last):
  File "x.py", line 1, in f
ValueError: Passwort hunter2 falsch
httpx.ConnectError: [Errno 111] Verbindung zu geheim.example abgelehnt
"""


def test_read_logs_keeps_kinds_not_messages(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    logs.mkdir()
    structured = [
        json.dumps({"level": "warning", "event": "backup_failed", "error": "OSError"}),
        json.dumps({"level": "info", "event": "backup_ok"}),
        json.dumps({"level": "error", "event": "Geheimer Satz mit Inhalt!"}),
        "kein json {",
    ]
    (logs / "notes.log").write_text(TRACE + "\n".join(structured), encoding="utf-8")
    kinds = fehler.read_logs(logs)
    assert kinds == Counter({
        ("notes", "ValueError"): 1, ("notes", "ConnectError"): 1,
        ("notes", "backup_failed:OSError"): 1, ("notes", "ereignis"): 1,
    })  # fmt: skip
    assert "hunter2" not in str(kinds) and "geheim" not in str(kinds)
    assert fehler.read_logs(tmp_path / "gibtsnicht") == Counter()


def test_old_log_lines_do_not_count_for_the_period(tmp_path: Path) -> None:
    logs = tmp_path / "logs"
    logs.mkdir()

    def line(day: str, error: str) -> str:
        return json.dumps(
            {"level": "error", "event": "x_failed", "error": error, "timestamp": f"{day}T10:00:00Z"}
        )

    text = [
        line("2026-11-01", "OSError"),
        "ValueError: alt",
        line("2026-12-20", "KeyError"),
        "TypeError: neu",
    ]
    (logs / "notes.log").write_text("\n".join(text), encoding="utf-8")
    since = datetime.fromisoformat("2026-12-17T00:00:00+01:00")
    assert fehler.read_logs(logs, since) == Counter(
        {("notes", "x_failed:KeyError"): 1, ("notes", "TypeError"): 1}
    )


def test_audit_outcomes_and_suggestions(tmp_path: Path) -> None:
    audit = AuditLog(tmp_path / "a.sqlite3")
    for status in ["error"] * 4 + ["ok"] * 2:
        audit.record_tool_call(channel="api", model="m", tool="get_weather", risk="READ",
                               decision="ALLOW", status=status)  # fmt: skip
    for _ in range(5):
        audit.record_tool_call(channel="api", model="m", tool="delete_event", risk="IRREVERSIBLE",
                               decision="DENY", status="blocked")  # fmt: skip
    for _ in range(3):
        audit.record(channel="api", model="m", tokens=1, status="error")
    outcomes = audit.outcomes(datetime.now().astimezone() - timedelta(days=1))
    result = fehler.analyse(outcomes, Counter({("web", "ConnectError"): 2}), 1)
    assert result.calls == 11 and result.chat["error"] == 3
    text = "\n".join(fehler.suggestions(result))
    assert "get_weather: 4 von 6" in text
    assert "delete_event: 5-mal von der Policy blockiert" in text
    assert "3 Chat-Anfragen" in text and "ConnectError" in text
    shown = fehler.format_analysis(result, fehler.suggestions(result))
    assert "get_weather: error 4, ok 2" in shown


def test_quiet_system_reports_nothing_to_do() -> None:
    result = fehler.analyse([("list_notes", "ok", 20)], Counter(), 7)
    assert fehler.suggestions(result) == []
    assert "Keine Auffälligkeiten" in fehler.format_analysis(result, [])


def test_cli_analyse(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    from jarvis_core.cli.main import app

    monkeypatch.chdir(tmp_path)
    (tmp_path / "jarvis.toml").write_text('data_dir = "d"\n', encoding="utf-8")
    runner = CliRunner()
    assert runner.invoke(app, ["analyse"]).exit_code == 1  # noch kein Audit-Log
    AuditLog(tmp_path / "d" / "audit.sqlite3").record_tool_call(
        channel="api", model="m", tool="t", risk="READ", decision="ALLOW", status="ok"
    )
    done = runner.invoke(app, ["analyse", "--tage", "3"])
    assert done.exit_code == 0 and "1 Werkzeugaufrufe" in done.output
