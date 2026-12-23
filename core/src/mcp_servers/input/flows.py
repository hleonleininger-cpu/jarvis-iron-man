"""Vorgemachte Abläufe (M4.14): eine lesbare JSON-Datei je Ablauf in `~/.jarvis/ablaeufe/`.

Ein Ablauf gehört zu genau einem Fenster (Teil seines Titels) und hat höchstens 10 Schritte wie
`run_steps`. Getippter Text steht NIE in der Datei: ein Schritt `tippen` ohne `text` ist ein
Platzhalter "[Text]", den JARVIS bei der Wiedergabe erfragt. Löschen kann Master die Dateien
selbst; JARVIS legt nur an und benennt um, überschreibt nie.
"""

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ValidationError

DEFAULT_FOLDER = Path.home() / ".jarvis" / "ablaeufe"
MAX_NAME = 40
_NAME = re.compile(r"[^\w -]+")


class FlowError(Exception):
    """Ablauf fehlt, ist kaputt oder der Name ist ungültig (deutsche Meldung)."""


class Flow(BaseModel):
    name: str
    fenster: str
    erstellt: str
    schritte: list[dict[str, Any]]

    @property
    def placeholders(self) -> int:
        return sum(1 for s in self.schritte if s.get("aktion") == "tippen" and not s.get("text"))


def clean_name(name: str) -> str:
    """Dateiname aus einem gesprochenen Namen: Buchstaben, Ziffern, Leerzeichen, Bindestrich."""
    cleaned = " ".join(_NAME.sub("", name).split())[:MAX_NAME].strip()
    if not cleaned:
        raise FlowError("Der Name ist leer oder besteht nur aus Sonderzeichen.")
    return cleaned


def default_name(now: datetime) -> str:
    return f"Ablauf {now:%Y-%m-%d %H-%M}"


def _path(folder: Path, name: str) -> Path:
    return folder / f"{clean_name(name)}.json"


def save(folder: Path, flow: Flow) -> Path:
    """Legt den Ablauf an; gibt es den Namen schon, wird " 2", " 3" ... angehängt."""
    folder.mkdir(parents=True, exist_ok=True)
    base = clean_name(flow.name)
    path, counter = folder / f"{base}.json", 1
    while path.exists():
        counter += 1
        path = folder / f"{base} {counter}.json"
    flow = flow.model_copy(update={"name": path.stem})
    path.write_text(json.dumps(flow.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load(folder: Path, name: str) -> Flow:
    """Ablauf nach Namen (Groß-/Kleinschreibung egal); leerer Name = der neueste."""
    files = sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not files:
        raise FlowError("Es gibt noch keine vorgemachten Abläufe.")
    if name.strip():
        wanted = clean_name(name).casefold()
        files = [p for p in files if p.stem.casefold() == wanted]
        if not files:
            raise FlowError(f"Kein Ablauf mit dem Namen '{name[:MAX_NAME]}'.")
    try:
        return Flow.model_validate_json(files[0].read_text(encoding="utf-8"))
    except (OSError, ValidationError):
        raise FlowError("Die Ablauf-Datei ist kaputt.") from None


def listing(folder: Path) -> list[Flow]:
    flows: list[Flow] = []
    for path in sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
        try:
            flows.append(Flow.model_validate_json(path.read_text(encoding="utf-8")))
        except (OSError, ValidationError):
            continue
    return flows


def rename(folder: Path, old: str, new: str) -> str:
    source = _path(folder, old)
    target = _path(folder, new)
    if not source.exists():
        raise FlowError(f"Kein Ablauf mit dem Namen '{old[:MAX_NAME]}'.")
    if target.exists():
        raise FlowError(f"Es gibt schon einen Ablauf '{target.stem}'.")
    flow = load(folder, old).model_copy(update={"name": target.stem})
    target.write_text(json.dumps(flow.model_dump(), ensure_ascii=False, indent=2), encoding="utf-8")
    source.unlink()
    return target.stem
