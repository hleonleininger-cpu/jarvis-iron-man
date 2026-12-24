"""M13.3: Backups mit Wiederherstellungstest (nur Attrappen im Temp-Ordner)."""

import asyncio
import re
import sqlite3
import threading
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


def test_every_database_of_the_servers_is_backed_up() -> None:
    """Eine neue Ablage unter ~/.jarvis, die im Backup fehlt, fällt hier auf."""
    sources = (Path(__file__).parents[1] / "src" / "mcp_servers").rglob("*.py")
    found = {
        name
        for path in sources
        for name in re.findall(
            r'Path\.home\(\) / "\.jarvis" / "(\w+\.sqlite3)"', path.read_text(encoding="utf-8")
        )
    }
    assert {"notizen.sqlite3", "akademie.sqlite3"} <= found
    assert found <= set(backup.ITEMS["home"])


def test_what_master_made_himself_is_backed_up(roots: dict[str, Path], tmp_path: Path) -> None:
    for folder in ("vinted", "ablaeufe", "scans", "faehigkeiten"):
        (roots["home"] / folder).mkdir()
        (roots["home"] / folder / "eins.txt").write_text("x", encoding="utf-8")
    result = backup.create_backup(tmp_path / "out", roots, NOW)
    with zipfile.ZipFile(result.path) as archive:
        names = set(archive.namelist())
    assert {f"home/{f}/eins.txt" for f in ("vinted", "ablaeufe", "scans")} <= names
    assert "home/faehigkeiten/eins.txt" not in names  # Programmcode samt Freigabe: nie einspielen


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


# ------------------------------------------------------------- Funde der Sicherheitsprüfung
def _forge(path: Path, files: dict[str, bytes]) -> Path:
    import hashlib
    import json

    manifest = {
        n: {"sha256": hashlib.sha256(b).hexdigest(), "size": len(b)} for n, b in files.items()
    }
    with zipfile.ZipFile(path, "w") as archive:
        for name, data in files.items():
            archive.writestr(name, data)
        archive.writestr(
            backup.MANIFEST, json.dumps({"version": backup.FORMAT_VERSION, "files": manifest})
        )
    return path


@pytest.mark.parametrize("name", [
    "config/src/jarvis_core/__init__.py",  # nicht in ITEMS
    "home/andere.txt",
    "home/journal//a.md",
    "home/journal/./a.md",
    "home/journal/a.md.",
    "home/journal/a .",
])  # fmt: skip
def test_forged_names_outside_items_or_unnormalised_are_rejected(
    roots: dict[str, Path], tmp_path: Path, name: str
) -> None:
    forged = _forge(tmp_path / "f.zip", {name: b"x"})
    with pytest.raises(backup.BackupError, match="Unzulässiger Pfad"):
        backup.restore_backup(forged, roots, overwrite=True)


def test_duplicate_targets_are_rejected(roots: dict[str, Path], tmp_path: Path) -> None:
    forged = _forge(tmp_path / "f.zip", {"home/journal/a.md": b"1", "home/journal/A.md": b"2"})
    import sys

    if sys.platform not in ("win32", "darwin"):  # dort sind beide dieselbe Datei
        backup.restore_backup(forged, {**roots, "home": tmp_path / "x"})
    else:
        with pytest.raises(backup.BackupError, match="doppelt"):
            backup.restore_backup(forged, roots)


def test_symlink_at_temp_name_is_not_followed(roots: dict[str, Path], tmp_path: Path) -> None:
    outside = tmp_path / "aussen.txt"
    outside.write_text("unberührt", encoding="utf-8")
    link = roots["data"] / "routinen.json.neu"
    try:
        link.symlink_to(outside)
    except OSError:
        pytest.skip("Symlinks nicht erlaubt")
    good = backup.create_backup(tmp_path / "out", roots, NOW).path
    backup.restore_backup(good, roots, overwrite=True)
    assert outside.read_text(encoding="utf-8") == "unberührt"


def test_second_overwrite_keeps_first_vorher(roots: dict[str, Path], tmp_path: Path) -> None:
    good = backup.create_backup(tmp_path / "out", roots, NOW).path
    target = roots["data"] / "routinen.json"
    target.write_text("ORIGINAL", encoding="utf-8")
    backup.restore_backup(good, roots, overwrite=True)
    backup.restore_backup(good, roots, overwrite=True)
    kept = {p.read_text(encoding="utf-8") for p in roots["data"].glob("routinen.json.vorher*")}
    assert "ORIGINAL" in kept


def test_failed_restore_rolls_back_everything(
    roots: dict[str, Path], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    good = backup.create_backup(tmp_path / "out", roots, NOW).path
    (roots["data"] / "routinen.json").write_text("ALT", encoding="utf-8")
    real = Path.replace
    calls: list[int] = []

    def flaky(self: Path, target: str | Path) -> Path:
        calls.append(1)
        if len(calls) == 3:
            raise PermissionError("gesperrt")
        return real(self, target)

    monkeypatch.setattr(Path, "replace", flaky)
    with pytest.raises(backup.BackupError):
        backup.restore_backup(good, roots, overwrite=True)
    monkeypatch.undo()
    assert (roots["data"] / "routinen.json").read_text(encoding="utf-8") == "ALT"
    assert (roots["home"] / "notizen.sqlite3").is_file()


def test_scrub_covers_multiline_quoted_keys_arrays_and_env() -> None:
    text = (
        'api_token = """geheim1"""\n"notion_token" = "geheim2"\n'
        'name = "ok"\n'
        '[mcp_servers.x]\ncommand = "python"\nargs = ["--api-key", "geheim3", "--token=geheim4"]\n'
        'env = { GH_PAT = "geheim5", OPENAI_KEY = "geheim6", CLIENT_ID = "offen" }\n'
        '[mcp_servers.x.tools]\nt = "READ"\n'
    )
    out = backup.scrub_config(text)
    assert not any(f"geheim{i}" in out for i in range(1, 7))
    assert 'name = "ok"' in out and "offen" in out
    import tomllib

    assert tomllib.loads(out)["name"] == "ok"


def test_unparseable_config_is_not_backed_up(roots: dict[str, Path], tmp_path: Path) -> None:
    (roots["config"] / "jarvis.toml").write_text("das ist [ kein toml", encoding="utf-8")
    with pytest.raises(backup.BackupError, match="kein gültiges TOML"):
        backup.create_backup(tmp_path / "out", roots, NOW)
    assert not list((tmp_path / "out").glob("*"))  # auch keine Reste


def test_failed_check_removes_the_new_backup(roots: dict[str, Path], tmp_path: Path) -> None:
    dest = tmp_path / "out"
    job = BackupJob(
        BackupConfig(aktiv=True), dest, roots, lambda s: None, lambda m: None, lambda: NOW
    )
    import jarvis_core.agent.backup_job as module

    original = module.backup.verify_backup
    module.backup.verify_backup = lambda _p: backup.VerifyResult(False, 0, ["kaputt"])  # type: ignore[assignment]
    try:
        assert job.tick() is None
    finally:
        module.backup.verify_backup = original  # type: ignore[assignment]
    assert backup.list_backups(dest) == []


@pytest.mark.anyio
async def test_the_failure_is_announced_in_the_main_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Die Zuhörer hängen an der Ereignisschleife; aus dem Backup-Thread weckt sie nichts."""
    heard: list[threading.Thread] = []
    done = asyncio.Event()

    def announce(_text: str) -> None:
        heard.append(threading.current_thread())
        done.set()

    def broken(*_args: object) -> None:
        raise backup.BackupError("Platte voll.")

    monkeypatch.setattr(backup, "create_backup", broken)
    job = BackupJob(BackupConfig(aktiv=True), tmp_path, {}, lambda _s: None, announce)
    task = asyncio.create_task(job.run())
    try:
        await asyncio.wait_for(done.wait(), 5)
    finally:
        task.cancel()
    assert heard == [threading.main_thread()]
