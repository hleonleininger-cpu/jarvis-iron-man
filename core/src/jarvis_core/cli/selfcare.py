"""Befehle der Selbstpflege (M13): `jarvis backup ...`, später Analyse, Wiederaufbau, Updates.

Die Einstellungen kommen aus cli.main (erst beim Aufruf importiert, sonst Importkreis).
"""

import contextlib
from datetime import datetime, timedelta
from pathlib import Path

import typer

from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings, config_path
from jarvis_core.evals import Report, verlauf
from jarvis_core.selfcare import backup, fehler

backup_app = typer.Typer(help="Backups (M13.3)", no_args_is_help=True)


def _settings() -> Settings:
    from jarvis_core.cli.main import _settings as load  # pyright: ignore[reportPrivateUsage]

    return load()


def audit_note(settings: Settings, tool: str, risk: str, status: str) -> None:
    """Eintrag ins Audit-Log: Name, Klasse, Ergebnis, nie Inhalte. Fehler dabei sind harmlos."""
    with contextlib.suppress(Exception):
        AuditLog(settings.audit_db_path).record_tool_call(
            channel="cli", model="-", tool=tool, risk=risk, decision="ALLOW", status=status
        )


def backup_dest(settings: Settings) -> Path:
    return settings.backup.ordner or settings.data_dir / "backups"


def backup_roots(settings: Settings) -> dict[str, Path]:
    return backup.default_roots(settings.data_dir, config_path().resolve().parent)


def _fail(message: str) -> typer.Exit:
    typer.echo(f"Fehler: {message}", err=True)
    return typer.Exit(1)


@backup_app.command("jetzt")
def backup_now() -> None:
    """Legt sofort ein Backup an und prüft es per Wiederherstellungstest."""
    settings = _settings()
    dest = backup_dest(settings)
    try:
        result = backup.create_backup(dest, backup_roots(settings), datetime.now())
        check = backup.verify_backup(result.path)
    except backup.BackupError as exc:
        audit_note(settings, "backup", "WRITE_LOCAL", "failed")
        raise _fail(str(exc)) from None
    if not check.ok:
        audit_note(settings, "backup", "WRITE_LOCAL", "failed")
        raise _fail("Wiederherstellungstest fehlgeschlagen: " + "; ".join(check.problems))
    removed = backup.rotate(dest, settings.backup.behalten)
    audit_note(settings, "backup", "WRITE_LOCAL", "ok")
    typer.echo(
        f"Backup angelegt: {result.path} ({result.files} Dateien, {result.size // 1024} KB), "
        f"Wiederherstellungstest bestanden. Alte Backups gelöscht: {len(removed)}."
    )


@backup_app.command("liste")
def backup_list() -> None:
    """Zeigt die vorhandenen Backups, das neueste zuerst."""
    dest = backup_dest(_settings())
    found = backup.list_backups(dest)
    for path in found:
        typer.echo(f"{path.name}  {path.stat().st_size // 1024} KB")
    typer.echo(f"{len(found)} Backups in {dest}")


def _pick(settings: Settings, file: Path | None) -> Path:
    if file is not None:
        return file
    found = backup.list_backups(backup_dest(settings))
    if not found:
        raise _fail(f"Kein Backup in {backup_dest(settings)}.")
    return found[0]


@backup_app.command("pruefen")
def backup_verify(
    file: Path | None = typer.Argument(None, help="Backup-Datei (Standard: das neueste)"),
) -> None:
    """Wiederherstellungstest: spielt das Backup in einen Wegwerf-Ordner ein und prüft es."""
    result = backup.verify_backup(_pick(_settings(), file))
    if not result.ok:
        raise _fail("Backup fehlerhaft: " + "; ".join(result.problems))
    typer.echo(f"Backup in Ordnung ({result.files} Dateien eingespielt und geprüft).")


@backup_app.command("wiederherstellen")
def backup_restore(
    file: Path | None = typer.Argument(None, help="Backup-Datei (Standard: das neueste)"),
    overwrite: bool = typer.Option(
        False, "--ueberschreiben", help="Vorhandenes nach <name>.vorher verschieben"
    ),
) -> None:
    """Spielt ein Backup an die ursprünglichen Orte ein. JARVIS vorher beenden (`jarvis stop`)."""
    settings = _settings()
    path = _pick(settings, file)
    try:
        restored = backup.restore_backup(path, backup_roots(settings), overwrite=overwrite)
    except backup.BackupError as exc:
        audit_note(settings, "backup_restore", "WRITE_REVERSIBLE", "failed")
        raise _fail(str(exc)) from None
    audit_note(settings, "backup_restore", "WRITE_REVERSIBLE", "ok")
    typer.echo(f"{len(restored)} Dateien wiederhergestellt aus {path.name}.")


# ------------------------------------------------------------------ M13.5 Messsystem
def history_path(settings: Settings) -> Path:
    return settings.data_dir / "evals-verlauf.jsonl"


def record_eval(settings: Settings, report: Report) -> Path:
    """Hängt den Lauf an den Verlauf an (nur Zahlen) und gibt die Datei zurück."""
    from jarvis_core import __version__

    path = history_path(settings)
    verlauf.append(path, verlauf.entry_from_report(report, __version__, verlauf.git_commit(
        Path(__file__).resolve().parents[3]
    )))  # fmt: skip
    return path


def evals_history() -> None:
    """Zeigt den Verlauf der Messungen je Version und Modell (Änderung zum vorigen Lauf)."""
    typer.echo(verlauf.format_history(verlauf.load(history_path(_settings()))))


# ------------------------------------------------------------------ M13.6 Fehlerauswertung
def analyse_command(
    days: int = typer.Option(7, "--tage", min=1, max=365, help="Zeitraum in Tagen"),
) -> None:
    """Wertet Audit- und Server-Logs aus (nur Zahlen und Fehlerarten), schlägt Besserung vor."""
    settings = _settings()
    path = settings.audit_db_path
    if not path.is_file():
        raise _fail(f"Kein Audit-Log unter {path.resolve()}.")
    since = datetime.now().astimezone() - timedelta(days=days)
    result = fehler.analyse(
        AuditLog(path).outcomes(since), fehler.read_logs(settings.data_dir / "logs"), days
    )
    typer.echo(fehler.format_analysis(result, fehler.suggestions(result)))
