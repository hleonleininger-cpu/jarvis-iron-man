"""M13.4: Wiederaufbau mit einem Befehl (Attrappen für Ollama und Schlüsselbund)."""

import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from jarvis_core.selfcare import backup, wiederaufbau

NOW = datetime(2026, 12, 6, 3, 0, 0)


def roots_in(base: Path) -> dict[str, Path]:
    return {k: base / k for k in ("home", "data", "config")}


@pytest.fixture
def backup_file(tmp_path: Path) -> Path:
    old = roots_in(tmp_path / "alt")
    for folder in old.values():
        folder.mkdir(parents=True)
    conn = sqlite3.connect(old["home"] / "notizen.sqlite3")
    conn.execute("CREATE TABLE t (x)")
    conn.commit()
    conn.close()
    (old["config"] / "jarvis.toml").write_text('model = "qwen3.5:4b"\n', encoding="utf-8")
    return backup.create_backup(tmp_path / "usb", old, NOW).path


def run(
    tmp_path: Path,
    source: Path | None,
    *,
    dry_run: bool = False,
    wanted: list[str] | None = None,
    installed: list[str] | None = ["nomic-embed-text:latest"],  # noqa: B006
) -> tuple[list[wiederaufbau.Step], list[str]]:
    pulled: list[str] = []

    def pull(model: str) -> bool:
        pulled.append(model)
        return True

    models = ["qwen3.5:4b", "nomic-embed-text"] if wanted is None else wanted
    steps = wiederaufbau.rebuild(
        source=source,
        roots=roots_in(tmp_path / "neu"),
        config_file=tmp_path / "neu" / "config" / "jarvis.toml",
        example=tmp_path / "vorlage.toml",
        wanted_models=lambda: models,
        installed_models=lambda: installed,
        pull=pull,
        secret_state=lambda n: "gesetzt" if n == "notion" else "nicht gesetzt",
        secret_names=["notion", "mail"],
        dry_run=dry_run,
    )
    return steps, pulled


def test_full_rebuild_from_folder_restores_pulls_and_lists_secrets(
    tmp_path: Path, backup_file: Path
) -> None:
    steps, pulled = run(tmp_path, backup_file.parent)  # Ordner: das neueste Backup
    by = {s.name: s for s in steps}
    assert by["Backup einspielen"].ok
    assert (tmp_path / "neu" / "home" / "notizen.sqlite3").is_file()
    assert (tmp_path / "neu" / "config" / "jarvis.toml").is_file()
    assert pulled == ["qwen3.5:4b"]  # das Embedding-Modell ist schon da
    assert by["Modell nomic-embed-text"].detail == "vorhanden"
    assert by["Zugangsdaten notion"].ok and not by["Zugangsdaten mail"].ok
    assert "jarvis secrets set mail" in by["Zugangsdaten mail"].detail


def test_dry_run_changes_nothing(tmp_path: Path, backup_file: Path) -> None:
    steps, pulled = run(tmp_path, backup_file, dry_run=True)
    assert not (tmp_path / "neu").exists()
    assert pulled == []
    assert any(s.name == "Backup prüfen" and s.ok for s in steps)
    assert any("würde" in s.detail for s in steps)


def test_without_backup_copies_example_and_reports_missing_ollama(tmp_path: Path) -> None:
    (tmp_path / "vorlage.toml").write_text("# Vorlage\n", encoding="utf-8")
    steps, _ = run(tmp_path, None, installed=None)
    by = {s.name: s for s in steps}
    assert not by["Backup"].ok
    assert by["jarvis.toml"].ok and (tmp_path / "neu" / "config" / "jarvis.toml").is_file()
    assert not by["Modelle"].ok and "Ollama läuft nicht" in by["Modelle"].detail


def test_existing_files_are_not_overwritten_and_bad_model_names_skipped(
    tmp_path: Path, backup_file: Path
) -> None:
    (tmp_path / "neu" / "config").mkdir(parents=True)
    (tmp_path / "neu" / "config" / "jarvis.toml").write_text("meine eigene", encoding="utf-8")
    steps, pulled = run(tmp_path, backup_file, wanted=["x; rm -rf /"])
    by = {s.name: s for s in steps}
    assert not by["Backup einspielen"].ok and "gibt es schon" in by["Backup einspielen"].detail
    assert (tmp_path / "neu" / "config" / "jarvis.toml").read_text(
        encoding="utf-8"
    ) == "meine eigene"
    assert pulled == []
    assert any("ungültiger Name" in s.detail for s in steps)


def test_cli_dry_run_end_to_end(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from typer.testing import CliRunner

    from jarvis_core.cli.main import app

    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path / "heim"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "heim"))
    (tmp_path / "jarvis.toml").write_text('ollama_base_url = "http://127.0.0.1:1/v1"\n',
                                          encoding="utf-8")  # fmt: skip
    result = CliRunner().invoke(app, ["wiederaufbau", "--pruefen", "--ohne-modelle"])
    assert result.exit_code == 0, result.output
    assert "Zugangsdaten notion" in result.output and "ntn_" not in result.output
    assert not (tmp_path / "heim").exists()
