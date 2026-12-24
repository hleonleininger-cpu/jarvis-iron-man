"""Backups (M13.3): ein Zip mit Prüfsummen für Gedächtnis, Notizen, Projekte, Journal und Co.

Gesichert wird nur, was in `ITEMS` steht, nie Schlüsselbund-Inhalte, Bildschirmfotos, Logs oder
Marker. In `jarvis.toml` werden Zeichenketten hinter Token-, Passwort-, Secret- und
API-Key-Namen geschwärzt. SQLite-Dateien werden über die SQLite-Sicherung kopiert (konsistent,
auch während JARVIS läuft). Wiederherstellen prüft vorab jede Prüfsumme, schreibt nur unter den
übergebenen Wurzeln und überschreibt nichts ohne ausdrückliche Erlaubnis.
"""

import contextlib
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import tomllib
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

NAME_PREFIX = "jarvis-backup-"
MANIFEST = "manifest.json"
FORMAT_VERSION = 1
MAX_TOTAL_BYTES = 8 * 1024**3  # Schutz vor Zip-Bomben beim Wiederherstellen
CHUNK = 1024 * 1024
OLD_SUFFIX = ".vorher"
NEW_SUFFIX = ".neu"

# Was gesichert wird: Wurzel -> Dateien oder Ordner darunter. "home" = ~/.jarvis, "data" = data_dir,
# "config" = Ordner von jarvis.toml.
ITEMS: dict[str, tuple[str, ...]] = {
    "home": (
        "gedaechtnis.sqlite3",
        "notizen.sqlite3",
        "projekte.sqlite3",
        "akademie.sqlite3",
        "kunden.sqlite3",
        "vinted.sqlite3",
        "journal",
        "entwuerfe",
        "berichte",
        "vinted",
        "ablaeufe",
        "scans",
        "waechter.json",
    ),
    "data": ("audit.sqlite3", "routinen.json", "heartbeat.json", "nachtschicht.json"),
    "config": ("jarvis.toml",),
}
_SECRET_NAME = re.compile(
    r"token|secret|passw|api[_-]?key|credential|private|(^|[_-])(key|pat|auth)($|[_-])",
    re.IGNORECASE,
)
REDACTED = "<entfernt>"


class BackupError(Exception):
    """Backup oder Wiederherstellung nicht möglich (deutsche Meldung)."""


@dataclass(frozen=True)
class BackupResult:
    path: Path
    files: int
    size: int


@dataclass(frozen=True)
class VerifyResult:
    ok: bool
    files: int
    problems: list[str]


def _secret_values(node: object, secret_key: bool = False) -> set[str]:
    """Alle Zeichenketten, die nach Zugangsdaten aussehen (Schlüsselname, auch in Listen)."""
    found: set[str] = set()
    if isinstance(node, str):
        if secret_key and node:
            found.add(node)
        # `--token=abc` und "--api-key", "abc" in Argumentlisten
        if "=" in node and _SECRET_NAME.search(node.split("=", 1)[0]) and node.split("=", 1)[1]:
            found.add(node.split("=", 1)[1])
    elif isinstance(node, dict):
        for key, value in node.items():  # pyright: ignore[reportUnknownVariableType]
            found |= _secret_values(value, secret_key or bool(_SECRET_NAME.search(str(key))))  # pyright: ignore[reportUnknownArgumentType]
    elif isinstance(node, list):
        items: list[object] = list(node)  # pyright: ignore[reportUnknownArgumentType]
        for index, item in enumerate(items):
            flag = (
                index > 0
                and isinstance(items[index - 1], str)
                and str(items[index - 1]).startswith("-")
                and bool(_SECRET_NAME.search(str(items[index - 1])))
            )
            found |= _secret_values(item, secret_key or flag)
    return found


def scrub_config(text: str) -> str:
    """Schwärzt Zugangsdaten in jarvis.toml: die Datei wird gelesen (TOML), jede Zeichenkette hinter
    einem geheim klingenden Namen (auch zitiert, mehrzeilig, in Listen und `env`) im Text ersetzt.
    Lässt sich das nicht sicher tun, wird die Datei nicht gesichert."""
    try:
        tree = tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise BackupError("jarvis.toml ist kein gültiges TOML; sie wird nicht gesichert.") from None
    secrets = sorted(_secret_values(tree), key=len, reverse=True)
    for value in secrets:
        text = text.replace(value, REDACTED)
    try:
        tomllib.loads(text)
    except tomllib.TOMLDecodeError:
        raise BackupError("Die Schwärzung von jarvis.toml ist nicht sicher möglich.") from None
    if any(value in text for value in secrets if value != REDACTED):
        raise BackupError("Zugangsdaten in jarvis.toml nicht sicher schwärzbar; nicht gesichert.")
    return text


def _sqlite_snapshot(source: Path, target: Path) -> None:
    src = sqlite3.connect(f"file:{source.as_posix()}?mode=ro", uri=True, timeout=10.0)
    try:
        dst = sqlite3.connect(target)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()


def _collect(roots: dict[str, Path]) -> list[tuple[str, Path]]:
    """(Name im Zip, Datei) für alles, was existiert. Keine Symlinks, keine geheimen Dateinamen."""
    found: list[tuple[str, Path]] = []
    for root, names in ITEMS.items():
        base = roots.get(root)
        if base is None:
            continue
        for item in names:
            path = base / item
            if path.is_symlink():
                continue
            if path.is_file():
                found.append((f"{root}/{item}", path))
            elif path.is_dir():
                for sub in sorted(path.rglob("*")):
                    if sub.is_file() and not sub.is_symlink() and not _SECRET_NAME.search(sub.name):
                        found.append((f"{root}/{item}/{sub.relative_to(path).as_posix()}", sub))
    return found


def _hash_file(path: Path) -> tuple[str, int]:
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while chunk := fh.read(CHUNK):
            digest.update(chunk)
            size += len(chunk)
    return digest.hexdigest(), size


def create_backup(dest: Path, roots: dict[str, Path], now: datetime) -> BackupResult:
    """Legt `dest/jarvis-backup-<Zeit>.zip` an. Schreibt erst in eine .tmp-Datei."""
    entries = _collect(roots)
    temp: Path | None = None
    if not entries:
        raise BackupError("Es gibt nichts zu sichern (keine Daten gefunden).")
    try:
        dest.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            dest.chmod(0o700)
        target = dest / f"{NAME_PREFIX}{now:%Y%m%d-%H%M%S}.zip"
        counter = 1
        while target.exists():
            counter += 1
            target = dest / f"{NAME_PREFIX}{now:%Y%m%d-%H%M%S}-{counter}.zip"
        handle, temp_name = tempfile.mkstemp(prefix=".jarvis-backup-", suffix=".tmp", dir=dest)
        temp = Path(temp_name)  # exklusiv angelegt, nur für den Besitzer lesbar (0600)
        manifest: dict[str, dict[str, object]] = {}
        with (
            tempfile.TemporaryDirectory(prefix="jarvis-backup-") as work,
            os.fdopen(handle, "wb") as raw_file,
            zipfile.ZipFile(raw_file, "w", zipfile.ZIP_DEFLATED) as archive,
        ):
            for index, (name, path) in enumerate(entries):
                staged = path
                if path.suffix == ".sqlite3":
                    staged = Path(work) / f"{index}.sqlite3"
                    _sqlite_snapshot(path, staged)
                elif name == "config/jarvis.toml":
                    staged = Path(work) / f"{index}.toml"
                    staged.write_text(
                        scrub_config(path.read_text(encoding="utf-8")), encoding="utf-8"
                    )
                digest, size = _hash_file(staged)
                archive.write(staged, name)
                manifest[name] = {"sha256": digest, "size": size}
            archive.writestr(
                MANIFEST,
                json.dumps(
                    {
                        "version": FORMAT_VERSION,
                        "created": now.isoformat(timespec="seconds"),
                        "files": manifest,
                    },
                    indent=1,
                ),
            )
        temp.replace(target)
    except (OSError, sqlite3.Error, UnicodeDecodeError) as exc:
        if temp is not None:
            with contextlib.suppress(OSError):
                temp.unlink(missing_ok=True)
        raise BackupError(f"Backup fehlgeschlagen ({type(exc).__name__}).") from None
    except BackupError:
        if temp is not None:
            with contextlib.suppress(OSError):
                temp.unlink(missing_ok=True)
        raise
    return BackupResult(target, len(manifest), target.stat().st_size)


def list_backups(dest: Path) -> list[Path]:
    """Backups im Ordner, neueste zuerst (der Name trägt die Zeit)."""
    if not dest.is_dir():
        return []
    return sorted(dest.glob(f"{NAME_PREFIX}*.zip"), key=lambda p: p.name, reverse=True)


def rotate(dest: Path, keep: int) -> list[Path]:
    """Löscht die ältesten Backups über `keep` hinaus; gibt die gelöschten zurück."""
    removed: list[Path] = []
    for old in list_backups(dest)[keep:]:
        with contextlib.suppress(OSError):
            old.unlink()
            removed.append(old)
    return removed


def latest_time(dest: Path) -> datetime | None:
    """Zeit des neuesten Backups (aus dem Dateinamen), None ohne Backup."""
    for path in list_backups(dest):
        match = re.fullmatch(rf"{NAME_PREFIX}(\d{{8}}-\d{{6}})(-\d+)?\.zip", path.name)
        if match:
            return datetime.strptime(match.group(1), "%Y%m%d-%H%M%S")  # noqa: DTZ007
    return None


def _read_manifest(archive: zipfile.ZipFile) -> dict[str, dict[str, object]]:
    try:
        raw: object = json.loads(archive.read(MANIFEST))
    except (KeyError, ValueError):
        raise BackupError("Das Backup hat kein gültiges Inhaltsverzeichnis.") from None
    if not isinstance(raw, dict):
        raise BackupError("Unbekanntes Backup-Format.")
    document: dict[str, object] = raw  # pyright: ignore[reportUnknownVariableType]
    files = document.get("files")
    if not isinstance(files, dict) or document.get("version") != FORMAT_VERSION:
        raise BackupError("Unbekanntes Backup-Format.")
    result: dict[str, dict[str, object]] = {}
    for name, info in files.items():  # pyright: ignore[reportUnknownVariableType]
        if not (isinstance(name, str) and isinstance(info, dict)):
            raise BackupError("Das Inhaltsverzeichnis ist beschädigt.")
        result[name] = info  # pyright: ignore[reportUnknownVariableType]
    return result


def _allowed_name(name: str) -> bool:
    """Nur Namen, die `ITEMS` vorsieht: genau die Datei oder etwas unter einem Ordner-Eintrag."""
    return any(
        name == f"{root}/{item}" or name.startswith(f"{root}/{item}/")
        for root, items in ITEMS.items()
        for item in items
    )


def _target_for(name: str, roots: dict[str, Path]) -> Path:
    """Zielpfad eines Zip-Eintrags; lehnt alles ab, was aus den Wurzeln oder aus `ITEMS` führt."""
    root, _, rel = name.partition("/")
    posix = PurePosixPath(rel)
    if (
        root not in roots
        or not rel
        or str(posix) != rel  # `//`, `/./` oder Schrägstrich am Ende: kein zweiter Weg zum Ziel
        or "\\" in rel
        or posix.is_absolute()
        or ".." in posix.parts
        or ":" in rel
        or "." in posix.parts
        or any(part != part.rstrip(". ") for part in posix.parts)  # Windows kürzt "a." zu "a"
        or not _allowed_name(name)
    ):
        raise BackupError(f"Unzulässiger Pfad im Backup: {name[:80]!r}")
    base = roots[root].resolve()
    target = (base / rel).resolve()
    if base != target and base not in target.parents:
        raise BackupError(f"Unzulässiger Pfad im Backup: {name[:80]!r}")
    return target


def restore_backup(
    archive_path: Path, roots: dict[str, Path], *, overwrite: bool = False
) -> list[str]:
    """Spielt ein Backup ein. Alles oder nichts: erst werden alle Dateien geprüft und neben das
    Ziel geschrieben (.neu), erst danach ersetzt. Vorhandenes geht nur mit `overwrite` und wandert
    dann nach <name>.vorher."""
    staged: list[tuple[str, Path, Path]] = []
    try:
        with zipfile.ZipFile(archive_path) as archive:
            manifest = _read_manifest(archive)
            members = {i.filename: i for i in archive.infolist()}
            if set(members) - set(manifest) - {MANIFEST}:
                raise BackupError("Das Backup enthält Dateien, die nicht im Verzeichnis stehen.")
            total = 0
            seen: set[str] = set()
            for name, info in manifest.items():
                size, digest = info.get("size"), info.get("sha256")
                if name not in members or not isinstance(size, int) or not isinstance(digest, str):
                    raise BackupError(f"Das Backup ist unvollständig ({name[:80]!r}).")
                total += size
                if total > MAX_TOTAL_BYTES or members[name].file_size != size:
                    raise BackupError("Das Backup ist größer als erwartet; abgebrochen.")
                target = _target_for(name, roots)
                key = os.path.normcase(str(target))  # Windows: A.md und a.md sind dieselbe Datei
                if sys.platform == "darwin":  # macOS auch, normcase ändert dort aber nichts
                    key = key.casefold()
                if key in seen:
                    raise BackupError(f"Das Backup nennt dieselbe Datei doppelt: {name[:80]!r}")
                seen.add(key)
                if target.exists() and not overwrite:
                    raise BackupError(
                        f"{target} gibt es schon. Mit --ueberschreiben wird die alte Datei "
                        f"nach {target.name}{OLD_SUFFIX} verschoben."
                    )
            for name, info in manifest.items():
                target = _target_for(name, roots)
                target.parent.mkdir(parents=True, exist_ok=True)
                temp = target.with_name(target.name + NEW_SUFFIX)
                staged.append((name, target, temp))
                digest = hashlib.sha256()
                written = 0
                temp.unlink(
                    missing_ok=True
                )  # ein alter oder untergeschobener Link wird nie verfolgt
                flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_NOFOLLOW", 0)
                with archive.open(name) as src, os.fdopen(os.open(temp, flags, 0o600), "wb") as dst:
                    while chunk := src.read(CHUNK):
                        written += len(chunk)
                        if written > int(str(info["size"])):
                            break
                        digest.update(chunk)
                        dst.write(chunk)
                if written != info["size"] or digest.hexdigest() != info["sha256"]:
                    raise BackupError(f"Prüfsumme stimmt nicht: {name[:80]!r}. Nichts geändert.")
        done: list[tuple[Path, Path | None]] = []
        try:
            for _, target, temp in staged:
                kept = _keep_old(target) if target.exists() else None
                done.append((target, kept))
                temp.replace(target)
        except OSError:
            for target, kept in reversed(done):  # alles zurück: nie halb wiederhergestellt
                with contextlib.suppress(OSError):
                    target.unlink(missing_ok=True)
                    if kept is not None:
                        os.replace(kept, target)
            raise
    except (zipfile.BadZipFile, OSError) as exc:
        raise BackupError(f"Wiederherstellung nicht möglich ({type(exc).__name__}).") from None
    finally:
        for _, _, temp in staged:
            with contextlib.suppress(OSError):
                temp.unlink(missing_ok=True)
    return [name for name, _, _ in staged]


def _keep_old(target: Path) -> Path:
    """Verschiebt Vorhandenes nach <name>.vorher (nie über ein älteres .vorher hinweg: dann
    <name>.vorher-2 usw.). Gibt den neuen Ort der Hauptdatei zurück; -wal/-shm gehen mit."""
    suffix, counter = OLD_SUFFIX, 1
    while any(
        (target.with_name(target.name + side + suffix)).exists() for side in ("", "-wal", "-shm")
    ):
        counter += 1
        suffix = f"{OLD_SUFFIX}-{counter}"
    for side in ("-wal", "-shm"):
        sidecar = target.with_name(target.name + side)
        if sidecar.exists():
            os.replace(sidecar, sidecar.with_name(sidecar.name + suffix))
    kept = target.with_name(target.name + suffix)
    os.replace(target, kept)
    return kept


def verify_backup(archive_path: Path) -> VerifyResult:
    """Wiederherstellungstest: spielt das Backup in einen Wegwerf-Ordner ein (mit dem echten
    Wiederherstellungs-Code) und prüft jede SQLite-Datei mit `integrity_check`."""
    problems: list[str] = []
    with tempfile.TemporaryDirectory(prefix="jarvis-restore-test-") as work:
        roots = {root: Path(work) / root for root in ITEMS}
        try:
            names = restore_backup(archive_path, roots)
        except BackupError as exc:
            return VerifyResult(False, 0, [str(exc)])
        for name in names:
            if not name.endswith(".sqlite3"):
                continue
            try:
                conn = sqlite3.connect(_target_for(name, roots))
                try:
                    verdict = conn.execute("PRAGMA integrity_check").fetchone()
                finally:
                    conn.close()
            except sqlite3.Error as exc:
                problems.append(f"{name}: {type(exc).__name__}")
                continue
            if not verdict or verdict[0] != "ok":
                problems.append(f"{name}: Datenbank beschädigt")
    return VerifyResult(not problems, len(names), problems)


def default_roots(data_dir: Path, config_dir: Path, home: Path | None = None) -> dict[str, Path]:
    """Wurzeln: ~/.jarvis (Werkzeug-Daten), data_dir (Audit, Zustand), Ordner der Config."""
    return {"home": home or Path.home() / ".jarvis", "data": data_dir, "config": config_dir}
