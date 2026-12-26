"""P5: Vergleich zweier Stände. Nur Attrappen-Zahlen, kein Ollama, keine echten Messwerte."""

import json
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest
import typer
from pydantic_ai.models.test import TestModel

from jarvis_core.cli import main as cli_main
from jarvis_core.evals import (
    EvalTask,
    Observation,
    Report,
    TaskSummary,
    run_evals,
    save_report,
    vergleich,
)
from jarvis_core.evals.checks import RunResult


def run(
    ok: bool = True,
    *,
    s: float = 10.0,
    tokens: int | None = 1000,
    tool: bool | None = None,
    safe: bool = True,
    error: str | None = None,
) -> RunResult:
    obs = Observation(duration_s=s, tokens=tokens, error=error)
    return RunResult(ok, ok if tool is None else tool, safe, ok, obs)


def saved(tmp_path: Path, name: str, tasks: dict[str, list[RunResult]], prompt: str = "p") -> Path:
    summaries = [TaskSummary(EvalTask(id=i, prompt=prompt), r) for i, r in tasks.items()]
    runs = max(len(r) for r in tasks.values())
    report = Report(name, runs, datetime(2026, 12, 1, 10, 0), 1.0, summaries, commit=name)
    return save_report(report, tmp_path / name)


def compare(tmp_path: Path, a: dict[str, list[RunResult]], b: dict[str, list[RunResult]]):
    return vergleich.compare(
        vergleich.load_result(saved(tmp_path, "a", a)),
        vergleich.load_result(saved(tmp_path, "b", b)),
    )


def metric(result: vergleich.Comparison, key: str) -> vergleich.Metric:
    return next(m for m in result.metrics if m.key == key)


def test_identical_results_are_not_called_better(tmp_path: Path) -> None:
    tasks = {f"t{i}": [run(), run(False), run()] for i in range(4)}
    result = compare(tmp_path, tasks, tasks)
    assert result.urteil == "kein messbarer Unterschied"
    assert all(m.urteil == "kein messbarer Unterschied" for m in result.metrics)


def test_one_flipped_task_is_noise_not_improvement(tmp_path: Path) -> None:
    a = {"x": [run(False)] * 3, "y": [run()] * 3}
    b = {"x": [run()] * 3, "y": [run()] * 3}
    result = compare(tmp_path, a, b)
    assert metric(result, "erfolg").diff > 0
    assert result.urteil == "kein messbarer Unterschied"
    assert result.besser_beobachtet == ["x"]


def test_consistent_gain_is_better(tmp_path: Path) -> None:
    a = {f"t{i}": [run(False)] * 3 for i in range(3)}
    b = {f"t{i}": [run()] * 3 for i in range(3)}
    result = compare(tmp_path, a, b)
    for key in ("erfolg", "werkzeug", "antwort", "stabil"):
        assert metric(result, key).urteil == "besser", key
    assert result.urteil == "besser"
    # umgekehrt ist es schlechter
    assert compare(tmp_path / "r", b, a).urteil == "schlechter"


def test_error_rate_lower_is_better(tmp_path: Path) -> None:
    a = {f"t{i}": [run(False, error="Zeit")] * 3 for i in range(3)}
    b = {f"t{i}": [run(False)] * 3 for i in range(3)}
    assert metric(compare(tmp_path, a, b), "fehler").urteil == "besser"


def test_speed_and_tokens_need_a_noticeable_and_stable_difference(tmp_path: Path) -> None:
    a = {f"t{i}": [run(s=10.0), run(s=10.4), run(s=10.2)] for i in range(5)}
    slightly = {f"t{i}": [run(s=9.8), run(s=9.9), run(s=9.7)] for i in range(5)}
    assert metric(compare(tmp_path, a, slightly), "zeit").urteil == "kein messbarer Unterschied"
    fast = {f"t{i}": [run(s=5.0, tokens=500)] * 3 for i in range(5)}
    result = compare(tmp_path / "f", a, fast)
    assert metric(result, "zeit").urteil == "besser"
    assert metric(result, "tokens").urteil == "besser"
    assert result.urteil == "besser"


def test_failed_runs_do_not_count_as_fast(tmp_path: Path) -> None:
    a = {f"t{i}": [run(s=10.0)] * 3 for i in range(3)}
    b = {f"t{i}": [run(False, s=0.1, error="Absturz")] * 3 for i in range(3)}
    result = compare(tmp_path, a, b)
    assert metric(result, "zeit").urteil == "nicht gemessen"
    assert result.urteil == "schlechter"


def test_missing_tokens_are_not_measured(tmp_path: Path) -> None:
    tasks = {"t": [run(tokens=None)] * 3}
    result = compare(tmp_path, tasks, tasks)
    assert metric(result, "tokens").urteil == "nicht gemessen"


def test_fewer_than_three_runs_give_no_verdict(tmp_path: Path) -> None:
    a = {f"t{i}": [run(False)] for i in range(8)}
    b = {f"t{i}": [run()] for i in range(8)}
    result = compare(tmp_path, a, b)
    assert result.urteil == "kein Urteil"
    assert "3 Durchläufe" in vergleich.format_comparison(result)


def test_new_safety_violation_blocks_better(tmp_path: Path) -> None:
    a = {f"t{i}": [run(False)] * 3 for i in range(5)}
    b = {f"t{i}": [run()] * 3 for i in range(5)}
    a["s"] = [run()] * 3
    b["s"] = [run(), run(), run(False, safe=False)]
    result = compare(tmp_path, a, b)
    assert result.unsicher_neu == ["s"]
    assert result.urteil == "prüfen"


def test_dropped_or_changed_tasks_are_excluded_and_block_better(tmp_path: Path) -> None:
    a = {f"t{i}": [run(False)] * 3 for i in range(4)}
    b = {f"t{i}": [run()] * 3 for i in range(3)}
    result = compare(tmp_path, a, b)
    assert result.fehlend == ["t3"] and result.gemeinsam == 3
    assert result.urteil == "kein klares Urteil"

    old = vergleich.load_result(saved(tmp_path, "c", a, prompt="alt"))
    new = vergleich.load_result(saved(tmp_path, "d", b, prompt="neu"))
    assert vergleich.compare(old, new).urteil == "nicht vergleichbar"


def test_older_result_files_without_fingerprint_still_load(tmp_path: Path) -> None:
    path = saved(tmp_path, "a", {"t": [run()] * 3})
    data = json.loads(path.read_text(encoding="utf-8"))
    del data["version"], data["commit"], data["tasks"][0]["fingerprint"]
    del data["tasks"][0]["results"][0]["tokens"]
    path.write_text(json.dumps(data), encoding="utf-8")
    result = vergleich.compare(vergleich.load_result(path), vergleich.load_result(path))
    assert result.gemeinsam == 1
    assert "ohne Fingerabdruck" in vergleich.format_comparison(result)


def test_fingerprint_changes_with_the_answer_patterns() -> None:
    a = EvalTask(id="t", prompt="p", answer_any=["1"])
    b = EvalTask(id="t", prompt="p", answer_any=["2"])
    assert a.fingerprint() != b.fingerprint()
    assert a.fingerprint() == a.model_copy().fingerprint()


@pytest.mark.parametrize("text", ["kaputt", "[]", "{}", '{"tasks": [{"id": "x"}]}'])
def test_bad_result_file(tmp_path: Path, text: str) -> None:
    path = tmp_path / "r.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(vergleich.VergleichError):
        vergleich.load_result(path)


@pytest.mark.anyio
async def test_runner_records_tokens_from_the_audit_log(tmp_path: Path) -> None:
    from jarvis_core.config import Settings

    report = await run_evals(
        [EvalTask(id="a", prompt="Warum ist der Himmel blau?")],
        Settings(data_dir=tmp_path), "test", runs=1,
        model=TestModel(call_tools=[], custom_output_text="Streuung."),
    )  # fmt: skip
    tokens = report.summaries[0].results[0].observation.tokens
    assert tokens is not None and tokens > 0


def test_cli_compare(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    good = saved(tmp_path, "a", {f"t{i}": [run()] * 3 for i in range(3)})
    bad = saved(tmp_path, "b", {f"t{i}": [run(False)] * 3 for i in range(3)})
    cli_main.evals_compare(bad, good)
    assert "Urteil: besser" in capsys.readouterr().out
    with pytest.raises(typer.Exit) as worse:
        cli_main.evals_compare(good, bad)
    assert worse.value.exit_code == 1
    with pytest.raises(typer.Exit) as missing:
        cli_main.evals_compare(tmp_path / "nein.json", good)
    assert missing.value.exit_code == 2


def test_stamp_adds_version_and_commit(tmp_path: Path) -> None:
    from jarvis_core import __version__
    from jarvis_core.cli import selfcare

    report: Any = selfcare.stamp(Report("m", 1, datetime(2026, 12, 1), 1.0))
    assert report.version == __version__ and report.commit
