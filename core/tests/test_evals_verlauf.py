"""M13.5: Messverlauf je Version (nur Zahlen, nie Inhalte)."""

from datetime import datetime
from pathlib import Path

import pytest

from jarvis_core.evals import Report, TaskSummary, verlauf
from jarvis_core.evals.checks import Observation, RunResult
from jarvis_core.evals.tasks import EvalTask


def report(passed_a: int, passed_b: int, model: str = "qwen", day: int = 1) -> Report:
    def summary(task_id: str, ok: int) -> TaskSummary:
        task = EvalTask(id=task_id, prompt="GEHEIME FRAGE")
        obs = Observation(answer="GEHEIME ANTWORT")
        results = [RunResult(i < ok, i < ok, True, True, obs) for i in range(3)]
        return TaskSummary(task, results)

    return Report(model, 3, datetime(2026, 12, day, 10, 0), 5.0, [summary("a", passed_a),
                                                                    summary("b", passed_b)])  # fmt: skip


def test_history_stores_only_numbers_and_shows_regressions(tmp_path: Path) -> None:
    path = tmp_path / "verlauf.jsonl"
    verlauf.append(path, verlauf.entry_from_report(report(3, 3), "0.1.0", "abc1234"))
    verlauf.append(path, verlauf.entry_from_report(report(3, 1, day=2), "0.1.1", "def5678"))
    verlauf.append(path, verlauf.entry_from_report(report(0, 0, "anderes", 3), "0.1.1", "def5678"))
    raw = path.read_text(encoding="utf-8")
    assert "GEHEIME" not in raw
    entries = verlauf.load(path)
    assert [e.bestanden for e in entries] == [6, 4, 0]
    assert verlauf.worse_tasks(entries[0], entries[1]) == ["b"]
    table = verlauf.format_history(entries)
    assert "-33.3 Pkt" in table and "def5678" in table
    # anderes Modell wird nicht mit dem ersten verglichen
    assert table.splitlines()[-1].split()[-2:] == ["-", "-"]


def test_load_skips_damaged_lines_and_missing_file(tmp_path: Path) -> None:
    path = tmp_path / "v.jsonl"
    assert verlauf.load(path) == []
    verlauf.append(path, verlauf.entry_from_report(report(3, 3), "0.1.0", "-"))
    with path.open("a", encoding="utf-8") as fh:
        fh.write("kaputt\n{}\n")
    assert len(verlauf.load(path)) == 1
    assert "Noch keine Messungen" in verlauf.format_history([])


def test_git_commit_falls_back_outside_a_repo(tmp_path: Path) -> None:
    assert verlauf.git_commit(tmp_path) == "-"


def test_cli_records_and_shows_history(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    from jarvis_core.cli import selfcare
    from jarvis_core.config import Settings

    settings = Settings(data_dir=tmp_path)
    path = selfcare.record_eval(settings, report(3, 3))
    assert path == tmp_path / "evals-verlauf.jsonl" and path.is_file()
    assert len(verlauf.load(path)) == 1
