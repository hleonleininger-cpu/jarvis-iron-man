"""Eigene Geräte (ADR-047, ADR-050): je Gerät ein Token, am PC nur als Hash, einzeln widerrufbar,
Rechte einzeln, Vorgabe keine.

`geraete.json` ändern nur die Befehle `jarvis geraete` am PC, der Server liest sie bei jeder
Prüfung frisch: ein Widerruf wirkt sofort. "Zuletzt gesehen" schreibt der Server in eine eigene
Datei, damit er nie einen Widerruf mit altem Stand überschreibt.
"""

import contextlib
import hashlib
import hmac
import json
import os
import re
import secrets
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, cast

# aktionen: Ziel für Aktionen am Mac; kamerabild: Foto an den PC; ton: Sprachaufnahme zum PC;
# pc_anzeige: HUD und Spotify am PC zeigen (für den Knoten `pcnode`); abgleich: Notizen,
# Gedächtnis und Projekte des PC lesen und ergänzen (Reisemodus, ADR-058); startmusik: das feste
# Startlied ohne Rückfrage auslösen (ADR-026, nur für den Mac gedacht).
RIGHTS = ("aktionen", "kamerabild", "ton", "pc_anzeige", "abgleich", "startmusik")
NAME_PATTERN = re.compile(r"[a-z0-9][a-z0-9_-]{0,31}")
SEEN_EVERY_SECONDS = 60.0
_NO_HASH = "0" * 64  # Vergleich auch bei unbekannter Kennung, damit die Zeit nichts verrät


@dataclass(frozen=True)
class Device:
    kennung: str
    name: str
    rechte: frozenset[str]
    angelegt: float
    gesehen: float | None = None


class DeviceRegistry:
    def __init__(self, data_dir: Path, clock: Callable[[], float] = time.time) -> None:
        self._path = data_dir / "geraete.json"
        self._seen_path = data_dir / "geraete-gesehen.json"
        self._clock = clock

    # ------------------------------------------------------------------ Lesen
    def _load(self) -> dict[str, dict[str, Any]]:
        """Kennung -> Eintrag. Unlesbares oder Unvollständiges zählt nicht: dann kommt niemand
        hinein."""
        try:
            raw: Any = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}
        if not isinstance(raw, dict):
            return {}
        entries: dict[str, dict[str, Any]] = {}
        for kennung, entry in cast("dict[str, Any]", raw).items():
            with contextlib.suppress(KeyError, TypeError, ValueError):
                entries[kennung] = {
                    "name": str(entry["name"]),
                    "hash": str(entry["hash"]),
                    "rechte": [str(r) for r in entry["rechte"] if r in RIGHTS],
                    "angelegt": float(entry["angelegt"]),
                }
        return entries

    def _last_seen(self) -> dict[str, float]:
        try:
            raw: Any = json.loads(self._seen_path.read_text(encoding="utf-8"))
            return {str(k): float(v) for k, v in raw.items()}
        except (OSError, ValueError, TypeError, AttributeError):
            return {}

    def _device(self, kennung: str, entry: dict[str, Any], seen: float | None = None) -> Device:
        return Device(
            kennung, entry["name"], frozenset(entry["rechte"]), entry["angelegt"], seen
        )  # fmt: skip

    def devices(self) -> list[Device]:
        seen = self._last_seen()
        return [self._device(k, e, seen.get(k)) for k, e in self._load().items()]

    def check(self, token: str) -> Device | None:
        kennung, _, secret = token.partition(".")
        entry = self._load().get(kennung)
        expected = entry["hash"] if entry else _NO_HASH
        matches = hmac.compare_digest(_hash(secret).encode(), expected.encode())
        return self._device(kennung, entry) if entry and secret and matches else None

    def seen(self, device: Device) -> None:
        """Höchstens einmal je Minute schreiben; misslingt es, ändert das nichts am Zugang."""
        now = self._clock()
        seen = self._last_seen()
        if now - seen.get(device.kennung, 0.0) < SEEN_EVERY_SECONDS:
            return
        known = self._load()
        seen = {k: v for k, v in seen.items() if k in known}
        seen[device.kennung] = now
        with contextlib.suppress(OSError):
            _write(self._seen_path, seen)

    # ------------------------------------------------------------------ Ändern (nur am PC)
    def create(self, name: str) -> str:
        if not NAME_PATTERN.fullmatch(name):
            raise ValueError("Name: Kleinbuchstaben, Ziffern, - und _, höchstens 32 Zeichen.")
        entries = self._load()
        if _find(entries, name) is not None:
            raise ValueError(f"Das Gerät '{name}' gibt es schon (erneuern oder widerrufen).")
        kennung = secrets.token_hex(6)
        secret = secrets.token_urlsafe(32)
        entries[kennung] = {
            "name": name, "hash": _hash(secret), "rechte": [], "angelegt": self._clock(),
        }  # fmt: skip
        _write(self._path, entries)
        return f"{kennung}.{secret}"

    def renew(self, name: str) -> str:
        entries = self._load()
        kennung = self._require(entries, name)
        secret = secrets.token_urlsafe(32)
        entries[kennung]["hash"] = _hash(secret)
        _write(self._path, entries)
        return f"{kennung}.{secret}"

    def revoke(self, name: str) -> bool:
        entries = self._load()
        kennung = _find(entries, name)
        if kennung is None:
            return False
        del entries[kennung]
        _write(self._path, entries)
        return True

    def set_right(self, name: str, right: str, on: bool) -> None:
        if right not in RIGHTS:
            raise ValueError(f"Unbekanntes Recht '{right}'. Möglich: {', '.join(RIGHTS)}.")
        entries = self._load()
        kennung = self._require(entries, name)
        current: list[str] = entries[kennung]["rechte"]
        rights = [r for r in current if r != right] + ([right] if on else [])
        entries[kennung]["rechte"] = sorted(rights)
        _write(self._path, entries)

    def _require(self, entries: dict[str, dict[str, Any]], name: str) -> str:
        kennung = _find(entries, name)
        if kennung is None:
            raise ValueError(f"Kein Gerät '{name}'.")
        return kennung


def _find(entries: dict[str, dict[str, Any]], name: str) -> str | None:
    return next((k for k, e in entries.items() if e["name"] == name), None)


def _hash(secret: str) -> str:
    """Reicht ohne Salz und Streckung: das Geheimnis sind 256 Bit Zufall."""
    return hashlib.sha256(secret.encode()).hexdigest()


def _write(path: Path, data: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.unlink(missing_ok=True)
    handle = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(data, out)
        out.flush()
        os.fsync(out.fileno())
    temp.replace(path)
