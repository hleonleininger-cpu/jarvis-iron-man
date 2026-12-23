"""Wiederaufbau auf einem neuen PC (M13.4): ein Befehl nach dem Klonen und `uv sync`.

Schritte: Backup einspielen (bringt jarvis.toml und alle Daten), sonst Vorlage kopieren; fehlende
Ollama-Modelle laden; auflisten, welche Zugangsdaten noch in den Schlüsselbund müssen. Zugangsdaten
sind nie im Backup und werden hier nie gelesen oder gesetzt, nur ihr Zustand ("gesetzt" oder nicht)
wird abgefragt. Software wird nicht installiert; das Skript `scripts/wiederaufbau.*` prüft nur, was
fehlt, und nennt den Befehl dafür.
"""

import re
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from jarvis_core.selfcare import backup

MODEL_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,79}")


@dataclass(frozen=True)
class Step:
    name: str
    ok: bool
    detail: str


def newest_backup(source: Path) -> Path | None:
    """`source` ist eine Backup-Datei oder ein Ordner mit Backups (dann das neueste)."""
    if source.is_file():
        return source
    found = backup.list_backups(source)
    return found[0] if found else None


def rebuild(
    *,
    source: Path | None,
    roots: dict[str, Path],
    config_file: Path,
    example: Path,
    wanted_models: Callable[[], list[str]],
    installed_models: Callable[[], list[str] | None],
    pull: Callable[[str], bool],
    secret_state: Callable[[str], str],
    secret_names: list[str],
    overwrite: bool = False,
    dry_run: bool = False,
) -> list[Step]:
    """Führt die Schritte aus. `wanted_models` wird erst nach dem Einspielen gelesen (dann gilt
    die Konfiguration aus dem Backup). `dry_run`: nur prüfen und anzeigen, nichts ändern."""
    steps: list[Step] = []
    restored = False
    archive = newest_backup(source) if source is not None else None
    if archive is None:
        steps.append(
            Step("Backup", False, "keins angegeben oder gefunden (`--backup <Datei|Ordner>`)")
        )
    elif dry_run:
        check = backup.verify_backup(archive)
        detail = f"{archive.name}: " + (
            f"in Ordnung ({check.files} Dateien)" if check.ok else "; ".join(check.problems)
        )
        steps.append(Step("Backup prüfen", check.ok, detail))
    else:
        try:
            names = backup.restore_backup(archive, roots, overwrite=overwrite)
            restored = True
            steps.append(
                Step("Backup einspielen", True, f"{len(names)} Dateien aus {archive.name}")
            )
        except backup.BackupError as exc:
            steps.append(Step("Backup einspielen", False, str(exc)))
    if not config_file.exists() and not restored:
        if dry_run:
            steps.append(Step("jarvis.toml", True, "würde aus der Vorlage angelegt"))
        elif example.is_file():
            config_file.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(example, config_file)
            steps.append(Step("jarvis.toml", True, "aus der Vorlage angelegt, bitte anpassen"))
        else:
            steps.append(Step("jarvis.toml", False, f"Vorlage fehlt: {example}"))
    steps += _model_steps(wanted_models(), installed_models(), pull, dry_run)
    for name in secret_names:
        state = secret_state(name)
        steps.append(
            Step(
                f"Zugangsdaten {name}",
                state == "gesetzt",
                state
                + (
                    "" if state == "gesetzt" else f" -> `jarvis secrets set {name}` (falls genutzt)"
                ),
            )  # fmt: skip
        )
    return steps


def _model_steps(
    wanted: list[str], installed: list[str] | None, pull: Callable[[str], bool], dry_run: bool
) -> list[Step]:
    if not wanted:
        return [
            Step("Modelle", True, "keine in jarvis.toml genannt (`jarvis doctor` empfiehlt eins)")
        ]
    if installed is None:
        return [Step("Modelle", False, "Ollama läuft nicht: starten, dann den Befehl wiederholen")]
    steps: list[Step] = []
    for model in dict.fromkeys(wanted):
        if not MODEL_NAME.fullmatch(model):
            steps.append(Step(f"Modell {model[:40]}", False, "ungültiger Name, übersprungen"))
        elif any(model in {n, n.removesuffix(":latest")} for n in installed):
            steps.append(Step(f"Modell {model}", True, "vorhanden"))
        elif dry_run:
            steps.append(Step(f"Modell {model}", False, "fehlt, würde mit `ollama pull` geladen"))
        else:
            loaded = pull(model)
            steps.append(
                Step(f"Modell {model}", loaded, "geladen" if loaded else "Laden fehlgeschlagen")
            )
    return steps
