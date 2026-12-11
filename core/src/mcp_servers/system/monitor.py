"""Systemwerte und Warnungen (M4.9, M4.10). Nur lesend, nur psutil, kein Netz.

Wird vom MCP-Server `system` (Werkzeug für das Modell) und vom Core genutzt (HUD-Kachel,
Volldiagnose), damit es genau eine Stelle für Schwellen und Warntexte gibt. Fehlt ein Wert
(Windows liefert oft keine Temperatur, ein PC hat keinen Akku), steht dort None und nie ein
geschätzter Wert.
"""

from dataclasses import dataclass
from typing import Any

import psutil

GB = 1024**3

# Schwellen für Warnungen (M4.10). Bewusst vorsichtig: lieber eine Warnung zu spät als ständig.
DISK_FREE_PERCENT = 10.0  # weniger frei als das ...
DISK_FREE_GB = 5.0  # ... UND weniger als das: große Platten mit 8 % frei sind noch kein Notfall
RAM_PERCENT = 90.0
BATTERY_PERCENT = 15.0  # nur, wenn das Netzteil nicht steckt
CPU_TEMP_C = 90.0

MAX_DISKS = 8
# Dateisysteme, die keine echten Datenträger sind (Linux/macOS); Windows meldet nur Laufwerke.
_SKIP_FS = {"squashfs", "tmpfs", "devtmpfs", "overlay", "iso9660", "udf", "autofs"}


@dataclass(frozen=True)
class SystemWarning:
    kind: str  # "speicher", "ram", "akku", "temperatur"
    text: str
    subject: str = ""  # Laufwerk bei "speicher": je Laufwerk eine eigene Warnung

    @property
    def key(self) -> str:
        return f"{self.kind}:{self.subject}"


def _disks() -> list[dict[str, Any]]:
    disks: list[dict[str, Any]] = []
    for part in psutil.disk_partitions(all=False):
        options = set(part.opts.split(","))
        if part.fstype.casefold() in _SKIP_FS or "cdrom" in options or "ro" in options:
            continue
        try:
            usage = psutil.disk_usage(part.mountpoint)
        except OSError:  # Kartenleser ohne Karte, gesperrtes Laufwerk
            continue
        if usage.total <= 0:
            continue
        disks.append(
            {
                "laufwerk": part.mountpoint,
                "gesamt_gb": round(usage.total / GB, 1),
                "frei_gb": round(usage.free / GB, 1),
                "belegt_prozent": round(usage.percent),
            }
        )
        if len(disks) >= MAX_DISKS:
            break
    return disks


def _battery() -> dict[str, Any] | None:
    try:
        battery = psutil.sensors_battery() if hasattr(psutil, "sensors_battery") else None
    except Exception:  # manche Treiber werfen statt None
        return None
    if battery is None:
        return None
    return {"prozent": round(battery.percent), "laedt": bool(battery.power_plugged)}


def _cpu_temperature() -> float | None:
    """Höchste gemeldete CPU-Temperatur in °C; None, wenn das System keine liefert (Windows)."""
    reader = getattr(psutil, "sensors_temperatures", None)
    if reader is None:
        return None
    try:
        sensors: dict[str, list[Any]] = reader()
    except Exception:
        return None
    values = [
        float(entry.current)
        for name, entries in sensors.items()
        if name.casefold() in {"coretemp", "k10temp", "cpu_thermal", "cpu-thermal", "zenpower"}
        for entry in entries
        if entry.current
    ]
    return round(max(values), 1) if values else None


def _network() -> dict[str, Any]:
    stats = psutil.net_if_stats()
    active = sorted(
        name
        for name, stat in stats.items()
        if stat.isup and not name.casefold().startswith(("lo", "loopback"))
    )
    counters = psutil.net_io_counters()
    return {
        "aktive_verbindungen": active,
        "gesendet_mb": round(counters.bytes_sent / 1024**2) if counters else None,
        "empfangen_mb": round(counters.bytes_recv / 1024**2) if counters else None,
    }


def _mapping(value: object) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    mapping: dict[str, Any] = value  # pyright: ignore[reportUnknownVariableType]
    return mapping


def warnings_for(status: dict[str, Any]) -> list[SystemWarning]:
    """Warnungen aus einem Status (reine Funktion, damit sie ohne echte Hardware testbar ist)."""
    found: list[SystemWarning] = []
    for disk in status.get("festplatten", []):
        free = float(disk["frei_gb"])
        free_percent = 100.0 - float(disk["belegt_prozent"])
        if free_percent < DISK_FREE_PERCENT and free < DISK_FREE_GB:
            found.append(
                SystemWarning(
                    "speicher",
                    f"Laufwerk {disk['laufwerk']} ist fast voll ({free} GB frei).",
                    str(disk["laufwerk"]),
                )
            )
    ram = _mapping(status.get("ram"))
    if ram is not None and float(ram.get("belegt_prozent", 0)) >= RAM_PERCENT:
        found.append(SystemWarning("ram", f"Arbeitsspeicher zu {ram['belegt_prozent']} % belegt."))
    battery = _mapping(status.get("akku"))
    if (
        battery is not None
        and not battery.get("laedt")
        and float(battery.get("prozent", 100)) <= BATTERY_PERCENT
    ):
        found.append(
            SystemWarning("akku", f"Akku nur noch bei {battery['prozent']} %, bitte laden.")
        )
    temp = status.get("cpu_temperatur")
    if isinstance(temp, int | float) and temp >= CPU_TEMP_C:
        found.append(SystemWarning("temperatur", f"CPU ist heiß ({temp} °C)."))
    return found


def read_status(cpu_interval: float | None = 0.5) -> dict[str, Any]:
    """Alle Systemwerte auf einmal. cpu_interval: Messdauer der CPU-Last in Sekunden; None misst
    seit dem letzten Aufruf (ohne zu warten, für die HUD-Kachel)."""
    memory = psutil.virtual_memory()
    status: dict[str, Any] = {
        "cpu": {
            "last_prozent": round(psutil.cpu_percent(interval=cpu_interval)),
            "kerne": psutil.cpu_count(logical=True),
        },
        "cpu_temperatur": _cpu_temperature(),
        "ram": {
            "gesamt_gb": round(memory.total / GB, 1),
            "frei_gb": round(memory.available / GB, 1),
            "belegt_prozent": round(memory.percent),
        },
        "akku": _battery(),
        "festplatten": _disks(),
        "netz": _network(),
    }
    status["warnungen"] = [w.text for w in warnings_for(status)]
    return status
