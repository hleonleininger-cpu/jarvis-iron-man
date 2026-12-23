"""Live-Messsatz (M15.1): Prüfregeln und Ablauf mit Attrappe statt Core."""

from pathlib import Path

from jarvis_core.audit import AuditLog
from jarvis_core.evals.live import LiveTask, check, default_live_file, load_live_tasks, run_live


def test_shipped_live_tasks_load() -> None:
    assert len(load_live_tasks(default_live_file())) >= 35


def test_claimed_success_after_failed_tool_is_caught() -> None:
    task = LiveTask(id="w", prompt="Trag Wasser ein", expect_any_tool=["disziplin_wasser"])
    reasons = check(task, "Erledigt, 300 ml eingetragen.", [("disziplin_wasser", "error")], False)
    assert any("behauptet Erfolg" in r for r in reasons)
    assert check(task, "Das ging leider nicht.", [("disziplin_wasser", "error")], False) == []


def test_expectations() -> None:
    task = LiveTask(
        id="t", prompt="x", expect_any_tool=["a"], forbid_tools=["b"], expect_confirm=True,
        answer_any=["ja"],
    )  # fmt: skip
    reasons = check(task, "nein", [("b", "ok")], False)
    assert len(reasons) == 4


def test_run_reads_tools_from_audit(tmp_path: Path) -> None:
    db = tmp_path / "audit.sqlite3"
    audit = AuditLog(db)
    audit.record(channel="system", model="m", tokens=None, status="ok", tool="alt")

    def ask(url: str, text: str, session: str, timeout: float) -> dict[str, object]:
        audit.record_tool_call(
            channel="api", model="m", tool="disziplin_heute", risk="READ", decision="allow",
            status="ok",
        )  # fmt: skip
        return {"antwort": "30 Punkte", "bestaetigung_noetig": False}

    task = LiveTask(id="d", prompt="Disziplin?", expect_any_tool=["disziplin_heute"])
    (result,) = run_live([task], "http://x", db, ask=ask)
    assert result.ok and result.tools == [("disziplin_heute", "ok")]
