"""M13.3: Backups mit Wiederherstellungstest (nur Attrappen im Temp-Ordner)."""

import sqlite3
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

import pytest

from jarvis_core.agent.backup_job import BackupJob
from jarvis_core.config.selfcare import BackupConfig
from jarvis_core.selfcare import backup

NOW = datetime(2026, 12, 6, 3, 0, 0)


def make_db(path: Path, text: str) -> None:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (x TEXT)")
    conn.execute("INSERT INTO t VALUES (?)", (text,))
    conn.commit()
    conn.close()


@pytest.fixture
def roots(tmp_path: Path) -> dict[str, Path]:
    home, data, config = tmp_path / "home", tmp_path / "data", tmp_path / "config"
    for folder in (home, data, config):
        folder.mkdir()
    make_db(home / "notizen.sqlite3", "Notiz eins")
    make_db(data / "audit.sqlite3", "x")
    (home / "journal").mkdir()
    (home / "journal" / "2026-12-05.md").write_text("Tag", encoding="utf-8")
    (home / "journal" / "api_token.txt").write_text("geheim", encoding="utf-8")
    (home / "screenshots").mkdir()
    (home / "screenshots" / "a.png").write_bytes(b"png")
    (data / "routinen.json").write_text("{}", encoding="utf-8")
    (config / "jarvis.toml").write_text(
        'model = "qwen"\nrequire_api_token = true\n'
        'notion_token = "abc123"\nenv = { SPOTIFY_CLIENT_ID = "id", X_SECRET = "zzz" }\n',
        encoding="utf-8",
    )
    return {"home": home, "data": data, "config": config}


def test_backup_contains_only_allowed_files_and_scrubs_secrets(
    roots: dict[str, Path], tmp_path: Path
) -> None:
    result = backup.create_backup(tmp_path / "out", roots, NOW)
    with zipfile.ZipFile(result.path) as archive:
        names = set(archive.namelist())
        toml = archive.read("config/jarvis.toml").decode()
    assert "home/journal/2026-12-05.md" in names
    assert "home/notizen.sqlite3" in names
    assert not any("screenshots" in n or "token" in n for n in names)
    assert "abc123" not in toml and "zzz" not in toml
    assert "require_api_token = true" in toml and 'SPOTIFY_CLIENT_ID = "id"' in toml


def test_restore_roundtrip_and_verify(roots: dict[str, Path], tmp_path: Path) -> None:
    result = backup.create_backup(tmp_path / "out", roots, NOW)
    assert backup.verify_backup(result.path) == backup.VerifyResult(True, result.files, [])
    fresh = {k: tmp_path / "neu" / k for k in roots}
    names = backup.restore_backup(result.path, fresh)
    assert "home/notizen.sqlite3" in names
    conn = sqlite3.connect(fresh["home"] / "notizen.sqlite3")
    assert conn.execute("SELECT x FROM t").fetchone() == ("Notiz eins",)
    conn.close()
    assert (fresh["home"] / "journal" / "2026-12-05.md").read_text(encoding="utf-8") == "Tag"


def test_restore_refuses_existing_unless_overwrite_and_keeps_old(
    roots: dict[str, Path], tmp_path: Path
) -> None:
    result = backup.create_backup(tmp_path / "out", roots, NOW)
    with pytest.raises(backup.BackupError, match="gibt es schon"):
        backup.restore_backup(result.path, roots)
    (roots["data"] / "routinen.json").write_text('{"neu": 1}', encoding="utf-8")
    backup.restore_backup(result.path, roots, overwrite=True)
    assert (roots["data"] / "routinen.json").read_text(encoding="utf-8") == "{}"
    old = roots["data"] / "routinen.json.vorher"
    assert old.read_text(encoding="utf-8") == '{"neu": 1}'


def _tamper(source: Path, target: Path, mutate: str) -> None:
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(target, "w") as dst:
        for item in src.infolist():
            data = src.read(item.filename)
            if mutate == "content" and item.filename == "data/routinen.json":
                data = b"[]"  # gleiche Länge, andere Prüfsumme
            dst.writestr(item.filename, data)
        if mutate == "evil":
            dst.writestr("home/../../evil.txt", b"x")
        if mutate == "extra":
            dst.writestr("home/unlisted.txt", b"x")


@pytest.mark.parametrize(("mutate", "message"), [
    ("content", "Prüfsumme"),
    ("extra", "nicht im Verzeichnis"),
])  # fmt: skip
def test_tampered_backup_is_rejected_and_nothing_changed(
    roots: dict[str, Path], tmp_path: Path, mutate: str, message: str
) -> None:
    good = backup.create_backup(tmp_path / "out", roots, NOW).path
    bad = tmp_path / "bad.zip"
    _tamper(good, bad, mutate)
    fresh = {k: tmp_path / "neu" / k for k in roots}
    with pytest.raises(backup.BackupError, match=message):
        backup.restore_backup(bad, fresh)
    assert not list((tmp_path / "neu").rglob("*.neu"))
    assert not backup.verify_backup(bad).ok


def test_path_traversal_in_manifest_is_rejected(roots: dict[str, Path], tmp_path: Path) -> None:
    import hashlib
    import json

    evil = tmp_path / "evil.zip"
    payload = b"x"
    manifest = {
        "version": backup.FORMAT_VERSION,
        "files": {"home/../evil.txt": {"sha256": hashlib.sha256(payload).hexdigest(), "size": 1}},
    }
    with zipfile.ZipFile(evil, "w") as archive:
        archive.writestr("home/../evil.txt", payload)
        archive.writestr(backup.MANIFEST, json.dumps(manifest))
    with pytest.raises(backup.BackupError, match="Unzulässiger Pfad"):
        backup.restore_backup(evil, roots)
    assert not (roots["home"].parent / "evil.txt").exists()


def test_rotation_and_latest_time(roots: dict[str, Path], tmp_path: Path) -> None:
    dest = tmp_path / "out"
    for day in range(4):
        backup.create_backup(dest, roots, NOW + timedelta(days=day))
    assert backup.latest_time(dest) == NOW + timedelta(days=3)
    assert len(backup.rotate(dest, 2)) == 2
    assert [p.name[14:22] for p in backup.list_backups(dest)] == ["20261209", "20261208"]


def test_corrupt_source_database_is_reported(roots: dict[str, Path], tmp_path: Path) -> None:
    (roots["home"] / "notizen.sqlite3").write_bytes(b"das ist keine datenbank" * 50)
    with pytest.raises(backup.BackupError):
        backup.create_backup(tmp_path / "out", roots, NOW)


def test_job_runs_when_due_notifies_once_on_failure(roots: dict[str, Path], tmp_path: Path) -> None:
    dest = tmp_path / "out"
    clock = [NOW]
    records: list[str] = []
    messages: list[str] = []
    job = BackupJob(
        BackupConfig(aktiv=True, intervall_stunden=24, behalten=2),
        dest, roots, records.append, messages.append, lambda: clock[0],
    )  # fmt: skip
    assert job.tick() is not None and records == ["ok"]
    clock[0] = NOW + timedelta(hours=5)
    assert job.tick() is None  # noch nicht fällig
    clock[0] = NOW + timedelta(hours=25)
    assert job.tick() is not None
    # Fehler: Quelle verschwindet -> eine Meldung, nicht mehrere am selben Tag
    broken = BackupJob(
        BackupConfig(aktiv=True), dest, {"home": tmp_path / "nix"}, records.append,
        messages.append, lambda: NOW + timedelta(days=9),
    )  # fmt: skip
    assert broken.tick() is None and broken.tick() is None
    assert records[-1] == "failed" and len(messages) == 1


def test_cli_backup_now_list_verify_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from typer.testing import CliRunner

    from jarvis_core.cli.main import app

    home = tmp_path / "heim"
    (home / ".jarvis").mkdir(parents=True)
    make_db(home / ".jarvis" / "notizen.sqlite3", "n")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.chdir(tmp_path)
    (tmp_path / "jarvis.toml").write_text('data_dir = "daten"\n', encoding="utf-8")
    runner = CliRunner()
    made = runner.invoke(app, ["backup", "jetzt"])
    assert made.exit_code == 0 and "Wiederherstellungstest bestanden" in made.output
    assert "1 Backups" in runner.invoke(app, ["backup", "liste"]).output
    assert runner.invoke(app, ["backup", "pruefen"]).exit_code == 0
    assert runner.invoke(app, ["backup", "wiederherstellen"]).exit_code == 1  # existiert schon
    done = runner.invoke(app, ["backup", "wiederherstellen", "--ueberschreiben"])
    assert done.exit_code == 0 and (home / ".jarvis" / "notizen.sqlite3.vorher").exists()
