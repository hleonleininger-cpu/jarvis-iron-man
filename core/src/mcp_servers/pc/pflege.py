"""PC-Pflege (M17.4): Programme im Autostart und alte temporäre Dateien.

Autostart: nur zeigen und ein- oder ausschalten wie der Task-Manager (StartupApproved), nie einen
Eintrag löschen. Schalten geht nur für Masters eigene Einträge; Einträge für alle Benutzer brauchen
Administratorrechte, Schutzprogramme schaltet JARVIS nie ab. Am Mac wird nur gezeigt.
Temporäre Dateien: nur Dateien im Temp-Ordner, die seit 24 Stunden unverändert sind; Verweise
werden nicht verfolgt, Ordner bleiben stehen.
"""

import os
import sys
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Protocol

RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
APPROVED_KEY = r"Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved"
PROTECTED = (
    "securityhealth", "defender", "antivir", "avast", "avg", "norton", "mcafee", "kaspersky",
    "bitdefender", "eset", "malwarebytes", "sophos", "firewall",
)  # fmt: skip
TEMP_AGE_SECONDS = 24 * 3600.0


class Registry(Protocol):
    def read(self, hive: str, key: str) -> dict[str, object]: ...

    def write(self, key: str, name: str, data: bytes) -> None: ...


class WindowsRegistry:
    def read(self, hive: str, key: str) -> dict[str, object]:
        if sys.platform != "win32":
            return {}
        import winreg

        root = winreg.HKEY_CURRENT_USER if hive == "HKCU" else winreg.HKEY_LOCAL_MACHINE
        values: dict[str, object] = {}
        try:
            with winreg.OpenKey(root, key) as handle:
                for index in range(winreg.QueryInfoKey(handle)[1]):
                    name, value, _ = winreg.EnumValue(handle, index)
                    values[name] = value
        except OSError:
            return {}
        return values

    def write(self, key: str, name: str, data: bytes) -> None:
        if sys.platform != "win32":
            raise OSError("nur Windows")
        import winreg

        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, key) as handle:
            winreg.SetValueEx(handle, name, 0, winreg.REG_BINARY, data)


def startup_folder() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "LaunchAgents"
    appdata = os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")
    return Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Startup"


def _fail(message: str, reason: str = "invalid_input") -> dict[str, Any]:
    return {"ok": False, "fehler": message, "grund": reason}


def _enabled(state: object) -> bool:
    # Erstes Byte ungerade = im Task-Manager abgeschaltet.
    return not (isinstance(state, bytes) and state and state[0] % 2)


def _entries(registry: Registry, folder: Path) -> list[dict[str, Any]]:
    """Name, aktiv, und für eigene Einträge der Schlüssel, in dem der Schalter steht."""
    found: list[dict[str, Any]] = []
    for hive in ("HKCU", "HKLM"):
        states = registry.read(hive, APPROVED_KEY + r"\Run")
        for name in registry.read(hive, RUN_KEY):
            found.append(
                {
                    "name": name,
                    "aktiv": _enabled(states.get(name)),
                    "schalter": (APPROVED_KEY + r"\Run", name) if hive == "HKCU" else None,
                }
            )
    states = registry.read("HKCU", APPROVED_KEY + r"\StartupFolder")
    try:
        files = sorted(folder.iterdir())
    except OSError:
        files = []
    for file in files:
        if file.is_file() and file.name.lower() != "desktop.ini":
            found.append(
                {
                    "name": file.stem,
                    "aktiv": _enabled(states.get(file.name)),
                    "schalter": (APPROVED_KEY + r"\StartupFolder", file.name),
                }
            )
    return sorted(found, key=lambda e: str(e["name"]).lower())


def list_autostart_data(
    registry: Registry | None = None, folder: Path | None = None
) -> dict[str, Any]:
    entries = _entries(registry or WindowsRegistry(), folder or startup_folder())
    return {
        "ok": True,
        "programme": [{"name": e["name"], "aktiv": e["aktiv"]} for e in entries],
    }


def _switchable(name: str, registry: Registry, folder: Path) -> dict[str, Any]:
    if sys.platform == "darwin":
        return _fail("Autostart schalten geht am Mac nicht, nur ansehen.", "not_supported")
    wanted = name.strip().lower()
    hits = [e for e in _entries(registry, folder) if wanted and str(e["name"]).lower() == wanted]
    if not hits:
        return _fail("Kein Autostart-Programm mit diesem Namen.", "not_found")
    entry = hits[0]
    if any(word in wanted for word in PROTECTED):
        return _fail("Schutzprogramme schalte ich nie ab.", "forbidden")
    if entry["schalter"] is None:
        return _fail(
            "Dieser Eintrag gilt für alle Benutzer und braucht Administratorrechte.", "forbidden"
        )
    return {"ok": True, **entry}


def preview_set_autostart_data(
    name: str, ein: bool, registry: Registry | None = None, folder: Path | None = None
) -> dict[str, Any]:
    entry = _switchable(name, registry or WindowsRegistry(), folder or startup_folder())
    if not entry["ok"]:
        return entry
    what = "einschalten" if ein else "ausschalten"
    return {
        "ok": True,
        "vorschau": f"Autostart von {entry['name']} {what} (lässt sich zurückstellen).",
        "frage": "Ausführen?",
    }


def set_autostart_data(
    name: str, ein: bool, registry: Registry | None = None, folder: Path | None = None
) -> dict[str, Any]:
    registry = registry or WindowsRegistry()
    entry = _switchable(name, registry, folder or startup_folder())
    if not entry["ok"]:
        return entry
    key, value = entry["schalter"]
    try:
        registry.write(key, value, bytes([2 if ein else 3] + [0] * 11))
    except OSError:
        return _fail("Der Schalter ließ sich nicht schreiben.", "os_error")
    what = "eingeschaltet" if ein else "ausgeschaltet"
    return {"ok": True, "erledigt": f"Autostart von {entry['name']} ist {what}."}


def _old_files(folder: Path) -> Iterator[tuple[Path, int]]:
    limit = time.time() - TEMP_AGE_SECONDS
    for root, folders, files in os.walk(folder, followlinks=False):
        # Verweise und Junctions nie betreten: sie zeigen aus dem Temp-Ordner hinaus.
        folders[:] = [
            d
            for d in folders
            if not (
                os.path.islink(os.path.join(root, d)) or os.path.isjunction(os.path.join(root, d))
            )
        ]
        for name in files:
            path = Path(root) / name
            try:
                info = path.lstat()
            except OSError:
                continue
            if path.is_symlink() or info.st_mtime > limit:
                continue
            if sys.platform != "win32" and info.st_uid != os.getuid():
                continue
            yield path, info.st_size


def _temp_folder(folder: Path | None) -> Path | None:
    chosen = (folder or Path(tempfile.gettempdir())).resolve()
    home = Path.home().resolve()
    if chosen == Path(chosen.anchor) or chosen == home or chosen in home.parents:
        return None
    return chosen


def preview_clean_temp_data(folder: Path | None = None) -> dict[str, Any]:
    temp = _temp_folder(folder)
    if temp is None:
        return _fail("Das ist kein Temp-Ordner.", "forbidden")
    found = list(_old_files(temp))
    if not found:
        return _fail("Es gibt keine alten temporären Dateien.", "not_found")
    size = sum(s for _, s in found) / 1024**2
    return {
        "ok": True,
        "vorschau": (
            f"{len(found)} temporäre Dateien löschen, die seit einem Tag unverändert sind "
            f"(etwa {size:.0f} MB). Das lässt sich nicht rückgängig machen."
        ),
        "frage": "Löschen?",
    }


def clean_temp_data(folder: Path | None = None) -> dict[str, Any]:
    temp = _temp_folder(folder)
    if temp is None:
        return _fail("Das ist kein Temp-Ordner.", "forbidden")
    deleted, freed = 0, 0
    for path, size in list(_old_files(temp)):
        try:
            path.unlink()
        except OSError:
            continue  # gerade benutzt
        deleted += 1
        freed += size
    return {
        "ok": True,
        "geloescht": deleted,
        "erledigt": f"{deleted} temporäre Dateien gelöscht, etwa {freed / 1024**2:.0f} MB frei.",
    }
