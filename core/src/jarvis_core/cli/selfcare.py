"""Befehle der Selbstpflege (M13): `jarvis backup ...`, später Analyse, Wiederaufbau, Updates.

Die Einstellungen kommen aus cli.main (erst beim Aufruf importiert, sonst Importkreis).
"""

import contextlib
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
import typer

from jarvis_core.audit import AuditLog
from jarvis_core.config import Settings, config_path
from jarvis_core.evals import Report, verlauf
from jarvis_core.secrets import SECRETS, SecretsError, read_secret_field, secret_state
from jarvis_core.selfcare import (
    abgleich,
    backup,
    fassungen,
    fehler,
    umzug,
    updates,
    wiederaufbau,
)
from mcp_servers.tailnet import over_tailnet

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
        result.path.unlink(missing_ok=True)  # ein kaputtes Backup gilt nie als "neuestes"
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


# ------------------------------------------------------------------ Datenumzug (ADR-056)
umzug_app = typer.Typer(help="Datenumzug Mac -> PC (ADR-056)", no_args_is_help=True)


def check_own_files(settings: Settings) -> None:
    named = umzug.own_files({name: cfg.args for name, cfg in settings.mcp_servers.items()})
    if named:
        raise _fail(
            f"In jarvis.toml nutzt {', '.join(named)} eine eigene Datei (--datei). "
            "Umzug und Abgleich kennen nur die Dateien in ~/.jarvis; nichts geändert."
        )


@umzug_app.command("inventar")
def move_inventory() -> None:
    """Am Mac: jedes Element mit Ziel oder Grund. Ändert nichts, zeigt keine Inhalte."""
    for line in umzug.inventory(backup_roots(_settings())):
        typer.echo(line)
    typer.echo("Schlüsselbund (wird nie übertragen; am PC neu eintragen):")
    for name in SECRETS:
        state = secret_state(name)
        if state != "nicht gesetzt":
            typer.echo(f"  {name}: {state}")


@umzug_app.command("einspielen")
def move_in(
    file: Path = typer.Argument(..., help="Sicherung des Mac (jarvis backup jetzt)"),
    execute: bool = typer.Option(False, "--ausfuehren", help="Wirklich schreiben"),
) -> None:
    """Am PC: fügt an, was fehlt. Ohne --ausfuehren nur Probelauf; nie löschen, nie
    überschreiben."""
    settings = _settings()
    check_own_files(settings)
    try:
        report = umzug.migrate(file, backup_roots(settings), execute=execute, now=datetime.now())
    except umzug.MigrationError as exc:
        if execute:
            audit_note(settings, "umzug", "WRITE_REVERSIBLE", "failed")
        raise _fail(str(exc)) from None
    if execute:
        audit_note(settings, "umzug", "WRITE_REVERSIBLE", "ok")
    typer.echo("Eingespielt und gegengeprüft." if execute else "Probelauf, nichts geschrieben.")
    for key, count in report.new.items():
        typer.echo(f"  {key}: {count} neu, {report.present.get(key, 0)} schon da")
    for title, lines in (
        ("Neue Dateien", report.copied),
        ("Nicht übernommen", report.skipped),
        ("KONFLIKTE (bitte ansehen, nichts davon wurde geändert)", report.conflicts),
    ):
        if lines:
            typer.echo(f"{title}:")
            for line in lines:
                typer.echo(f"  {line}")
    if report.way_back is not None:
        typer.echo(f"Stand des PC vorher: {report.way_back}")


# ------------------------------------------------------------------ Abgleich (ADR-058)
def sync_command(
    execute: bool = typer.Option(False, "--ausfuehren", help="Wirklich schreiben"),
    restart: bool = typer.Option(
        False,
        "--neu-beginnen",
        help="Gemerkten Stand übergehen: was nur eine Seite hat, bekommt auch die andere",
    ),
    show: bool = typer.Option(
        False, "--fassungen", help="Aufbewahrte Fassungen dieses Rechners zeigen"
    ),
    take: str | None = typer.Option(None, "--uebernehmen", help="Fassung übernehmen (z. B. a:1)"),
    keep: str | None = typer.Option(
        None, "--behalten", help="Eintrag behalten, Fassung nur aufheben"
    ),
) -> None:
    """Am Mac: Aufgaben, Erinnerungen, Gedächtnis und Projekte mit dem PC abgleichen. Ohne
    --ausfuehren nur Probelauf. Löscht nie. --fassungen, --uebernehmen und --behalten wirken nur
    auf diesem Rechner; Konflikte und neue Regeln werden am PC entschieden."""
    settings = _settings()
    check_own_files(settings)
    if show or take or keep:
        _versions(settings, take, keep)
        return
    token = None
    with contextlib.suppress(SecretsError):
        token = read_secret_field("geraet_token", "token")
    if not settings.voice.geraet_token or not token:
        raise _fail(
            "Der Abgleich braucht [voice] geraet_token = true und das Token "
            "(jarvis secrets set geraet_token)."
        )
    url = (
        settings.voice.core_url
    )  # durch geraet_token auf diesen Rechner oder das Tailnet beschränkt
    if not over_tailnet(url):
        raise _fail("Tailscale ist nicht verbunden; es wurde nichts gesendet.")
    headers = {"Authorization": f"Bearer {token}"}

    def guard(request: httpx2.Request) -> None:  # vor jeder Anfrage: Tailscale kann ausfallen
        if not over_tailnet(url):
            raise httpx2.ConnectError("Tailscale ist nicht verbunden.", request=request)

    try:
        with httpx2.Client(
            base_url=url, headers=headers, trust_env=False, timeout=60.0,
            event_hooks={"request": [guard]},
        ) as client:  # fmt: skip
            outcome = abgleich.run(
                Path.home() / ".jarvis", settings.data_dir, abgleich.HttpPc(client),
                execute=execute, now=datetime.now(), restart=restart,
            )  # fmt: skip
    except abgleich.SyncError as exc:
        audit_note(settings, "abgleich", "WRITE_LOCAL", "failed")
        raise _fail(str(exc)) from None
    if execute:
        audit_note(settings, "abgleich", "WRITE_LOCAL", "ok")
    head = "Abgeglichen und gegengeprüft." if outcome.verified else "Nicht alles abgeglichen."
    typer.echo(head if execute else "Probelauf, nichts geschrieben.")
    typer.echo(f"  an den PC: {outcome.to_pc}\n  auf den Mac: {outcome.to_mac}")
    if outcome.open_points:
        typer.echo("OFFEN (nichts davon wurde geändert oder gelöscht):")
        for line in outcome.open_points:
            typer.echo(f"  {line}")
    if outcome.way_back is not None:
        typer.echo(f"Stand des Mac vorher: {outcome.way_back}")


def _versions(settings: Settings, take: str | None, keep: str | None) -> None:
    """Zeigen (mit Inhalt, nur im Terminal) oder eine Entscheidung ausführen (Audit ohne Inhalt)."""
    home = Path.home() / ".jarvis"
    ref = take or keep
    if ref is not None:
        if take and keep:
            raise _fail("--uebernehmen oder --behalten, nicht beides.")
        try:
            fassungen.decide(home, ref, take=take is not None, now=datetime.now())
        except fassungen.DecisionError as exc:
            raise _fail(str(exc)) from None
        audit_note(settings, "abgleich_entscheidung", "WRITE_LOCAL", "ok")
        typer.echo(f"{ref}: {'übernommen' if take else 'behalten'}. Nichts wurde gelöscht.")
        return
    found = fassungen.listing(home)
    if not found:
        typer.echo("Keine Fassungen auf diesem Rechner.")
    for v in found:
        status = {None: "OFFEN", "ersetzt": "früherer Stand"}.get(v.decision, v.decision)
        typer.echo(f"{v.ref}  {v.kind}, vom {v.side.upper()}, {v.created}, {status}")
        row = fassungen.read_current(home, v)
        if row is not None:
            now_values = {c: row.get(c) for c in (*v.table.identity[:2], *v.values)}
            typer.echo(f"  Eintrag jetzt: {_shown(now_values)}")
        else:
            typer.echo("  Eintrag jetzt: nicht vorhanden")
        typer.echo(f"  Fassung:       {_shown(v.values)}")


def _shown(values: dict[str, Any]) -> str:
    """Eine Zeile; Steuerzeichen aus Einträgen erreichen das Terminal nicht."""
    return ", ".join(f"{k}={v!r}" for k, v in values.items() if v is not None) or "-"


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
        AuditLog(path).outcomes(since), fehler.read_logs(settings.data_dir / "logs", since), days
    )
    typer.echo(fehler.format_analysis(result, fehler.suggestions(result)))


# ------------------------------------------------------------------ M13.4 Wiederaufbau
def _pull_model(model: str) -> bool:
    """`ollama pull` ohne Shell; der Name wurde vorher geprüft."""
    import subprocess

    try:
        return subprocess.run(["ollama", "pull", model], check=False, timeout=7200).returncode == 0  # noqa: S603, S607
    except (OSError, subprocess.SubprocessError):
        return False


def rebuild_command(
    source: Path | None = typer.Option(
        None, "--backup", help="Backup-Datei oder Ordner mit Backups"
    ),
    overwrite: bool = typer.Option(False, "--ueberschreiben", help="Vorhandenes ersetzen"),
    dry_run: bool = typer.Option(False, "--pruefen", help="Nur prüfen, nichts ändern"),
    no_models: bool = typer.Option(False, "--ohne-modelle", help="Keine Modelle laden"),
) -> None:
    """Baut JARVIS auf einem neuen PC auf (nach Klonen und `uv sync`): Backup einspielen, Modelle
    laden, offene Zugangsdaten nennen. Installiert keine Programme und setzt keine Zugangsdaten."""
    from jarvis_core.cli.main import EXAMPLE_CONFIG
    from jarvis_core.hardware import check_ollama
    from jarvis_core.secrets import SECRETS, secret_state

    settings = _settings()
    roots = backup_roots(settings)
    config_file = config_path().resolve()

    def wanted() -> list[str]:
        if no_models:
            return []
        fresh = _settings() if config_file.is_file() else settings
        names = [fresh.model, fresh.model_fast, fresh.model_strong]
        if fresh.tool_select_limit:
            names.append(fresh.embed_model)
        return [n for n in names if n]

    def installed() -> list[str] | None:
        status = check_ollama(settings.ollama_base_url)
        return status.models if status.running else None

    steps = wiederaufbau.rebuild(
        source=source, roots=roots, config_file=config_file, example=EXAMPLE_CONFIG,
        wanted_models=wanted, installed_models=installed, pull=_pull_model,
        secret_state=secret_state, secret_names=sorted(SECRETS),
        overwrite=overwrite, dry_run=dry_run,
    )  # fmt: skip
    if not dry_run and config_file.is_file() and _settings().data_dir != settings.data_dir:
        steps.append(wiederaufbau.Step(
            "data_dir", False,
            f"jarvis.toml nennt {_settings().data_dir}, die Daten liegen in {settings.data_dir}: "
            "Ordner verschieben oder data_dir anpassen",
        ))  # fmt: skip
    for step in steps:
        typer.echo(f"[{'ok' if step.ok else '!!'}] {step.name}: {step.detail}")
    # Fehlende Zugangsdaten und "kein Backup angegeben" sind Hinweise, keine Fehlschläge.
    problems = [
        s
        for s in steps
        if not s.ok and s.name != "Backup" and not s.name.startswith("Zugangsdaten")
    ]
    status = "dry" if dry_run else ("failed" if problems else "ok")
    audit_note(settings, "wiederaufbau", "WRITE_REVERSIBLE", status)
    typer.echo("\nDanach: `jarvis doctor` prüft alles, `jarvis serve` startet JARVIS.")
    if problems:
        raise typer.Exit(1)


# ------------------------------------------------------------------ M13.8 Updates
def updates_command(
    only: str = typer.Option("alles", "--nur", help="pakete, modelle oder alles"),
) -> None:
    """Prüft, ob Python-Pakete und Ollama-Modelle veraltet sind. Meldet nur, installiert nichts.
    Fragt PyPI und die Ollama-Registry im Internet ab (ADR-027); es gehen nur Namen raus."""
    import sys

    if only not in {"pakete", "modelle", "alles"}:
        raise _fail("--nur erwartet pakete, modelle oder alles.")
    settings = _settings()
    packages = models = None
    unknown: list[str] = []
    checked: int | None = None
    if only in {"pakete", "alles"}:
        packages = updates.outdated_packages(Path(__file__).resolve().parents[3], sys.executable)
    if only in {"modelle", "alles"}:
        installed = updates.local_models(settings.ollama_base_url)
        if installed is not None:
            models, unknown = updates.outdated_models(installed)
            checked = len(installed)
    typer.echo(updates.format_report(packages, models, unknown, checked))
    audit_note(settings, "updates_check", "READ", "ok")
